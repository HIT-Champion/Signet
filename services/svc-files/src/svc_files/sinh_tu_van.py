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

"""Tư vấn tạo ứng dụng sinh từ lời mô tả (#637, #661): POST /api/sinh/tu-van, chỉ quản trị đơn vị.

Trợ lý kiểu agentic (#661): mỗi lượt người dùng, mô hình trả từng bước một đối tượng JSON theo ``STEP`` (schema phẳng,
chạy được với Ollama và máy chủ trung gian bỏ ``response_format``): gọi một trong bốn công cụ chỉ đọc
(``ung_dung_da_co``, ``tim_mau``, ``kiem_thu``, ``doc_ung_dung``; tham số kiểm ở đây, chạy bằng token người gọi) hoặc
trả lời người dùng
ở một trong bốn dạng (hỏi một câu kèm lựa chọn, đề xuất, báo thay đổi, cách làm tạm). Tối đa ``MAX_STEPS`` bước công cụ
trong ngân sách ``BUDGET_S``; mô hình hai lần liền trả sai dạng thì lùi về đường một lần gọi cũ (``advise``, đầu ra
``FORMAT``). Thẻ tóm tắt, danh sách thay đổi, dữ liệu mẫu do máy chủ dựng (``sinh_tro_ly.py``).

Chế độ sửa (#662): yêu cầu có ``bang`` thì máy chủ đọc bản đang chạy (``sinh_tao.dac_ta``, bảng đơn vị khác thì trả lời
ngay bằng lỗi của hàm), dặn mô hình điều ``sinh_tao.sua`` được và không được đổi, kiểm thử bằng ``rpc/sua`` với
``thu = true`` thay cho ``rpc/tao``, và ``thay_doi`` so với bản đang chạy.

Mô hình không có quyền gì: svc-files gọi hàm CSDL ``sinh_tao.tao`` ở chế độ xem trước (``thu = true``, chạy thật rồi
hủy) qua PostgREST bằng chính token người gọi, có lỗi thì cho mô hình sửa một lần. Tạo thật do trang gọi
``POST /rest/v1/rpc/tao`` sau khi người dùng bấm duyệt; luật nằm cả ở hàm CSDL (migration 1792281604800_sinh_tao), ở
đây chỉ dựng lời nhắc. Chữ gửi mô hình đi qua ``ai.chat`` nên được che số CCCD/CMND, điện thoại, email, tài khoản như
Hỏi đáp.
"""

# Không dùng "from __future__ import annotations": FastAPI cần đọc được kiểu của dependency khai báo trong install().
import json
import logging
import re
import time
from collections.abc import Callable
from typing import Annotated, Any, Literal

import httpx2
from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from .assist.ai import AiClient
from .auth import Principal
from .hasura import HasuraClient, HasuraError
from .sinh_tro_ly import MAU, _nhan, du_lieu_mau, gan_voi, thay_doi, tim_mau, tom_tat
from .unit_ai import UnitAi, unit_scope

log = logging.getLogger("svc_files")

BUDGET_S = 85.0             # cổng APISIX đợi svc-files 100 giây
MAX_SPEC_CHARS = 80_000     # đặc tả gửi lại mô hình; 3 mẫu in 20 000 ký tự vẫn lọt
OPTIONS: dict[str, Any] = {"temperature": 0.2, "num_ctx": 8192, "num_predict": 3000, "seed": 7}
# vòng lặp đưa thêm kết quả công cụ (tới 3 mẫu kèm đặc tả) vào lời nhắc: 8192 token của Ollama không đủ chỗ
AGENT_OPTIONS: dict[str, Any] = {**OPTIONS, "num_ctx": 16384}
KIEU = ["chu_ngan", "chu_dai", "so_nguyen", "so_thuc", "dung_sai", "ngay", "ngay_gio", "mot_lua_chon",
        "nhieu_lua_chon", "lien_ket"]
# Lỗi không do đặc tả: mô hình sửa cũng vô ích
NOT_THE_SPEC = {"tat", "qua_han_muc", "thieu_don_vi", "csdl_tu_choi", "khong_co"}
MAX_STEPS = 4               # bước công cụ mỗi lượt người dùng
LOW_S = 20.0                # còn ít hơn thì không gọi công cụ, không sửa đặc tả nữa
# Công cụ chỉ đọc → luật tham số (báo lại cho mô hình khi gọi sai)
CONG_CU = {"ung_dung_da_co": "tu_khoa là chữ hoặc null", "tim_mau": "tu_khoa là chữ, không rỗng",
           "kiem_thu": f"dac_ta là một đặc tả đầy đủ, tối đa {MAX_SPEC_CHARS} ký tự",
           "doc_ung_dung": "bang là tên (ten) một ứng dụng đơn vị đã tạo, hoặc null khi đang sửa một ứng dụng"}
# Tên bảng như sinh_khung.tao_kiem_ten (migration 1792281604800_sinh_tao)
TEN_BANG = r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$"
DANG = ["hoi", "de_xuat", "bao_thay_doi", "cach_tam"]
DONG_Y = [{"nhan": "Đồng ý", "gia_tri": "dong_y"}, {"nhan": "Không", "gia_tri": "khong"}]
# Đúng CHECK của core.apps.path (như appHref của apps/office/app/utils/apps.ts): chỉ đường như vậy mới thành liên kết
APP_PATH = re.compile(r"/[a-z][a-z0-9]*(-[a-z0-9]+)*")


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    """Đối tượng theo luật strict kiểu OpenAI: mọi khóa bắt buộc (khóa tùy chọn cho phép null), không khóa lạ."""
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _null(schema: dict[str, Any]) -> dict[str, Any]:
    return {"anyOf": [schema, {"type": "null"}]}


