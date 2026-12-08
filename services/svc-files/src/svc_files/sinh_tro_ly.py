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

"""Phần máy chủ tự làm cho trợ lý tạo ứng dụng (#661), không nhờ mô hình: thư viện mẫu (``sinh_mau.json``), tìm mẫu
và ứng dụng đã có theo từ khóa bỏ dấu, thẻ tóm tắt, danh sách thay đổi, dữ liệu mẫu. Hàm thuần, không gọi mạng; vòng
lặp và công cụ ở ``sinh_tu_van.py``.

Chữ trả ra là lời thường cho quản trị đơn vị ít kỹ thuật: "ô", "lựa chọn", "báo cáo", "mẫu in", không "bảng", "cột".
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

from .vntext import fold

# Mẫu việc văn phòng đại học, mỗi mẫu {ma, ten, tu_khoa[], mo_ta, dac_ta}; đặc tả app-spec v1 đủ mọi khóa của DAC_TA,
# qua được sinh_tao.tao (test đơn vị và db/tests/test_sinh_tao.py)
MAU: list[dict[str, Any]] = json.loads(Path(__file__).with_name("sinh_mau.json").read_text(encoding="utf-8"))
ICT = timezone(timedelta(hours=7))
# Âm tiết không mang nghĩa riêng khi so tên ứng dụng ("quản lý", "đăng ký", "theo dõi", "ứng dụng"…)
STOP = frozenset("anh ban bi can cac cho chi chua co cua cung da dang den di do duoc em hay hoac khi khong ky la lai "
                 "ly ma minh moi mot nao nay neu nguoi nhung nhu o phai quan ra roi se sau ta thi theo doi toi trong "
                 "tu ung dung va ve voi vao".split())
KIEU_LOI = {"chu_ngan": "chữ ngắn", "chu_dai": "đoạn văn", "so_nguyen": "số nguyên", "so_thuc": "số có phần lẻ",
            "dung_sai": "có/không", "ngay": "ngày", "ngay_gio": "ngày và giờ", "mot_lua_chon": "chọn một"}
HIEN = {"bảng": "dạng bảng", "cột": "biểu đồ cột", "tròn": "biểu đồ tròn"}


def am(s: str) -> list[str]:
    """Các âm tiết chữ thường, bỏ dấu: "Mượn Phòng" → ["muon", "phong"]."""
    return re.findall(r"[a-z0-9]+", fold(unicodedata.normalize("NFC", s).lower()))


def tim_mau(tu_khoa: str) -> list[dict[str, Any]]:
    """Tối đa 3 mẫu khớp từ khóa: cụm từ khóa của mẫu có trong lời tìm (cụm dài nặng hơn), hoặc lời tìm ngắn nằm trong
    tên, từ khóa của mẫu."""
    q = f" {' '.join(am(tu_khoa))} "
    if not q.strip():
        return []
    hits = []
    for i, m in enumerate(MAU):
        diem = sum(len(k) for k in (am(x) for x in m["tu_khoa"]) if f" {' '.join(k)} " in q)
        if not diem and q in f" {' '.join(am(m['ten'] + ' ' + ' '.join(m['tu_khoa'])))} ":
            diem = 1
        if diem:
            hits.append((-diem, i))
    return [{k: MAU[i][k] for k in ("ma", "ten", "mo_ta", "dac_ta")} for _, i in sorted(hits)[:3]]


def _y(s: str) -> set[str]:
    return {w for w in am(s) if w not in STOP}


def gan_voi(tu_khoa: str | None, apps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tối đa 10 ứng dụng gần với từ khóa: nhãn ứng dụng nằm trọn trong lời người dùng ("Mượn phòng" trong "phòng CTSV
    cần quản lý mượn phòng"), hoặc từ khóa nằm trọn trong tên, nhãn, giới thiệu. Không có từ khóa: tất cả."""
    q = _y(tu_khoa or "")
    if not q:
        return apps[:10]
    hits = []
    for i, a in enumerate(apps):
        nhan = _y(a["nhan"])
        moi = nhan | _y(a["ten"]) | _y(a.get("gioi_thieu") or "")
        if (nhan and nhan <= q) or q <= moi:
            hits.append((-len(q & moi), i))
    return [apps[i] for _, i in sorted(hits)[:10]]


def _dicts(x: Any) -> list[dict[str, Any]]:
    return [i for i in x if isinstance(i, dict)] if isinstance(x, list) else []


def _nhan(item: dict[str, Any]) -> str:
    n = item.get("nhan")
    return str((n.get("vi") if isinstance(n, dict) else None) or item.get("ten") or "")


def _lua_chon(c: dict[str, Any]) -> list[str]:
    x = c.get("lua_chon")
    return [v for v in x if isinstance(v, str)] if isinstance(x, list) else []


def _cot(dac_ta: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(c.get("ten")): c for c in _dicts(dac_ta.get("cot"))}


def _thong_tin(c: dict[str, Any]) -> str:
    """ "Ngày mượn — ngày, bắt buộc", "Loại phòng — chọn một: Hội trường, Phòng học"."""
    phan = [KIEU_LOI.get(str(c.get("kieu")), str(c.get("kieu") or ""))]
    if c.get("bat_buoc") is True:
        phan.append("bắt buộc")
    if c.get("khong_trung") is True:
        phan.append("không trùng")
    lua = _lua_chon(c) if c.get("kieu") == "mot_lua_chon" else []
    return f"{_nhan(c)} — {', '.join(phan)}" + (f": {', '.join(lua)}" if lua else "")


