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

"""Tư vấn tạo ứng dụng sinh từ lời mô tả (#637): POST /api/sinh/tu-van, chỉ quản trị đơn vị.

Mô hình đọc lời mô tả và đặc tả hiện có, trả giải thích, gợi ý, câu hỏi, phần chưa hỗ trợ và đặc tả app-spec v1 theo
JSON Schema ép ở đầu ra (``FORMAT``). Mô hình không có quyền gì: svc-files gọi hàm CSDL ``sinh_tao.tao`` ở chế độ xem
trước (``thu = true``, chạy thật rồi hủy) qua PostgREST bằng chính token người gọi, có lỗi thì cho mô hình sửa một lần.
Tạo thật do trang gọi ``POST /rest/v1/rpc/tao`` sau khi người dùng bấm duyệt; luật nằm cả ở hàm CSDL
(migration 1792281604800_sinh_tao), ở đây chỉ dựng lời nhắc. Chữ gửi mô hình đi qua ``ai.chat`` nên được che số
CCCD/CMND, điện thoại, email, tài khoản như Hỏi đáp.
"""

# Không dùng "from __future__ import annotations": FastAPI cần đọc được kiểu của dependency khai báo trong install().
import json
import time
from collections.abc import Callable
from typing import Annotated, Any, Literal

import httpx2
from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from .assist.ai import AiClient
from .auth import Principal
from .unit_ai import UnitAi, unit_scope

BUDGET_S = 85.0             # cổng APISIX đợi svc-files 100 giây
MAX_SPEC_CHARS = 80_000     # đặc tả gửi lại mô hình; 3 mẫu in 20 000 ký tự vẫn lọt
OPTIONS: dict[str, Any] = {"temperature": 0.2, "num_ctx": 8192, "num_predict": 3000, "seed": 7}
KIEU = ["chu_ngan", "chu_dai", "so_nguyen", "so_thuc", "dung_sai", "ngay", "ngay_gio", "mot_lua_chon"]
# Lỗi không do đặc tả: mô hình sửa cũng vô ích
NOT_THE_SPEC = {"tat", "qua_han_muc", "thieu_don_vi", "csdl_tu_choi"}


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    """Đối tượng theo luật strict kiểu OpenAI: mọi khóa bắt buộc (khóa tùy chọn cho phép null), không khóa lạ."""
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


STRING, TEXTS = {"type": "string"}, {"type": "array", "items": {"type": "string"}}
NHAN = _object({"vi": STRING, "en": STRING})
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
    })},
    "bao_cao": {"type": "array", "items": _object({
        "ten": STRING, "nhom": STRING, "phep_tinh": {"type": "string", "enum": ["đếm", "tổng", "trung bình"]},
        "cot_so": {"type": ["string", "null"]}, "kieu_hien": {"type": "string", "enum": ["bảng", "cột", "tròn"]},
    })},
    "mau_in": {"type": "array", "items": _object({"ten": STRING, "noi_dung": STRING})},
})
FORMAT = _object({"giai_thich": STRING, "goi_y": TEXTS, "cau_hoi": TEXTS, "chua_ho_tro": TEXTS, "dac_ta": DAC_TA})

SYSTEM = """Bạn giúp quản trị một đơn vị (khoa, trường thành viên) của trường đại học thiết kế một ứng dụng nhập liệu
trên Signet. Trả lời bằng tiếng Việt có dấu, ngắn gọn, dễ hiểu với người không biết lập trình.

Một ứng dụng là MỘT bảng: mỗi dòng là một lần ghi (một đơn, một lượt mượn…), mỗi cột là một ô trong biểu mẫu.
Người trong đơn vị thấy và ghi dòng của đơn vị mình; đơn vị khác không thấy. Hệ thống tự ghi người tạo, giờ tạo.
Kiểu cột (kieu):
- chu_ngan: chữ một dòng, do_dai_toi_da 1–200 (mặc định 200); chu_dai: đoạn văn nhiều dòng (tới 4000 ký tự)
- so_nguyen: số nguyên; so_thuc: số có phần lẻ (tiền, điểm)
- dung_sai: ô đánh dấu có/không
- ngay: ngày; ngay_gio: ngày và giờ
- mot_lua_chon: chọn một trong lua_chon (2–30 giá trị, mỗi giá trị là chữ hiện ra, có dấu, tối đa khoảng 20 chữ)
bat_buoc: phải điền. khong_trung: trong một đơn vị không có hai dòng cùng giá trị (mã phiếu, số hiệu).
Báo cáo (bao_cao, tối đa 5): nhóm theo một cột mot_lua_chon, ngay hay ngay_gio; phep_tinh đếm, tổng hay trung bình
(tổng, trung bình cần cot_so là cột số); kieu_hien bảng, cột hay tròn.
Mẫu in (mau_in, tối đa 3): chữ thuần, {{ten_cot}} là chỗ điền giá trị, dòng bắt đầu bằng "# " là tiêu đề.

CHƯA hỗ trợ (ghi vào chua_ho_tro kèm cách làm tạm nếu có): chọn nhiều giá trị, giá trị mặc định, giới hạn min/max,
luật ngày (ngày trả sau ngày mượn), liên kết sang bảng khác, quyền khác nhau theo vai trò, quy trình duyệt nhiều bước,
thông báo, tệp đính kèm, trường tự tính, sửa ứng dụng đã tạo.

Quy tắc của dac_ta:
- phien_ban luôn là 1. bang và cot[].ten: chữ thường không dấu, số, dấu gạch dưới (vd muon_phong, ngay_muon), 2–30 ký
  tự, không dùng id, tenant_id, created_by, created_at, rpc; nhan.vi có dấu, nhan.en là tiếng Anh.
- Khóa không dùng thì để null (do_dai_toi_da, lua_chon, goi_y, cot_so).
- Luôn trả dac_ta đầy đủ theo ý hiểu tốt nhất hiện tại. Có đặc tả hiện tại thì sửa ít nhất có thể, không bỏ cột người
  dùng đã muốn.

giai_thich: mô tả ứng dụng sẽ chạy thế nào (một dòng là gì, các ô, ai thấy gì, báo cáo, mẫu in) để người dùng kiểm
xem đúng ý chưa. cau_hoi: tối đa 3 câu khi còn chưa rõ. goi_y: tối đa 3 gợi ý thêm bớt. Không hỏi, không ghi thông
tin cá nhân của ai."""


