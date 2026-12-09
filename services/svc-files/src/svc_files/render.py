# Copyright 2026 Signet Team
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0

"""Bản phát hành văn bản đi: dẫn xuất từ đúng PDF văn bản chính đã duyệt (người soạn tải lên).

Các trang của bản chính giữ nguyên, không đóng dấu lên (dấu có thể che nội dung, lệch với trang xoay); cuối tệp thêm
một trang xác thực (WeasyPrint) có số, ngày, mã QR tới cổng xác thực và SHA-256 của bản chính. Không dựng lại từ form.
Mọi chữ lấy từ CSDL đều được thoát HTML trước khi đưa vào khuôn.

Tên loại văn bản tiếng Anh (F2.9, #398) dùng cho sổ đăng ký (registers.py).
"""

from __future__ import annotations

import html
import io
from datetime import date, datetime
from zoneinfo import ZoneInfo

import segno
from pypdf import PdfReader, PdfWriter

VN = ZoneInfo("Asia/Ho_Chi_Minh")

# Tên tiếng Anh của loại văn bản NĐ 30 (migration 1792281600300_document_types), theo mã; bản tiếng Anh của sổ đăng ký
# và của văn bản đi dùng chung (F2.9, #398). Loại đơn vị tự thêm không có ở đây thì giữ tên đã khai
TYPE_NAMES_EN = {
    "CV": "Official letter", "NQ": "Resolution", "QĐ": "Decision", "CT": "Directive", "QC": "Regulations",
    "QYĐ": "Rules", "TC": "Communiqué", "TB": "Notice", "HD": "Guidance", "CTr": "Programme", "KH": "Plan",
    "PA": "Option plan", "ĐA": "Scheme", "DA": "Project", "BC": "Report", "BB": "Minutes", "TTr": "Submission",
    "HĐ": "Contract", "CĐ": "Official telegram", "BGN": "Memorandum of understanding", "BTT": "Agreement",
    "GUQ": "Power of attorney", "GM": "Invitation", "GGT": "Letter of introduction", "GNP": "Leave permit",
    "PG": "Dispatch slip", "PC": "Transfer slip", "PB": "Notification slip",
    "TT": "Circular",   # văn bản quy phạm, chỉ có ở văn bản đến (nguồn công khai, #424)
}


def type_name(document_type: dict, lang: str = "vi") -> str:
    """Tên loại văn bản theo ngôn ngữ: tiếng Anh theo mã nếu biết, không thì tên trong CSDL."""
    return (lang == "en" and TYPE_NAMES_EN.get(document_type.get("code") or "")) or document_type["name"]


def display_code(code: str) -> str:
    """Mã tra cứu in trên văn bản, chia hai nhóm cho dễ đọc: ABCDE-23456."""
    return f"{code[:5]}-{code[5:]}"


def _e(text: str | None) -> str:
    return html.escape(text or "", quote=True)


class MainUnreadable(Exception):
    """PDF văn bản chính không mở được: hỏng, mã hóa, không có trang nào."""


def open_main(data: bytes) -> PdfReader:
    """PDF văn bản chính mở được: không mã hóa (kể cả chỉ có mật khẩu chủ), có ít nhất một trang."""
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise MainUnreadable("PDF mã hóa")
        if len(reader.pages) == 0:
            raise MainUnreadable("PDF không có trang nào")
    except MainUnreadable:
        raise
    except Exception as exc:  # noqa: BLE001 — pypdf gặp tệp hỏng có thể ném đủ loại lỗi
        raise MainUnreadable(f"không đọc được PDF: {type(exc).__name__}") from exc
    return reader


def signed(reader: PdfReader) -> bool:
    """PDF đã có trường chữ ký được điền (/Sig có /V): ghép thêm trang sẽ làm chữ ký đó mất hiệu lực."""
    try:
        fields = reader.get_fields() or {}
    except Exception as exc:  # noqa: BLE001
        raise MainUnreadable(f"không đọc được biểu mẫu PDF: {type(exc).__name__}") from exc
    return any(f.get("/FT") == "/Sig" and f.get("/V") is not None for f in fields.values())