def _bao_cao(b: dict[str, Any], cot: dict[str, dict[str, Any]]) -> str:
    """ "Đếm số lượt theo Loại phòng, biểu đồ cột"; nhóm theo ngày thì /sinh cộng theo tháng."""
    nhom = cot.get(str(b.get("nhom")), {})
    theo = _nhan(nhom) or str(b.get("nhom") or "")
    if nhom.get("kieu") in ("ngay", "ngay_gio"):
        theo = f"tháng của {theo}"
    phep = b.get("phep_tinh")
    so = _nhan(cot.get(str(b.get("cot_so")), {})) or str(b.get("cot_so") or "")
    dau = {"tổng": f"Tổng {so}", "trung bình": f"Trung bình {so}"}.get(str(phep), "Đếm số lượt")
    return f"{dau} theo {theo}, {HIEN.get(str(b.get('kieu_hien') or 'cột'), 'biểu đồ cột')}"


def tom_tat(dac_ta: Any, y: dict[str, Any]) -> dict[str, Any] | None:
    """Thẻ tóm tắt: mục đích, ai nhập, ai xem do mô hình viết (``y``), phần còn lại dựng từ đặc tả."""
    if not isinstance(dac_ta, dict):
        return None
    cot = _cot(dac_ta)
    return {**{k: y.get(k) for k in ("muc_dich", "ai_nhap", "ai_xem")},
            "thong_tin": [_thong_tin(c) for c in _dicts(dac_ta.get("cot"))],
            "bao_cao": [_bao_cao(b, cot) for b in _dicts(dac_ta.get("bao_cao"))],
            "mau_in": [str(m.get("ten") or "") for m in _dicts(dac_ta.get("mau_in"))]}


def thay_doi(cu: Any, moi: Any) -> list[str]:
    """Đặc tả trước và sau, so theo ``ten``: ô thêm, bỏ, đổi nhãn, loại, bắt buộc, lựa chọn; báo cáo, mẫu in thêm, bỏ.
    Không có bản trước: rỗng."""
    if not isinstance(cu, dict) or not isinstance(moi, dict):
        return []
    a, b = _cot(cu), _cot(moi)
    out = []
    for ten, c in b.items():
        o, n = a.get(ten), _nhan(c)
        if o is None:
            out.append(f"Đã thêm ô «{n}»" + (" (bắt buộc)" if c.get("bat_buoc") is True else ""))
            continue
        if _nhan(o) != n:
            out.append(f"Đã đổi tên ô «{_nhan(o)}» thành «{n}»")
        if o.get("kieu") != c.get("kieu"):
            out.append(f"Ô «{n}» nay là {KIEU_LOI.get(str(c.get('kieu')), str(c.get('kieu')))}")
        if (o.get("bat_buoc") is True) != (c.get("bat_buoc") is True):
            out.append(f"Ô «{n}» nay " + ("bắt buộc" if c.get("bat_buoc") is True else "không bắt buộc"))
        truoc, sau = _lua_chon(o), _lua_chon(c)
        if c.get("kieu") == "mot_lua_chon" and truoc != sau:
            phan = [f"{chu} {', '.join(x)}" for chu, x in (("thêm", [v for v in sau if v not in truoc]),
                                                          ("bỏ", [v for v in truoc if v not in sau])) if x]
            out.append(f"Đã đổi lựa chọn của ô «{n}»" + (f": {'; '.join(phan)}" if phan else " (thứ tự)"))
    out += [f"Đã bỏ ô «{_nhan(o)}»" for ten, o in a.items() if ten not in b]
    for khoa, loai in (("bao_cao", "báo cáo"), ("mau_in", "mẫu in")):
        truoc = [str(i.get("ten")) for i in _dicts(cu.get(khoa))]
        sau = [str(i.get("ten")) for i in _dicts(moi.get(khoa))]
        out += [f"Đã thêm {loai} «{t}»" for t in sau if t not in truoc]
        out += [f"Đã bỏ {loai} «{t}»" for t in truoc if t not in sau]
    return out


def du_lieu_mau(dac_ta: Any, hom_nay: date | None = None) -> list[dict[str, Any]]:
    """5 dòng giả hợp kiểu cho danh sách, báo cáo xem trước: chữ "Ví dụ 1"…, số nhỏ, ngày quanh hôm nay, lựa chọn
    quay vòng. Không bao giờ là họ tên hay thông tin người thật."""
    if not isinstance(dac_ta, dict):
        return []
    hom_nay = hom_nay or datetime.now(ICT).date()
    rows = []
    for i in range(5):
        ngay = hom_nay + timedelta(days=i - 2)
        row: dict[str, Any] = {}
        for c in _dicts(dac_ta.get("cot")):
            kieu, n, lua = c.get("kieu"), c.get("do_dai_toi_da"), _lua_chon(c)
            v: Any = None
            if kieu in ("chu_ngan", "chu_dai"):
                v = f"Ví dụ {i + 1}"[:n] if kieu == "chu_ngan" and isinstance(n, int) and n > 0 else f"Ví dụ {i + 1}"
            elif kieu == "so_nguyen":
                v = (3, 1, 5, 2, 4)[i]
            elif kieu == "so_thuc":
                v = (1.5, 2.25, 4.0, 0.5, 3.75)[i]
            elif kieu == "dung_sai":
                v = i % 2 == 0
            elif kieu == "ngay":
                v = ngay.isoformat()
            elif kieu == "ngay_gio":
                v = datetime.combine(ngay, time(8 + 2 * i), ICT).isoformat()
            elif kieu == "mot_lua_chon" and lua:
                v = lua[i % len(lua)]
            row[str(c.get("ten"))] = v
        rows.append(row)
    return rows