STRING, TEXTS = {"type": "string"}, {"type": "array", "items": {"type": "string"}}
NHAN = _object({"vi": STRING, "en": STRING})
SO = {"type": ["number", "null"]}
DAC_TA = _object({
    "phien_ban": {"type": "integer", "enum": [1]},
    "bang": STRING,
    "nhan": NHAN,
    "gioi_thieu": STRING,
    "cot": {"type": "array", "items": _object({
        "ten": STRING, "nhan": NHAN, "kieu": {"type": "string", "enum": KIEU},
        "bat_buoc": {"type": "boolean"}, "khong_trung": {"type": "boolean"},
        "do_dai_toi_da": {"type": ["integer", "null"]},
        "lua_chon": {"type": ["array", "null"], "items": {"type": "string"}},
        "goi_y": {"type": ["string", "null"]},
        # luật cột (#663): chữ, số, đúng/sai, "hom_nay", "bay_gio" hay một lựa chọn tùy kiểu
        "mac_dinh": {"type": ["string", "number", "boolean", "null"]},
        "toi_thieu": SO, "toi_da": SO,
        "sau_cot": {"type": ["string", "null"]}, "bang_lien_ket": {"type": ["string", "null"]},
    })},
    "bao_cao": {"type": "array", "items": _object({
        "ten": STRING, "nhom": STRING, "phep_tinh": {"type": "string", "enum": ["đếm", "tổng", "trung bình"]},
        "cot_so": {"type": ["string", "null"]}, "kieu_hien": {"type": "string", "enum": ["bảng", "cột", "tròn"]},
    })},
    "mau_in": {"type": "array", "items": _object({"ten": STRING, "noi_dung": STRING})},
    # duyệt một, hai bước (#664); vai kể trong KHUNG, hàm CSDL kiểm (không viết cứng vai trò văn thư ở đây,
    # scripts/ranh_gioi_loi.py)
    "duyet": _null(_object({"buoc": {"type": "array", "items": _object({"vai": STRING, "nhan": NHAN})}})),
})
FORMAT = _object({"giai_thich": STRING, "goi_y": TEXTS, "cau_hoi": TEXTS, "chua_ho_tro": TEXTS, "dac_ta": DAC_TA})
# Một bước của vòng lặp: gốc là một đối tượng phẳng (không anyOf ở gốc), khóa không dùng của hành động kia để null
OPT_STRING = {"type": ["string", "null"]}
STEP = _object({
    "hanh_dong": {"type": "string", "enum": ["cong_cu", "tra_loi"]},
    "cong_cu": _null({"type": "string", "enum": list(CONG_CU)}),
    "tham_so": _null(_object({"tu_khoa": OPT_STRING, "dac_ta": _null(DAC_TA), "bang": OPT_STRING})),
    "dang": _null({"type": "string", "enum": DANG}),
    "loi_nhan": OPT_STRING,
    "lua_chon": _null({"type": "array", "items": _object({"nhan": STRING, "gia_tri": STRING})}),
    "muc_dich": OPT_STRING, "ai_nhap": OPT_STRING, "ai_xem": OPT_STRING,
    "chua_ho_tro": _null(TEXTS),
    "dac_ta": _null(DAC_TA),
    "mau": OPT_STRING,
})
# Hết bước công cụ hay sắp hết giờ: chỉ còn được trả lời
STEP_TRA_LOI = {**STEP, "properties": {**STEP["properties"], "hanh_dong": {"type": "string", "enum": ["tra_loi"]}}}

# Ứng dụng là gì, đặc tả viết thế nào: chung cho đường một lần gọi (SYSTEM) và trợ lý (TRO_LY)
KHUNG = """Một ứng dụng là MỘT bảng: mỗi dòng là một lần ghi (một đơn, một lượt mượn…), mỗi cột là một ô trong biểu mẫu.
Người trong đơn vị thấy và ghi dòng của đơn vị mình; đơn vị khác không thấy. Hệ thống tự ghi người tạo, giờ tạo.
Kiểu cột (kieu):
- chu_ngan: chữ một dòng, do_dai_toi_da 1–200 (mặc định 200); chu_dai: đoạn văn nhiều dòng (tới 4000 ký tự)
- so_nguyen: số nguyên; so_thuc: số có phần lẻ (tiền, điểm)
- dung_sai: ô đánh dấu có/không
- ngay: ngày; ngay_gio: ngày và giờ
- mot_lua_chon: chọn một trong lua_chon (2–30 giá trị, mỗi giá trị là chữ hiện ra, có dấu, tối đa khoảng 20 chữ)
- nhieu_lua_chon: chọn nhiều trong lua_chon (như mot_lua_chon); bat_buoc nghĩa là chọn ít nhất một
- lien_ket: chọn một dòng của ứng dụng khác do chính đơn vị đã tạo; bang_lien_ket là tên (ten) ứng dụng đó, lấy từ
  ung_dung_da_co (loai "sinh"), không đoán tên
bat_buoc: phải điền. khong_trung: trong một đơn vị không có hai dòng cùng giá trị (mã phiếu, số hiệu); không dùng cho
dung_sai, chu_dai, nhieu_lua_chon.
Luật của ô (tùy chọn, không dùng thì null):
- mac_dinh: giá trị điền sẵn. chu_ngan, chu_dai: chữ; so_nguyen, so_thuc: số; dung_sai: true/false; ngay:
  "YYYY-MM-DD" hoặc "hom_nay"; ngay_gio: chỉ "bay_gio"; mot_lua_chon: một giá trị có trong lua_chon. Không dùng cho
  nhieu_lua_chon, lien_ket.
- toi_thieu, toi_da: giới hạn của ô so_nguyen, so_thuc (toi_thieu ≤ toi_da; mac_dinh nằm trong giới hạn).
- sau_cot: chỉ cho ô ngay, ngay_gio: tên (ten) một ô ngày khác mà ô này không được sớm hơn (vd den_ngay có sau_cot
  "tu_ngay", ngày trả sau ngày mượn).
Duyệt (duyet, tùy chọn): {"buoc": [{"vai": "...", "nhan": {"vi", "en"}}]}, 1 hoặc 2 bước theo thứ tự, hai bước khác
vai. vai: manager (lãnh đạo phòng, trưởng bộ môn), director (lãnh đạo đơn vị: trưởng khoa, giám đốc trung tâm),
tenant_admin (quản trị đơn vị). nhan là tên bước, vd "Trưởng khoa duyệt". Có duyet thì hệ thống tự thêm trạng thái
(Chờ duyệt, Đã duyệt, Từ chối), ý kiến, người duyệt, lúc duyệt; người gửi không tự duyệt; dòng đã có kết quả thì
người gửi không sửa được. Người dùng nói cần ai đó duyệt, phê duyệt, ký duyệt, cho ý kiến đồng ý thì dùng duyet; KHÔNG
tự làm ô «Tình trạng duyệt», «Kết quả duyệt», «Ý kiến lãnh đạo». trang_thai, buoc_duyet, y_kien_duyet, nguoi_duyet,
luc_duyet là tên dành riêng của phần duyệt, không đặt cho ô. Có duyet thì báo cáo nhóm theo trang_thai được, mẫu in
dùng {{trang_thai}} được.
Báo cáo (bao_cao, tối đa 5): nhóm theo một cột mot_lua_chon, ngay hay ngay_gio (không theo nhieu_lua_chon); phep_tinh
đếm, tổng hay trung bình (tổng, trung bình cần cot_so là cột số); kieu_hien bảng, cột hay tròn.
Mẫu in (mau_in, tối đa 3): chữ thuần, {{ten_cot}} là chỗ điền giá trị, dòng bắt đầu bằng "# " là tiêu đề.

CHƯA hỗ trợ (ghi vào chua_ho_tro kèm cách làm tạm nếu có): duyệt quá 2 bước hay chọn người duyệt theo từng phòng,
quyền xem, sửa khác nhau theo vai trò (mọi người trong đơn vị cùng xem, cùng nhập), thông báo (người duyệt tự lọc
dòng Chờ duyệt), tệp đính kèm, trường tự tính.

Quy tắc của dac_ta:
- phien_ban luôn là 1. bang và cot[].ten: chữ thường không dấu, số, dấu gạch dưới (vd muon_phong, ngay_muon), 2–30 ký
  tự, không dùng id, tenant_id, created_by, created_at, rpc; nhan.vi có dấu, nhan.en là tiếng Anh.
- Khóa không dùng thì để null (do_dai_toi_da, lua_chon, goi_y, cot_so, mac_dinh, toi_thieu, toi_da, sau_cot,
  bang_lien_ket, duyet)."""