VERIFY_PAGE = """<!doctype html><html lang="vi"><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 25mm 20mm 20mm 30mm; }}
html {{ font-family: "Liberation Serif", "Times New Roman", serif; font-size: 13pt; line-height: 1.4; color: #000; }}
.org {{ text-align: center; text-transform: uppercase; font-size: 12pt; }}
h1 {{ text-align: center; font-size: 14pt; text-transform: uppercase; margin: 18pt 0; }}
table {{ border-collapse: collapse; margin-bottom: 14pt; }}
td {{ padding: 2pt 10pt 2pt 0; vertical-align: top; }}
.mono {{ font-family: "Liberation Mono", monospace; }}
.sha {{ font-size: 8.5pt; white-space: nowrap; margin-bottom: 14pt; }}
.qr {{ display: flex; font-size: 11pt; }}
.qr img {{ width: 32mm; height: 32mm; margin-right: 6mm; }}
.code {{ font-size: 14pt; font-weight: bold; letter-spacing: 1pt; margin-top: 4pt; }}
.note {{ margin-top: 16pt; font-size: 10pt; color: #333; }}
</style></head><body>
<div class="org">{parent}<div><b>{org}</b></div></div>
<h1>Trang xác thực văn bản phát hành</h1>
<table>
<tr><td>Số, ký hiệu:</td><td><b>{symbol}</b></td></tr>
<tr><td>Ngày ban hành:</td><td>{issued}</td></tr>
{signer}</table>
<div>SHA-256 của văn bản chính đã duyệt:</div>
<div class="mono sha">{sha}</div>
<div class="qr"><img src="{qr}" alt="Mã QR xác thực"><div>Kiểm tra văn bản còn nguyên vẹn: quét mã QR, hoặc mở
{page} và nhập mã tra cứu<div class="mono code">{code}</div></div></div>
<div class="note">Bản phát hành gồm nguyên các trang của văn bản chính đã duyệt và trang xác thực này. Tệp PDF bị
sửa dù một ký tự sẽ không còn khớp mã băm SHA-256 đã lưu khi phát hành.</div>
</body></html>"""


def issued_pdf(source: bytes, *, symbol: str, issued_on: str | None, verify_code: str, verify_url: str,
               org_name: str, parent_name: str | None, signer_name: str | None, source_sha256: str) -> bytes:
    """Bản phát hành: nguyên các trang của PDF văn bản chính, thêm trang xác thực cuối. Nguồn không mở được:
    MainUnreadable."""
    from weasyprint import HTML  # nạp chậm: thư viện nặng, test của các phần khác không phải cài Pango

    reader = open_main(source)
    day = (date.fromisoformat(issued_on) if issued_on else datetime.now(VN).date()).strftime("%d/%m/%Y")
    code = display_code(verify_code)
    signer = f"<tr><td>Người ký:</td><td>{_e(signer_name)}</td></tr>" if signer_name else ""
    qr = segno.make(verify_url, error="m").svg_data_uri(scale=4, border=0)
    page = HTML(string=VERIFY_PAGE.format(
        parent=f"<div>{_e(parent_name)}</div>" if parent_name else "", org=_e(org_name), symbol=_e(symbol),
        issued=day, signer=signer, sha=_e(source_sha256), qr=qr, page=_e(verify_url.rsplit("/", 1)[0]),
        code=code)).write_pdf()
    try:
        writer = PdfWriter(clone_from=reader)
        writer.append(PdfReader(io.BytesIO(page)))
        out = io.BytesIO()
        writer.write(out)
    except Exception as exc:  # noqa: BLE001
        raise MainUnreadable(f"không ghép được bản phát hành: {type(exc).__name__}") from exc
    return out.getvalue()