class Luot(BaseModel):
    vai: Literal["nguoi", "tro_ly"]
    noi_dung: str = Field(min_length=1, max_length=4000)


class TuVanIn(BaseModel):
    lich_su: list[Luot] = Field(min_length=1, max_length=20)
    dac_ta: dict[str, Any] | None = None


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def messages(body: TuVanIn) -> list[dict[str, str]]:
    out = [{"role": "system", "content": SYSTEM}]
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


def install(app: FastAPI, *, rest: httpx2.AsyncClient, ai: AiClient, principal: Callable[..., Principal],
            units: UnitAi | None = None) -> None:
    async def preview(dac_ta: dict[str, Any], who: Principal, request: Request) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {who.token}", "Content-Profile": "sinh_tao",
                   "X-Request-Id": request.state.request_id}
        try:
            res = await rest.post("/rpc/tao", json={"dac_ta": dac_ta, "mo_ta": "", "thu": True}, headers=headers)
        except httpx2.HTTPError as exc:
            raise _error(503, "rest_unavailable", "Dịch vụ dữ liệu chưa sẵn sàng, thử lại sau") from exc
        if res.status_code == 401:
            raise _error(401, "invalid_token", "Token không hợp lệ với dịch vụ dữ liệu")
        if res.status_code == 403:
            raise _error(403, "forbidden", "Chỉ quản trị đơn vị tạo được ứng dụng")
        if res.status_code != 200 or not isinstance(res.json(), dict):
            raise _error(503, "rest_unavailable", "Dịch vụ dữ liệu chưa sẵn sàng, thử lại sau")
        return res.json()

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
        summary="Tư vấn tạo ứng dụng sinh từ lời mô tả (#637)",
        description="Chỉ quản trị đơn vị. Trả giải thích, gợi ý, câu hỏi, phần chưa hỗ trợ, đặc tả app-spec v1 và kết "
                    "quả xem trước của `sinh_tao.tao` (`ok`, `thao_tac`, `sql`, `xem_truoc`, `loi`). Không tạo gì: "
                    "tạo bằng `POST /rest/v1/rpc/tao` với `thu: false` sau khi người dùng duyệt.",
        responses={403: {"description": "Không phải quản trị đơn vị"},
                   503: {"description": "`ai_unavailable`, `ai_timeout`, `rest_unavailable`"}},
    )
    async def tu_van(body: TuVanIn, request: Request, who: Annotated[Principal, Depends(principal)]) -> dict[str, Any]:
        if who.role != "tenant_admin":
            raise _error(403, "forbidden", "Chỉ quản trị đơn vị tạo được ứng dụng")
        if body.dac_ta is not None and len(json.dumps(body.dac_ta, ensure_ascii=False)) > MAX_SPEC_CHARS:
            raise _error(422, "spec_too_large", "Đặc tả quá dài")
        async with unit_scope(units, who.tenant_id):       # mô hình của đơn vị nếu có (#658)
            return await advise(body, request, who)

    async def advise(body: TuVanIn, request: Request, who: Principal) -> dict[str, Any]:
        if not ai.chat_available:
            raise _error(503, "ai_unavailable", "Máy chủ chưa có mô hình ngôn ngữ cho trợ lý")
        deadline = time.monotonic() + BUDGET_S
        chat = messages(body)
        out = await ask(chat, deadline)
        checked = await preview(out["dac_ta"], who, request)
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
                out, checked = again, await preview(again["dac_ta"], who, request)
        return {**out, **{k: checked.get(k) for k in ("ok", "bang", "duong_dan", "thao_tac", "sql", "xem_truoc")},
                "loi": checked.get("loi") or []}