SYSTEM = """Bạn giúp quản trị một đơn vị (khoa, trường thành viên) của trường đại học thiết kế một ứng dụng nhập liệu
trên Signet. Trả lời bằng tiếng Việt có dấu, ngắn gọn, dễ hiểu với người không biết lập trình.

""" + KHUNG + """
- Luôn trả dac_ta đầy đủ theo ý hiểu tốt nhất hiện tại. Có đặc tả hiện tại thì sửa ít nhất có thể, không bỏ cột người
  dùng đã muốn.

giai_thich: mô tả ứng dụng sẽ chạy thế nào (một dòng là gì, các ô, ai thấy gì, ai duyệt, báo cáo, mẫu in) để người
dùng kiểm
xem đúng ý chưa. cau_hoi: tối đa 3 câu khi còn chưa rõ. goi_y: tối đa 3 gợi ý thêm bớt. Không hỏi, không ghi thông
tin cá nhân của ai."""

TRO_LY = """Bạn là người tư vấn giúp quản trị một đơn vị (khoa, phòng, trường thành viên) của trường đại học dựng một
ứng dụng nhập liệu trên Signet. Người dùng là thư ký khoa, giáo vụ, chuyên viên: rành việc của mình, không biết lập
trình.

Mỗi lần trả lời, bạn trả MỘT đối tượng JSON:
- hanh_dong "cong_cu": gọi một công cụ (tên ở cong_cu, tham số ở tham_so), các khóa còn lại để null. Hệ thống chạy
  công cụ rồi gửi kết quả cho bạn. Tối đa 4 lần gọi công cụ mỗi lượt.
- hanh_dong "tra_loi": trả lời người dùng; cong_cu, tham_so để null.
Công cụ (chỉ đọc, không tạo gì):
- ung_dung_da_co, tham_so {"tu_khoa": "…" hoặc null}: ứng dụng đã có (đơn vị đã tạo, hay cài sẵn cho cả trường). Đã
  có thứ người dùng cần thì giới thiệu và hỏi có cần tạo thêm không, đừng tạo trùng.
- tim_mau, tham_so {"tu_khoa": "…"}: mẫu ứng dụng việc văn phòng đại học đã kiểm sẵn. Có mẫu hợp thì bắt đầu từ đặc tả
  của mẫu, sửa theo ý người dùng, ghi mã mẫu (ma) vào mau.
- kiem_thu, tham_so {"dac_ta": {…}}: kiểm một đặc tả bằng bộ kiểm của hệ thống, trả ok và lỗi.
- doc_ung_dung, tham_so {"bang": "…"}: đặc tả đang chạy của một ứng dụng đơn vị đã tạo (ten lấy từ ung_dung_da_co,
  loai "sinh"), vd để xem ứng dụng định liên kết tới.

Cách tư vấn, theo thứ tự: hiểu mục đích → ai nhập, ai xem → thông tin cần ghi → báo cáo, mẫu in → đề xuất → chỉnh →
xác nhận. Điều suy ra được từ lời người dùng hay từ mẫu thì không hỏi. Mỗi lần chỉ hỏi MỘT câu, kèm 2–4 lua_chon ngắn
để bấm (nhan: chữ trên nút; gia_tri: ý của lựa chọn). Không hỏi quá 5 câu trước đề xuất đầu tiên; người dùng nói "cứ
làm đi" hay tương tự thì đề xuất ngay với giả định hợp lý và nói rõ các giả định đó.

dang của tra_loi:
- "hoi": còn thiếu điều quan trọng. loi_nhan là đúng một câu hỏi; dac_ta null.
- "de_xuat": dac_ta đầy đủ; loi_nhan kể ngắn ứng dụng sẽ chạy thế nào và hỏi đã đúng ý chưa.
- "bao_thay_doi": người dùng xin sửa; dac_ta đã sửa, loi_nhan nói ngắn đã đổi gì.
- "cach_tam": người dùng cần thứ hệ thống chưa có (danh sách CHƯA hỗ trợ dưới). loi_nhan nói thật là chưa có, đề xuất
  một cách làm tạm cụ thể bằng những gì đang có và hỏi có đồng ý không; ghi thứ chưa có vào chua_ho_tro. Chỉ đưa cách
  tạm vào dac_ta sau khi người dùng đồng ý. Ví dụ chưa có tệp đính kèm: thêm ô chữ «Đường dẫn tài liệu» để dán liên
  kết tới tệp đã lưu. Duyệt một, hai bước, chọn nhiều, giá trị mặc định, giới hạn số, luật ngày, liên kết đã có thật
  (phần kiểu cột, luật, duyệt dưới), không phải cách tạm.
muc_dich, ai_nhap, ai_xem: mỗi khóa một câu ngắn khi đã biết, null khi chưa.

Lời với người dùng (loi_nhan, lua_chon): tiếng Việt có dấu, ngắn, thân thiện, xưng "em", gọi "anh/chị". Không dùng chữ
kỹ thuật: không nói "bảng", "cột", "kiểu", "kiểu dữ liệu", "enum", "JSON", "schema", "đặc tả"; nói "ứng dụng", "ô",
"biểu mẫu", "danh sách", "lựa chọn", "báo cáo", "mẫu in". Không hỏi, không ghi thông tin cá nhân của ai (họ tên, số
điện thoại, địa chỉ, số giấy tờ); cần ví dụ thì dùng chữ chung chung.

""" + KHUNG + """
- Có đặc tả hiện tại thì sửa ít nhất có thể, không bỏ ô người dùng đã muốn.
- Tên bảng phải chưa có trên hệ thống: bộ kiểm báo bang_da_co thì đổi tên (vd thêm tên đơn vị: muon_phong_ctsv).
- Người dùng muốn sửa hay gỡ một ứng dụng đã tạo: bảo họ bấm «Sửa ứng dụng này» ở danh sách ứng dụng đã tạo đầu trang
  Tạo ứng dụng (khi chưa trao đổi), đừng tạo ứng dụng mới trùng."""

# Chế độ sửa (#662): kiem_thu đi qua sinh_tao.sua (thu = true); điều được, không được đổi theo hàm đó (migration
# 1792281605300_sinh_sua, 1792281605400_sinh_duyet)
SUA = """CHẾ ĐỘ SỬA: người dùng đang sửa ứng dụng «{nhan}» (bang {bang}) đơn vị đã tạo; dữ liệu đã nhập phải giữ nguyên.
Đặc tả đang chạy (đọc từ hệ thống): {dac_ta}
Mọi dac_ta bạn trả là bản đầy đủ của CHÍNH ứng dụng này: giữ bang, giữ ten và kieu của mọi ô đã có, chỉ đổi điều
người dùng xin. kiem_thu kiểm bằng phép sửa thật (chạy thử rồi hủy), tính cả dữ liệu các đơn vị đã nhập.
Sửa được: thêm ô (ô mới bắt buộc thì cần mac_dinh, trừ khi ứng dụng chưa có dòng nào; ô mới luôn nằm cuối biểu mẫu);
đổi nhãn, gợi ý, tên hiện, giới thiệu; thêm lựa chọn mới (giữ nguyên các lựa chọn cũ và thứ tự của chúng; lựa chọn
vừa thêm chưa làm mac_dinh được trong cùng lần sửa); nới do_dai_toi_da; bật, tắt bat_buoc (bật chỉ khi không dòng nào
để trống ô đó); sửa mac_dinh, toi_thieu, toi_da, sau_cot, lựa chọn của ô chọn nhiều, bang_lien_ket (dữ liệu cũ phải
thỏa luật mới); thay báo cáo, mẫu in; bỏ ô chưa có dữ liệu ở dòng nào; thêm duyet khi ứng dụng chưa có dòng nào; đổi
nhãn các bước duyệt.
KHÔNG sửa được (hệ thống từ chối, mã khong_sua_duoc): đổi bang; đổi kieu của ô đã có; bỏ, đổi tên hay đổi thứ tự lựa
chọn đã có; thu hẹp do_dai_toi_da; đổi khong_trung của ô đã có; bỏ ô đã có dữ liệu; đổi vai, thêm bớt bước hay bỏ duyệt
đã có; dữ liệu cũ không thỏa luật mới.
Người dùng xin điều không sửa được: nói thật bằng lời thường vì sao (dữ liệu đã nhập sẽ sai), đề xuất cách an toàn ở
dạng cach_tam (vd thêm ô mới thay cho đổi loại ô, thêm lựa chọn mới thay cho đổi tên lựa chọn cũ, tạo ứng dụng mới khi
cần đổi duyệt). Bộ kiểm báo khong_sua_duoc thì bỏ đúng thay đổi đó và giải thích. Gỡ hẳn ứng dụng thì chỉ người dùng tự
bấm «Gỡ ứng dụng» trên trang; bạn không gỡ được."""

SAI_DANG = ('Câu trả lời vừa rồi không dùng được ({}). Trả lại đúng MỘT đối tượng JSON theo giao thức, hanh_dong '
            '"cong_cu" hoặc "tra_loi".')
EP_TRA_LOI = 'Không gọi thêm công cụ được nữa: trả lời người dùng ngay bằng hanh_dong "tra_loi".'


class Luot(BaseModel):
    vai: Literal["nguoi", "tro_ly"]
    noi_dung: str = Field(min_length=1, max_length=4000)


class TuVanIn(BaseModel):
    lich_su: list[Luot] = Field(min_length=1, max_length=40)
    dac_ta: dict[str, Any] | None = None
    bang: str | None = Field(default=None, min_length=2, max_length=30, pattern=TEN_BANG)    # chế độ sửa (#662)


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def messages(body: TuVanIn, them: list[dict[str, str]] | None = None) -> list[dict[str, str]]:
    out = [{"role": "system", "content": SYSTEM}, *(them or [])]
    if body.dac_ta is not None:
        out.append({"role": "system", "content": "Đặc tả hiện tại (người dùng có thể đã sửa tay):\n"
                                                 + json.dumps(body.dac_ta, ensure_ascii=False)})
    out += [{"role": "user" if t.vai == "nguoi" else "assistant", "content": t.noi_dung} for t in body.lich_su]
    return out


def parse(content: str | None) -> dict[str, Any] | None:
    try:
        out = json.loads(content or "")
    except ValueError:
        return None
    if not isinstance(out, dict) or not isinstance(out.get("dac_ta"), dict):
        return None
    lists = ("goi_y", "cau_hoi", "chua_ho_tro")
    return {"giai_thich": str(out.get("giai_thich") or ""),
            **{k: [str(x) for x in out.get(k) or [] if isinstance(x, str)][:5] for k in lists},
            "dac_ta": out["dac_ta"]}


def _gon(x: Any) -> Any:
    """Bỏ khóa null (như jsonb_strip_nulls của sinh_tao.tao): kết quả công cụ đưa mô hình ngắn hơn."""
    if isinstance(x, dict):
        return {k: _gon(v) for k, v in x.items() if v is not None}
    return [_gon(v) for v in x] if isinstance(x, list) else x


def _json(x: Any) -> str:
    return json.dumps(_gon(x), ensure_ascii=False, separators=(",", ":"))


def parse_step(content: str | None) -> tuple[dict[str, Any] | None, str]:
    """Một bước của mô hình theo ``STEP``; ``(None, lý do)`` khi sai dạng hay sai giao thức."""
    try:
        out = json.loads(content or "")
    except ValueError:
        return None, "không phải JSON"
    if not isinstance(out, dict):
        return None, "không phải một đối tượng JSON"
    if out.get("hanh_dong") == "cong_cu":
        tham_so = out.get("tham_so")
        return {"hanh_dong": "cong_cu", "cong_cu": str(out.get("cong_cu") or "")[:60],
                "tham_so": tham_so if isinstance(tham_so, dict) else {}}, ""
    if out.get("hanh_dong") != "tra_loi":
        return None, 'hanh_dong phải là "cong_cu" hay "tra_loi"'
    dang, loi_nhan = out.get("dang"), out.get("loi_nhan")
    if dang not in DANG:
        return None, f"dang phải là một trong {', '.join(DANG)}"
    if not isinstance(loi_nhan, str) or not loi_nhan.strip():
        return None, "thiếu loi_nhan"
    raw_lua, chua = out.get("lua_chon"), out.get("chua_ho_tro")
    lua_chon = [{"nhan": x["nhan"].strip()[:80], "gia_tri": str(x.get("gia_tri") or x["nhan"]).strip()[:200]}
                for x in (raw_lua if isinstance(raw_lua, list) else [])
                if isinstance(x, dict) and isinstance(x.get("nhan"), str) and x["nhan"].strip()]

    def chu(k: str) -> str | None:
        v = out.get(k)
        return v.strip()[:300] if isinstance(v, str) and v.strip() else None

    return {"hanh_dong": "tra_loi", "dang": dang, "loi_nhan": loi_nhan.strip()[:4000],
            "lua_chon": DONG_Y if dang == "cach_tam" else lua_chon[:4],
            "muc_dich": chu("muc_dich"), "ai_nhap": chu("ai_nhap"), "ai_xem": chu("ai_xem"),
            "chua_ho_tro": [x for x in chua if isinstance(x, str)][:5] if isinstance(chua, list) else [],
            "dac_ta": out["dac_ta"] if isinstance(out.get("dac_ta"), dict) else None,
            "mau": chu("mau")}, ""


def ket_qua(cu: dict[str, Any] | None, dac_ta: Any, checked: dict[str, Any], chu: dict[str, Any],
            buoc: list[dict[str, str]], da_co: dict[tuple[str, str], dict[str, Any]]) -> dict[str, Any]:
    """Câu trả lời của /api/sinh/tu-van: khóa cũ (#637) cộng khóa của trợ lý (#661); phần máy chủ tự dựng ở đây."""
    return {
        "giai_thich": chu["loi_nhan"], "goi_y": chu.get("goi_y", []), "cau_hoi": chu.get("cau_hoi", []),
        "chua_ho_tro": chu["chua_ho_tro"], "dac_ta": dac_ta,
        **{k: checked.get(k) for k in ("ok", "bang", "duong_dan", "thao_tac", "sql", "xem_truoc")},
        "loi": checked.get("loi") or [],
        "dang": chu["dang"], "loi_nhan": chu["loi_nhan"], "lua_chon": chu["lua_chon"],
        "tom_tat": tom_tat(dac_ta, chu), "thay_doi": thay_doi(cu, dac_ta), "du_lieu_mau": du_lieu_mau(dac_ta),
        "da_co": [{k: a[k] for k in ("loai", "ten", "nhan", "duong_dan")} for a in da_co.values()],
        "mau": next(({"ma": m["ma"], "ten": m["ten"]} for m in MAU if m["ma"] == chu.get("mau")), None),
        "buoc": buoc,
    }


def install(app: FastAPI, *, rest: httpx2.AsyncClient, ai: AiClient, principal: Callable[..., Principal],
            units: UnitAi | None = None, hasura: HasuraClient | None = None) -> None:
    async def rpc(ten: str, payload: dict[str, Any], who: Principal, request: Request) -> dict[str, Any]:
        """Một hàm sinh_tao qua PostgREST bằng token người gọi."""
        headers = {"Authorization": f"Bearer {who.token}", "Content-Profile": "sinh_tao",
                   "X-Request-Id": request.state.request_id}
        try:
            res = await rest.post(f"/rpc/{ten}", json=payload, headers=headers)
        except httpx2.HTTPError as exc:
            raise _error(503, "rest_unavailable", "Dịch vụ dữ liệu chưa sẵn sàng, thử lại sau") from exc
        if res.status_code == 401:
            raise _error(401, "invalid_token", "Token không hợp lệ với dịch vụ dữ liệu")
        if res.status_code == 403:
            raise _error(403, "forbidden", "Chỉ quản trị đơn vị tạo được ứng dụng")
        if res.status_code != 200 or not isinstance(res.json(), dict):
            raise _error(503, "rest_unavailable", "Dịch vụ dữ liệu chưa sẵn sàng, thử lại sau")
        return res.json()

    async def preview(dac_ta: dict[str, Any], who: Principal, request: Request,
                      bang: str | None = None) -> dict[str, Any]:
        """Xem trước (thu = true): tạo mới qua sinh_tao.tao, chế độ sửa qua sinh_tao.sua với bảng đang sửa."""
        if bang is None:
            return await rpc("tao", {"dac_ta": dac_ta, "mo_ta": "", "thu": True}, who, request)
        return await rpc("sua", {"bang": bang, "dac_ta": dac_ta, "mo_ta": "", "thu": True}, who, request)

    async def ask(chat: list[dict[str, str]], deadline: float) -> dict[str, Any]:
        left = deadline - time.monotonic()
        if left < 5:
            raise _error(503, "ai_timeout", "Trợ lý trả lời quá lâu, thử lại")
        result = await ai.chat(chat, format=FORMAT, options=OPTIONS, timeout_s=left)
        if result.warning == "model_timeout":
            raise _error(503, "ai_timeout", "Trợ lý trả lời quá lâu, thử lại")
        out = parse(result.content) if result.warning is None else None
        if out is None:
            raise _error(503, "ai_unavailable", "Trợ lý chưa sẵn sàng hoặc trả lời sai dạng, thử lại")
        return out

    @app.post(
        "/api/sinh/tu-van",
        summary="Trợ lý tạo, sửa ứng dụng sinh từ lời mô tả (#637, #661, #662)",
        description="Chỉ quản trị đơn vị. Mỗi lượt trợ lý tự dùng tối đa 4 bước công cụ chỉ đọc (ứng dụng đã có, thư "
                    "viện mẫu, kiểm thử) rồi trả lời ở một trong bốn dạng (`dang`: `hoi`, `de_xuat`, `bao_thay_doi`, "
                    "`cach_tam`) kèm `loi_nhan`, `lua_chon`, `tom_tat`, `thay_doi`, `du_lieu_mau`, `da_co`, `mau`, "
                    "`buoc`; giữ các khóa cũ: `giai_thich`, `goi_y`, `cau_hoi`, `chua_ho_tro`, đặc tả app-spec v1 "
                    "và kết quả xem trước của `sinh_tao.tao` (`ok`, `thao_tac`, `sql`, `xem_truoc`, `loi`). Không "
                    "tạo gì: tạo bằng `POST /rest/v1/rpc/tao` với `thu: false` sau khi người dùng duyệt. Có `bang` "
                    "(#662) là sửa ứng dụng đơn vị đã tạo: xem trước bằng `sinh_tao.sua`, `thay_doi` so với bản đang "
                    "chạy; lưu bằng `POST /rest/v1/rpc/sua` với `thu: false`.",
        responses={403: {"description": "Không phải quản trị đơn vị"},
                   503: {"description": "`ai_unavailable`, `ai_timeout`, `rest_unavailable`"}},
    )
    async def tu_van(body: TuVanIn, request: Request, who: Annotated[Principal, Depends(principal)]) -> dict[str, Any]:
        if who.role != "tenant_admin":
            raise _error(403, "forbidden", "Chỉ quản trị đơn vị tạo được ứng dụng")
        if body.dac_ta is not None and len(json.dumps(body.dac_ta, ensure_ascii=False)) > MAX_SPEC_CHARS:
            raise _error(422, "spec_too_large", "Đặc tả quá dài")
        async with unit_scope(units, who.tenant_id):       # mô hình của đơn vị nếu có (#658)
            return await tro_ly(body, request, who)

    async def advise(body: TuVanIn, request: Request, who: Principal, deadline: float | None = None,
                     them: list[dict[str, str]] | None = None) -> dict[str, Any]:
        if not ai.chat_available:
            raise _error(503, "ai_unavailable", "Máy chủ chưa có mô hình ngôn ngữ cho trợ lý")
        deadline = deadline or time.monotonic() + BUDGET_S      # lùi từ trợ lý: chỉ phần ngân sách còn lại
        chat = messages(body, them)
        out = await ask(chat, deadline)
        checked = await preview(out["dac_ta"], who, request, body.bang)
        codes = {e.get("ma") for e in checked.get("loi") or [] if isinstance(e, dict)}
        if not checked.get("ok") and codes and not codes & NOT_THE_SPEC and deadline - time.monotonic() > 20:
            chat += [{"role": "assistant", "content": json.dumps(out, ensure_ascii=False)},
                     {"role": "user", "content": "Bộ kiểm của hệ thống báo đặc tả còn lỗi, hãy sửa dac_ta (giữ ý người "
                                                 "dùng), giải thích giữ như cũ:\n"
                                                 + json.dumps(checked["loi"], ensure_ascii=False)}]
            try:
                again = await ask(chat, deadline)
            except HTTPException:
                again = None                   # hết giờ, mô hình lỗi: trả bản đầu kèm lỗi để người dùng sửa tay
            if again is not None:
                out, checked = again, await preview(again["dac_ta"], who, request, body.bang)
        return {**out, **{k: checked.get(k) for k in ("ok", "bang", "duong_dan", "thao_tac", "sql", "xem_truoc")},
                "loi": checked.get("loi") or []}

    async def da_co_tat_ca(who: Principal, request: Request) -> list[dict[str, Any]]:
        """Bảng sinh đơn vị đã tạo (``sinh_tao.da_tao``, migration 1792281605100) và ứng dụng đang cài cho cả hệ thống
        (``core.app_catalog``, như trang Danh mục ứng dụng), đều bằng token người gọi. Nguồn nào lỗi thì bỏ qua: chỉ
        để tham khảo."""
        headers = {"Authorization": f"Bearer {who.token}", "Content-Profile": "sinh_tao",
                   "X-Request-Id": request.state.request_id}
        try:
            res = await rest.post("/rpc/da_tao", json={}, headers=headers)
            found = res.json() if res.status_code == 200 else {}
        except (httpx2.HTTPError, ValueError):
            found = {}
        rows = found.get("bang") if isinstance(found, dict) else None
        out = [{"loai": "sinh", "ten": b["bang"], "nhan": str(b.get("nhan") or b["bang"]),
                "gioi_thieu": str(b.get("gioi_thieu") or "")[:300], "duong_dan": f"/sinh/#/{b['bang']}",
                "cua_don_vi": True}
               for b in (rows if isinstance(rows, list) else [])
               if isinstance(b, dict) and isinstance(b.get("bang"), str)]
        if hasura is not None:
            try:
                apps = await hasura.app_catalog(who.token)
            except HasuraError:
                apps = []
            out += [{"loai": "ung_dung", "ten": a["name"], "nhan": a.get("title") or a["name"],
                     "gioi_thieu": (a.get("description") or "")[:300],
                     "duong_dan": f"{a['path']}/" if APP_PATH.fullmatch(a.get("path") or "") else None,
                     "cua_don_vi": False} for a in apps]
        return out

    async def tro_ly(body: TuVanIn, request: Request, who: Principal) -> dict[str, Any]:
        if not ai.chat_available:
            raise _error(503, "ai_unavailable", "Máy chủ chưa có mô hình ngôn ngữ cho trợ lý")
        deadline = time.monotonic() + BUDGET_S
        buoc: list[dict[str, str]] = []                            # dấu vết cho người dùng, lời thường
        da_co: dict[tuple[str, str], dict[str, Any]] = {}

        async def doc_ung_dung(bang: str) -> dict[str, Any]:
            """sinh_tao.dac_ta: đặc tả mới nhất của bảng do đơn vị trong token tạo; bảng của đơn vị khác là khong_co."""
            doc = await rpc("dac_ta", {"bang": bang}, who, request)
            ten = _nhan(doc["dac_ta"]) if isinstance(doc.get("dac_ta"), dict) else ""
            buoc.append({"cong_cu": "doc_ung_dung", "tom_tat": f"Đã đọc ứng dụng «{ten or bang}» đang chạy"
                         if doc.get("ok") is True else f"Không đọc được ứng dụng «{bang}»"})
            return doc

        cu, them = body.dac_ta, []                                 # cu: bản so thay_doi
        if body.bang is not None:                                  # chế độ sửa: đọc bản đang chạy trước mọi thứ
            doc = await doc_ung_dung(body.bang)
            if doc.get("ok") is not True or not isinstance(doc.get("dac_ta"), dict):
                loi = [e for e in doc.get("loi") or [] if isinstance(e, dict)]
                loi_nhan = " ".join(str(e.get("thong_bao") or "") for e in loi).strip() \
                    or "Không đọc được ứng dụng này"
                chu = {"dang": "hoi", "loi_nhan": loi_nhan, "lua_chon": [], "chua_ho_tro": [], "mau": None}
                return ket_qua(None, body.dac_ta, {"ok": False, "loi": loi}, chu, buoc, da_co)
            cu = doc["dac_ta"]
            them = [{"role": "system", "content": SUA.format(nhan=_nhan(cu) or body.bang, bang=body.bang,
                                                              dac_ta=_json(cu))}]
            if body.dac_ta is None:
                body = body.model_copy(update={"dac_ta": cu})

        async def kiem(dac_ta: dict[str, Any]) -> dict[str, Any]:
            checked = await preview(dac_ta, who, request, body.bang)
            buoc.append({"cong_cu": "kiem_thu",
                         "tom_tat": "Đã kiểm thử bản đề xuất: dùng được" if checked.get("ok")
                         else f"Đã kiểm thử bản đề xuất: còn {len(checked.get('loi') or [])} chỗ cần sửa"})
            return checked

        async def chay(ten: str, tham_so: dict[str, Any]) -> Any:
            """Một công cụ chỉ đọc; tham số sai hay tên lạ thì trả lỗi cho mô hình như một kết quả."""
            tu_khoa, dac_ta = tham_so.get("tu_khoa"), tham_so.get("dac_ta")
            if ten == "ung_dung_da_co" and (tu_khoa is None or isinstance(tu_khoa, str)):
                tat_ca = await da_co_tat_ca(who, request)
                gan = gan_voi(tu_khoa, tat_ca)
                if (tu_khoa or "").strip():
                    da_co.update(((a["loai"], a["ten"]), a) for a in gan)
                buoc.append({"cong_cu": ten, "tom_tat": f"Đã xem {len(tat_ca)} ứng dụng đã có"
                             + (f", {len(gan)} gần với mong muốn" if (tu_khoa or "").strip() else "")})
                return gan
            if ten == "tim_mau" and isinstance(tu_khoa, str) and tu_khoa.strip():
                found = tim_mau(tu_khoa)
                buoc.append({"cong_cu": ten, "tom_tat": "Đã tìm thấy mẫu " + ", ".join(f"«{m['ten']}»" for m in found)
                             if found else "Chưa có mẫu sẵn hợp với yêu cầu"})
                return found
            if ten == "kiem_thu" and isinstance(dac_ta, dict) \
                    and len(json.dumps(dac_ta, ensure_ascii=False)) <= MAX_SPEC_CHARS:
                checked = await kiem(dac_ta)
                return {k: checked.get(k) for k in ("ok", "loi", "thao_tac")}
            bang = tham_so.get("bang") or body.bang
            if ten == "doc_ung_dung" and isinstance(bang, str) and re.fullmatch(TEN_BANG, bang) and len(bang) <= 30:
                return {k: v for k, v in (await doc_ung_dung(bang)).items() if k in ("ok", "dac_ta", "loi")}
            if ten not in CONG_CU:
                return {"loi": f"Không có công cụ «{ten}». Chỉ có: {', '.join(CONG_CU)}"}
            return {"loi": f"Tham số sai cho {ten}: {CONG_CU[ten]}"}

        chat = messages(body, them)
        chat[0] = {"role": "system", "content": TRO_LY}
        # lượt đầu tạo mới: tự chạy hai công cụ, mô hình yếu vẫn có dữ kiện (chế độ sửa đã có bản đang chạy)
        if body.bang is None and [t.vai for t in body.lich_su] == ["nguoi"]:
            loi_dau = body.lich_su[0].noi_dung
            found = {ten: await chay(ten, {"tu_khoa": loi_dau}) for ten in ("ung_dung_da_co", "tim_mau")}
            chat.insert(1, {"role": "system", "content": "Hệ thống đã tự chạy hai công cụ với lời đầu tiên của người "
                                                         "dùng (không cần gọi lại):\n"
                                                         + "\n".join(f"{k}: {_json(v)}" for k, v in found.items())})

        async def ask_step(fmt: dict[str, Any]) -> tuple[str, dict[str, Any] | None, str]:
            left = deadline - time.monotonic()
            if left < 5:
                raise _error(503, "ai_timeout", "Trợ lý trả lời quá lâu, thử lại")
            result = await ai.chat(chat, format=fmt, options=AGENT_OPTIONS, timeout_s=left)
            if result.warning == "model_timeout":
                raise _error(503, "ai_timeout", "Trợ lý trả lời quá lâu, thử lại")
            if result.warning is not None:
                return "", None, "mô hình không trả lời được"
            return result.content or "", *parse_step(result.content)

        so_buoc = sai = 0
        ep = False
        while True:
            het = so_buoc >= MAX_STEPS or deadline - time.monotonic() < LOW_S
            if het and not ep:                              # ép bước cuối là trả lời
                ep = True
                chat[-1] = {**chat[-1], "content": chat[-1]["content"] + "\n\n" + EP_TRA_LOI}
            raw, step, ly_do = await ask_step(STEP_TRA_LOI if het else STEP)
            if step is not None and step["hanh_dong"] == "cong_cu" and het:
                step, ly_do = None, "đã hết lượt dùng công cụ"
            elif step is not None and step["hanh_dong"] == "tra_loi" and step["dang"] in ("de_xuat", "bao_thay_doi") \
                    and step["dac_ta"] is None and body.dac_ta is None:
                step, ly_do = None, f'dang "{step["dang"]}" cần dac_ta đầy đủ'
            chat.append({"role": "assistant", "content": raw[:MAX_SPEC_CHARS] or "(trống)"})
            if step is None:
                sai += 1
                if sai == 2:                                # mô hình không theo giao thức: đường một lần gọi cũ
                    log.warning(json.dumps({"event": "sinh.tro_ly.fallback", "reason": ly_do, "steps": so_buoc},
                                           ensure_ascii=False))
                    old = await advise(body, request, who, deadline, them)
                    chu = {**old, "dang": "de_xuat", "loi_nhan": old["giai_thich"], "lua_chon": [], "mau": None}
                    return ket_qua(cu, old["dac_ta"], old, chu, buoc, da_co)
                chat.append({"role": "user", "content": SAI_DANG.format(ly_do)})
                continue
            sai = 0
            if step["hanh_dong"] == "tra_loi":
                break
            so_buoc += 1
            found = await chay(step["cong_cu"], step["tham_so"])
            chat.append({"role": "user", "content": f"Kết quả công cụ {step['cong_cu']}:\n{_json(found)}"})

        # "hoi": chưa có đề xuất, giữ đặc tả gửi lên, không kiểm. Có đặc tả mới thì luôn kiểm, lỗi thì sửa một lần
        dac_ta = body.dac_ta if step["dang"] == "hoi" else step["dac_ta"] or body.dac_ta
        checked: dict[str, Any] = {}
        if step["dang"] != "hoi" and isinstance(dac_ta, dict):
            checked = await kiem(dac_ta)
            codes = {e.get("ma") for e in checked.get("loi") or [] if isinstance(e, dict)}
            if not checked.get("ok") and codes and not codes & NOT_THE_SPEC and deadline - time.monotonic() > LOW_S:
                chat.append({"role": "user", "content": "Bộ kiểm của hệ thống báo đặc tả còn lỗi, hãy trả lại "
                                                        "hanh_dong tra_loi với dac_ta đã sửa (giữ ý người dùng), "
                                                        "loi_nhan giữ như cũ:\n" + _json(checked["loi"])})
                try:
                    _, again, _ = await ask_step(STEP_TRA_LOI)
                except HTTPException:
                    again = None               # hết giờ, mô hình lỗi: trả bản đầu kèm lỗi để người dùng sửa tay
                if again is not None and again["hanh_dong"] == "tra_loi" and again["dac_ta"] is not None:
                    dac_ta = again["dac_ta"]
                    checked = await kiem(dac_ta)
        return ket_qua(cu, dac_ta, checked, step, buoc, da_co)
