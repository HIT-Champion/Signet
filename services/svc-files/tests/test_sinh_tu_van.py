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

"""Trợ lý tạo ứng dụng sinh (#637, #661): chỉ quản trị đơn vị; mô hình giả trả từng bước theo kịch bản (công cụ hay
trả lời); xem trước bằng token người gọi, mô hình sửa một lần khi bộ kiểm của CSDL báo lỗi đặc tả; tối đa 4 bước công
cụ, ép trả lời khi hết bước hay sắp hết giờ; hai lần liền sai dạng thì lùi về đường một lần gọi cũ."""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx2
import pytest
from conftest import FakeHasura
from fastapi.testclient import TestClient

from svc_files import sinh_tu_van
from svc_files.app import create_app
from svc_files.assist.ai import ChatResult, NullAi

SPEC = {"phien_ban": 1, "bang": "muon_phong", "nhan": {"vi": "Mượn phòng", "en": "Room loans"}, "gioi_thieu": "",
        "cot": [{"ten": "phong", "nhan": {"vi": "Phòng", "en": "Room"}, "kieu": "chu_ngan", "bat_buoc": True,
                 "khong_trung": False, "do_dai_toi_da": None, "lua_chon": None, "goi_y": None}],
        "bao_cao": [], "mau_in": []}
OLD_KEYS = {"giai_thich", "goi_y", "cau_hoi", "chua_ho_tro", "dac_ta", "ok", "bang", "duong_dan", "thao_tac", "sql",
            "xem_truoc", "loi"}
NEW_KEYS = {"dang", "loi_nhan", "lua_chon", "tom_tat", "thay_doi", "du_lieu_mau", "da_co", "mau", "buoc"}


def reply(spec: dict) -> str:
    """Đầu ra của đường một lần gọi cũ (FORMAT)."""
    return json.dumps({"giai_thich": "Mỗi lượt mượn là một dòng", "goi_y": ["Thêm số người"], "cau_hoi": [],
                       "chua_ho_tro": [], "dac_ta": spec}, ensure_ascii=False)


def step(**kw) -> ChatResult:
    """Một bước theo STEP: khóa không nêu là null."""
    return ChatResult(json.dumps({k: kw.get(k) for k in sinh_tu_van.STEP["properties"]}, ensure_ascii=False), None)


def tool(name: str, **tham_so) -> ChatResult:
    return step(hanh_dong="cong_cu", cong_cu=name, tham_so=tham_so)


def answer(dang: str = "de_xuat", loi_nhan: str = "Mỗi lượt mượn là một dòng", **kw) -> ChatResult:
    return step(hanh_dong="tra_loi", dang=dang, loi_nhan=loi_nhan, **kw)


class FakeAi(NullAi):
    chat_available = True

    def __init__(self, replies: list[ChatResult], tick: float = 0.0) -> None:
        self.replies, self.asked, self.tick = replies, [], tick

    async def chat(self, messages, *, format, options, timeout_s):
        self.asked.append((list(messages), format))
        CLOCK.now += self.tick
        return self.replies.pop(0)


KHONG_CO = {"duong": "bang", "ma": "khong_co", "thong_bao": "Không có ứng dụng này do đơn vị tạo"}


class FakeRest:
    """PostgREST giả: da_tao trả tables, dac_ta trả specs (bảng không có trong specs thì khong_co như bảng của đơn vị
    khác), tao và sua lần lượt trả results."""

    def __init__(self, results: list[dict], tables: list[dict] | None = None, specs: dict | None = None) -> None:
        self.results, self.tables, self.specs, self.calls = results, tables or [], specs or {}, []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append(request)
        if request.headers.get("Content-Profile") != "sinh_tao":
            return httpx2.Response(404, json={"code": "PGRST202"})
        if request.url.path == "/rpc/da_tao":
            return httpx2.Response(200, json={"ok": True, "bang": self.tables, "loi": []})
        if request.url.path == "/rpc/dac_ta":
            bang = json.loads(request.content)["bang"]
            return httpx2.Response(200, json={"ok": True, "dac_ta": self.specs[bang], "loi": []}
                                   if bang in self.specs else {"ok": False, "loi": [KHONG_CO]})
        if request.url.path not in ("/rpc/tao", "/rpc/sua"):
            return httpx2.Response(404, json={"code": "PGRST202"})
        return httpx2.Response(200, json=self.results.pop(0))

    def paths(self, path: str = "/rpc/tao") -> list[httpx2.Request]:
        return [c for c in self.calls if c.url.path == path]


CLOCK = SimpleNamespace(now=1000.0)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Đồng hồ của vòng lặp chỉ chạy khi mô hình giả trả lời (FakeAi.tick giây mỗi lần)."""
    CLOCK.now = 1000.0
    monkeypatch.setattr(sinh_tu_van, "time", SimpleNamespace(monotonic=lambda: CLOCK.now))


OK = {"ok": True, "bang": "muon_phong", "duong_dan": "/sinh/#/muon_phong", "thao_tac": ["Tạo bảng"], "sql": "…",
      "xem_truoc": {"properties": {}}, "loi": []}
BAD = {"ok": False, "loi": [{"duong": "bang", "ma": "ten_sai", "thong_bao": "Tên sai"}]}


@pytest.fixture
def consult(settings, scanner, store, verifier, meili, vault, make_token):
    def make(replies: list[ChatResult], results: list[dict], *, tables=None, apps=None, tick: float = 0.0,
             specs=None):
        ai, rest = FakeAi(replies, tick), FakeRest(results, tables, specs)
        app = create_app(settings, scanner=scanner, store=store, verifier=verifier, hasura=FakeHasura(apps=apps or []),
                         meili=meili, vault=vault, ai=ai,
                         rest=httpx2.AsyncClient(base_url="http://rest:3000", transport=httpx2.MockTransport(rest)))
        return app, ai, rest

    return make, make_token


def post(app, token: str, body: dict) -> httpx2.Response:
    with TestClient(app) as c:
        return c.post("/api/sinh/tu-van", json=body, headers={"Authorization": f"Bearer {token}"})


ASK = {"lich_su": [{"vai": "nguoi", "noi_dung": "Phòng CTSV cần quản lý mượn phòng"}], "dac_ta": None}
# lượt sau: máy chủ không tự chạy công cụ
LATER = {"lich_su": [{"vai": "nguoi", "noi_dung": "Khoa cần theo dõi việc mượn phòng"},
                     {"vai": "tro_ly", "noi_dung": "Ai sẽ nhập các lượt mượn?"},
                     {"vai": "nguoi", "noi_dung": "Thư ký khoa nhập"}], "dac_ta": None}


def test_only_tenant_admin(consult):
    make, token = consult
    app, ai, rest = make([], [])
    r = post(app, token(role="clerk"), ASK)
    assert r.status_code == 403 and ai.asked == [] and rest.calls == []


def test_asks_one_question_with_choices(consult):
    make, token = consult
    choices = [{"nhan": "Mọi người trong khoa", "gia_tri": "ca_khoa"}, {"nhan": "Chỉ người nhập", "gia_tri": "tu_xem"}]
    app, ai, rest = make([answer("hoi", "Ai được xem các lượt mượn?", lua_chon=choices, dac_ta=SPEC)], [])
    r = post(app, token(role="tenant_admin"), LATER)
    assert r.status_code == 200, r.text
    out = r.json()
    assert set(out) == OLD_KEYS | NEW_KEYS
    assert out["dang"] == "hoi" and out["loi_nhan"] == out["giai_thich"] == "Ai được xem các lượt mượn?"
    assert out["lua_chon"] == choices
    # chưa có đề xuất: giữ đặc tả gửi lên (null), không kiểm
    assert out["dac_ta"] is None and out["ok"] is None and out["xem_truoc"] is None and out["loi"] == []
    assert out["tom_tat"] is None and out["thay_doi"] == [] and out["du_lieu_mau"] == [] and out["buoc"] == []
    assert rest.calls == []
    messages, fmt = ai.asked[0]
    assert fmt is sinh_tu_van.STEP and messages[0]["content"] == sinh_tu_van.TRO_LY
    assert [m["role"] for m in messages[1:]] == ["user", "assistant", "user"]


def test_proposal_is_checked_with_the_callers_token(consult):
    make, token = consult
    app, ai, rest = make([answer(dac_ta=SPEC, muc_dich="Quản lý mượn phòng", ai_nhap="Thư ký khoa",
                                 ai_xem="Mọi người trong khoa")], [OK])
    t = token(role="tenant_admin")
    r = post(app, t, {**LATER, "dac_ta": SPEC})
    assert r.status_code == 200, r.text
    out = r.json()
    assert set(out) == OLD_KEYS | NEW_KEYS
    assert out["giai_thich"] == "Mỗi lượt mượn là một dòng" and out["dac_ta"] == SPEC and out["dang"] == "de_xuat"
    assert out["ok"] is True and out["xem_truoc"] == {"properties": {}} and out["loi"] == []
    assert out["tom_tat"] == {"muc_dich": "Quản lý mượn phòng", "ai_nhap": "Thư ký khoa",
                              "ai_xem": "Mọi người trong khoa", "thong_tin": ["Phòng — chữ ngắn, bắt buộc"],
                              "bao_cao": [], "mau_in": []}
    assert out["thay_doi"] == [] and len(out["du_lieu_mau"]) == 5
    assert out["buoc"] == [{"cong_cu": "kiem_thu", "tom_tat": "Đã kiểm thử bản đề xuất: dùng được"}]
    [call] = rest.calls
    assert call.headers["Authorization"] == f"Bearer {t}"
    assert json.loads(call.content) == {"dac_ta": SPEC, "mo_ta": "", "thu": True}       # chỉ xem trước
    messages, _ = ai.asked[0]
    assert "Đặc tả hiện tại" in messages[1]["content"] and messages[-1]["role"] == "user"


def test_first_turn_runs_both_lookups_before_the_model(consult):
    make, token = consult
    tables = [{"bang": "muon_phong", "nhan": "Mượn phòng", "gioi_thieu": "", "luc": "2026-12-01T08:00:00+07:00"}]
    apps = [{"name": "nghi-phep", "title": "Đơn nghỉ phép", "description": "Xin nghỉ phép", "path": "/nghi-phep"}]
    app, ai, rest = make([answer("hoi", "Anh/chị muốn mở ứng dụng đã có hay tạo thêm?")], [], tables=tables,
                         apps=apps)
    t = token(role="tenant_admin")
    out = post(app, t, ASK).json()
    # ứng dụng đơn vị đã tạo trùng ý được đưa ra; Đơn nghỉ phép không liên quan thì không
    assert out["da_co"] == [{"loai": "sinh", "ten": "muon_phong", "nhan": "Mượn phòng",
                             "duong_dan": "/sinh/#/muon_phong"}]
    assert [b["cong_cu"] for b in out["buoc"]] == ["ung_dung_da_co", "tim_mau"]
    assert out["buoc"][0]["tom_tat"] == "Đã xem 2 ứng dụng đã có, 1 gần với mong muốn"
    assert out["buoc"][1]["tom_tat"].startswith("Đã tìm thấy mẫu «Mượn phòng, hội trường»")
    [call] = rest.paths("/rpc/da_tao")
    assert call.headers["Authorization"] == f"Bearer {t}" and call.method == "POST"
    messages, _ = ai.asked[0]
    tools = messages[1]
    assert tools["role"] == "system" and "ung_dung_da_co: [" in tools["content"]
    assert '"ma":"muon_phong"' in tools["content"] and "null" not in tools["content"]   # bỏ khóa null cho gọn
    assert len(ai.asked) == 1


def test_find_template_then_propose(consult):
    make, token = consult
    from svc_files.sinh_tro_ly import MAU
    spec = MAU[0]["dac_ta"]
    app, ai, rest = make([tool("tim_mau", tu_khoa="mượn hội trường"), answer(dac_ta=spec, mau="muon_phong")],
                         [{**OK, "ok": True}])
    out = post(app, token(role="tenant_admin"), LATER).json()
    assert out["mau"] == {"ma": "muon_phong", "ten": "Mượn phòng, hội trường"} and out["dac_ta"] == spec
    assert [b["cong_cu"] for b in out["buoc"]] == ["tim_mau", "kiem_thu"]
    messages, fmt = ai.asked[1]
    assert fmt is sinh_tu_van.STEP
    assert messages[-2]["role"] == "assistant" and json.loads(messages[-2]["content"])["cong_cu"] == "tim_mau"
    assert messages[-1]["role"] == "user" and messages[-1]["content"].startswith("Kết quả công cụ tim_mau:\n[")
    assert "Phiếu mượn phòng" in messages[-1]["content"]
    assert out["tom_tat"]["bao_cao"][0] == "Đếm số lượt theo Phòng, biểu đồ cột"


def test_installed_app_found_by_keyword(consult):
    make, token = consult
    apps = [{"name": "nghi-phep", "title": "Đơn nghỉ phép", "description": "", "path": "/nghi-phep"},
            {"name": "bang-tin", "title": "Bảng tin", "description": "", "path": "/bang tin"}]
    app, ai, _ = make([tool("ung_dung_da_co", tu_khoa="nghỉ phép"), answer("hoi", "Dùng Đơn nghỉ phép có sẵn nhé?")],
                      [], apps=apps)
    out = post(app, token(role="tenant_admin"), LATER).json()
    assert out["da_co"] == [{"loai": "ung_dung", "ten": "nghi-phep", "nhan": "Đơn nghỉ phép",
                             "duong_dan": "/nghi-phep/"}]
    result = json.loads(ai.asked[1][0][-1]["content"].split("\n", 1)[1])
    assert result == [{"loai": "ung_dung", "ten": "nghi-phep", "nhan": "Đơn nghỉ phép", "gioi_thieu": "",
                       "duong_dan": "/nghi-phep/", "cua_don_vi": False}]


@pytest.mark.parametrize(("call", "said"), [
    (tool("xoa_bang", tu_khoa="muon_phong"), "Không có công cụ «xoa_bang»"),            # tên lạ
    (tool("tim_mau"), "Tham số sai cho tim_mau"),                                       # thiếu từ khóa
    (tool("kiem_thu", dac_ta="không phải đặc tả"), "Tham số sai cho kiem_thu"),
])
def test_bad_tool_call_is_answered_as_a_result(consult, call, said):
    make, token = consult
    app, ai, rest = make([call, answer("hoi", "Anh/chị cần ghi những gì?")], [])
    out = post(app, token(role="tenant_admin"), LATER).json()
    assert out["dang"] == "hoi" and rest.calls == [] and out["buoc"] == []
    last = ai.asked[1][0][-1]
    assert last["role"] == "user" and said in last["content"]


def test_tool_steps_stop_at_four_then_an_answer_is_forced(consult):
    make, token = consult
    calls = [tool("tim_mau", tu_khoa=f"mẫu {i}") for i in range(4)]
    # bước thứ 5 bị ép trả lời; mô hình (qua máy chủ bỏ schema) vẫn gọi công cụ: tính là sai dạng, hỏi lại
    app, ai, _ = make([*calls, tool("tim_mau", tu_khoa="nữa"), answer("hoi", "Anh/chị cần ghi những gì?")], [])
    out = post(app, token(role="tenant_admin"), LATER).json()
    assert out["dang"] == "hoi" and len(ai.asked) == 6
    assert [fmt is sinh_tu_van.STEP for _, fmt in ai.asked] == [True] * 4 + [False] * 2
    assert ai.asked[4][1] is sinh_tu_van.STEP_TRA_LOI
    assert ai.asked[4][0][-1]["content"].endswith(sinh_tu_van.EP_TRA_LOI)
    assert "đã hết lượt dùng công cụ" in ai.asked[5][0][-1]["content"]
    assert len(out["buoc"]) == 4


def test_low_on_time_forces_an_answer(consult):
    make, token = consult
    # mỗi lần hỏi mô hình mất 25 giây: còn 85, 60, 35 giây thì được gọi công cụ, còn 10 giây thì phải trả lời
    app, ai, _ = make([tool("tim_mau", tu_khoa="phòng")] * 3 + [answer(dac_ta={**SPEC, "bang": "Sai"})], [BAD],
                      tick=25)
    out = post(app, token(role="tenant_admin"), LATER).json()
    assert [fmt is sinh_tu_van.STEP_TRA_LOI for _, fmt in ai.asked] == [False, False, False, True]
    assert out["ok"] is False and out["loi"] == BAD["loi"]           # sắp hết giờ: không cho sửa nữa


def test_model_timeout_is_503(consult):
    make, token = consult
    app, _, _ = make([tool("tim_mau", tu_khoa="phòng"), ChatResult(None, "model_timeout")], [])
    r = post(app, token(role="tenant_admin"), LATER)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "ai_timeout"


def test_spec_errors_get_one_fix(consult):
    make, token = consult
    fixed = {**SPEC, "bang": "muon_phong_2"}
    app, ai, rest = make([answer(dac_ta={**SPEC, "bang": "Mượn"}), answer(loi_nhan="Đã sửa", dac_ta=fixed)],
                         [BAD, OK])
    out = post(app, token(role="tenant_admin"), LATER).json()
    assert out["ok"] is True and out["dac_ta"] == fixed and len(rest.calls) == 2
    assert out["loi_nhan"] == "Mỗi lượt mượn là một dòng"                       # lời nhắn giữ của bản đầu
    assert ai.asked[1][1] is sinh_tu_van.STEP_TRA_LOI and "ten_sai" in ai.asked[1][0][-1]["content"]
    assert [b["tom_tat"] for b in out["buoc"]] == ["Đã kiểm thử bản đề xuất: còn 1 chỗ cần sửa",
                                                   "Đã kiểm thử bản đề xuất: dùng được"]


@pytest.mark.parametrize("code", ["tat", "qua_han_muc"])
def test_errors_not_in_the_spec_are_not_retried(consult, code):
    make, token = consult
    app, ai, rest = make([answer(dac_ta=SPEC)], [{"ok": False, "loi": [{"ma": code, "duong": ""}]}])
    out = post(app, token(role="tenant_admin"), LATER).json()
    assert out["ok"] is False and out["loi"][0]["ma"] == code and len(ai.asked) == 1


def test_changes_are_listed_against_the_spec_sent(consult):
    make, token = consult
    more = {**SPEC, "cot": [*SPEC["cot"], {**SPEC["cot"][0], "ten": "sdt", "nhan": {"vi": "Số điện thoại", "en": ""}}]}
    app, _, _ = make([answer("bao_thay_doi", "Em đã thêm ô Số điện thoại", dac_ta=more)], [OK])
    out = post(app, token(role="tenant_admin"), {**LATER, "dac_ta": SPEC}).json()
    assert out["dang"] == "bao_thay_doi" and out["thay_doi"] == ["Đã thêm ô «Số điện thoại» (bắt buộc)"]
    assert [r["sdt"] for r in out["du_lieu_mau"]] == [f"Ví dụ {i}" for i in range(1, 6)]


def test_workaround_offers_yes_or_no(consult):
    make, token = consult
    app, _, rest = make([answer("cach_tam", "Chưa có tệp đính kèm. Em thêm ô Đường dẫn tài liệu, được không?",
                                lua_chon=[{"nhan": "Ừ", "gia_tri": "u"}], chua_ho_tro=["tệp đính kèm"])], [])
    out = post(app, token(role="tenant_admin"), LATER).json()
    assert out["dang"] == "cach_tam" and out["chua_ho_tro"] == ["tệp đính kèm"]
    assert out["lua_chon"] == [{"nhan": "Đồng ý", "gia_tri": "dong_y"}, {"nhan": "Không", "gia_tri": "khong"}]
    assert out["ok"] is None and rest.calls == []


def test_proposal_without_a_spec_is_sent_back(consult):
    make, token = consult
    app, ai, _ = make([answer("de_xuat", "Đề xuất đây"), answer("hoi", "Ai nhập?")], [])
    out = post(app, token(role="tenant_admin"), LATER).json()
    assert out["dang"] == "hoi" and 'dang "de_xuat" cần dac_ta' in ai.asked[1][0][-1]["content"]


def test_two_bad_replies_fall_back_to_the_single_call(consult):
    make, token = consult
    app, ai, rest = make([ChatResult("không phải JSON", None), ChatResult(json.dumps({"giai_thich": "x"}), None),
                          ChatResult(reply(SPEC), None)], [OK])
    out = post(app, token(role="tenant_admin"), ASK).json()
    assert set(out) == OLD_KEYS | NEW_KEYS
    assert out["dang"] == "de_xuat" and out["loi_nhan"] == out["giai_thich"] == "Mỗi lượt mượn là một dòng"
    assert out["goi_y"] == ["Thêm số người"] and out["ok"] is True and out["dac_ta"] == SPEC
    assert out["tom_tat"]["thong_tin"] == ["Phòng — chữ ngắn, bắt buộc"] and out["lua_chon"] == []
    assert [b["cong_cu"] for b in out["buoc"]] == ["ung_dung_da_co", "tim_mau"]   # dấu vết của lượt đầu vẫn giữ
    messages, fmt = ai.asked[2]
    assert fmt is sinh_tu_van.FORMAT and messages[0]["content"] == sinh_tu_van.SYSTEM
    assert "không phải JSON" in ai.asked[1][0][-1]["content"]
    assert len(rest.paths()) == 1


@pytest.mark.parametrize("result", [ChatResult("không phải JSON", None), ChatResult(None, "model_unavailable"),
                                    ChatResult(json.dumps({"giai_thich": "x"}), None)])
def test_bad_model_output_everywhere_is_503(consult, result):
    make, token = consult
    app, _, rest = make([result] * 3, [])
    r = post(app, token(role="tenant_admin"), LATER)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "ai_unavailable" and rest.calls == []


def test_no_model_is_503_before_any_tool(consult):
    make, token = consult
    app, ai, rest = make([], [])
    ai.chat_available = False
    r = post(app, token(role="tenant_admin"), ASK)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "ai_unavailable" and rest.calls == []


def test_too_many_turns_is_422(consult):
    make, token = consult
    app, ai, _ = make([], [])
    r = post(app, token(role="tenant_admin"), {"lich_su": [{"vai": "nguoi", "noi_dung": "x"}] * 41})
    assert r.status_code == 422 and ai.asked == []


def test_format_is_strict_everywhere():
    """API kiểu OpenAI (strict) từ chối schema có đối tượng thiếu required hay cho khóa lạ; gốc không là anyOf."""
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False and node["required"] == list(node["properties"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    for schema in (sinh_tu_van.FORMAT, sinh_tu_van.STEP, sinh_tu_van.STEP_TRA_LOI):
        assert schema["type"] == "object"
        walk(schema)


def test_prompt_knows_rules_and_real_approval():
    """#663, #664: luật cột và duyệt một, hai bước có thật, không còn trong "chưa hỗ trợ"; không gợi ô duyệt tự làm;
    quyền theo vai trò vẫn chưa có (RLS theo đơn vị)."""
    unsupported = sinh_tu_van.KHUNG.split("CHƯA hỗ trợ")[1].split("Quy tắc")[0]
    for gone in ("chọn nhiều", "mặc định", "min/max", "luật ngày", "liên kết", "duyệt nhiều bước"):
        assert gone not in unsupported
    assert "quyền xem, sửa khác nhau theo vai trò" in unsupported
    for key in ("nhieu_lua_chon", "lien_ket", "mac_dinh", "toi_thieu", "toi_da", "sau_cot", "bang_lien_ket",
                '"buoc"', "manager", "director", "tenant_admin", "trang_thai", "buoc_duyet", "y_kien_duyet",
                "nguoi_duyet", "luc_duyet"):
        assert key in sinh_tu_van.KHUNG, key
    assert sinh_tu_van.TRO_LY.count("Tình trạng duyệt") == 1                    # chỉ còn ở câu cấm
    column = sinh_tu_van.DAC_TA["properties"]["cot"]["items"]["properties"]
    assert set(sinh_tu_van.KIEU) <= set(column["kieu"]["enum"]) and "lien_ket" in sinh_tu_van.KIEU
    assert {"mac_dinh", "toi_thieu", "toi_da", "sau_cot", "bang_lien_ket"} <= set(column)
    step = sinh_tu_van.DAC_TA["properties"]["duyet"]["anyOf"][0]["properties"]["buoc"]["items"]
    assert step["required"] == ["vai", "nhan"]


# Chế độ sửa (#662): bản đang chạy đọc bằng sinh_tao.dac_ta (CSDL bỏ khóa null), kiểm thử bằng sinh_tao.sua
RUNNING = {"phien_ban": 1, "bang": "muon_phong", "nhan": {"vi": "Mượn phòng", "en": "Room loans"}, "gioi_thieu": "",
           "cot": [{"ten": "phong", "nhan": {"vi": "Phòng", "en": "Room"}, "kieu": "chu_ngan", "bat_buoc": True,
                    "khong_trung": False}], "bao_cao": [], "mau_in": []}
SDT = {"ten": "sdt", "nhan": {"vi": "Số điện thoại", "en": "Phone"}, "kieu": "chu_ngan", "bat_buoc": False,
       "khong_trung": False, "do_dai_toi_da": 20, "lua_chon": None, "goi_y": None}
EDIT = {"lich_su": [{"vai": "nguoi", "noi_dung": "Thêm ô số điện thoại"}], "dac_ta": None, "bang": "muon_phong"}


def test_edit_mode_reads_the_running_app_and_dry_runs_the_edit(consult):
    make, token = consult
    more = {**SPEC, "cot": [*SPEC["cot"], SDT]}
    app, ai, rest = make([tool("kiem_thu", dac_ta=more), answer("bao_thay_doi", "Em đã thêm ô Số điện thoại",
                                                                dac_ta=more)],
                         [OK, OK], specs={"muon_phong": RUNNING})
    t = token(role="tenant_admin")
    r = post(app, t, EDIT)
    assert r.status_code == 200, r.text
    out = r.json()
    assert set(out) == OLD_KEYS | NEW_KEYS
    assert [c.url.path for c in rest.calls] == ["/rpc/dac_ta", "/rpc/sua", "/rpc/sua"]      # không tự tìm mẫu, đã có
    assert json.loads(rest.calls[0].content) == {"bang": "muon_phong"}
    for call in rest.calls:
        assert call.headers["Authorization"] == f"Bearer {t}"
    for call in rest.calls[1:]:
        assert json.loads(call.content) == {"bang": "muon_phong", "dac_ta": more, "mo_ta": "", "thu": True}
    assert out["ok"] is True and out["dac_ta"] == more
    assert out["thay_doi"] == ["Đã thêm ô «Số điện thoại»"]                      # so với bản đang chạy
    assert out["buoc"][0] == {"cong_cu": "doc_ung_dung", "tom_tat": "Đã đọc ứng dụng «Mượn phòng» đang chạy"}
    messages, _ = ai.asked[0]
    assert messages[0]["content"] == sinh_tu_van.TRO_LY and "CHẾ ĐỘ SỬA" in messages[1]["content"]
    assert '"bang":"muon_phong"' in messages[1]["content"] and "khong_sua_duoc" in messages[1]["content"]
    # chưa có bản nháp trên trang: bản đang chạy là đặc tả hiện tại
    head, current = messages[2]["content"].split("\n", 1)
    assert head.startswith("Đặc tả hiện tại") and json.loads(current) == RUNNING


def test_edit_mode_lists_changes_against_the_running_app_not_the_draft(consult):
    make, token = consult
    draft = {**RUNNING, "cot": [*RUNNING["cot"], SDT]}                      # trang đã có một thay đổi chưa lưu
    note = {**SDT, "ten": "ghi_chu", "nhan": {"vi": "Ghi chú", "en": "Note"}}
    app, _, rest = make([answer("bao_thay_doi", "Em thêm ô Ghi chú", dac_ta={**draft, "cot": [*draft["cot"], note]})],
                        [OK], specs={"muon_phong": RUNNING})
    out = post(app, token(role="tenant_admin"), {**EDIT, "dac_ta": draft}).json()
    assert out["thay_doi"] == ["Đã thêm ô «Số điện thoại»", "Đã thêm ô «Ghi chú»"]


def test_edit_mode_refuses_an_app_of_another_unit_without_the_model(consult):
    make, token = consult
    app, ai, rest = make([], [], specs={})
    r = post(app, token(role="tenant_admin"), {**EDIT, "bang": "cua_don_vi_khac"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert set(out) == OLD_KEYS | NEW_KEYS
    assert out["ok"] is False and out["loi"] == [KHONG_CO] and out["dang"] == "hoi"
    assert out["loi_nhan"] == out["giai_thich"] == "Không có ứng dụng này do đơn vị tạo"      # lời của hàm CSDL
    assert ai.asked == [] and [c.url.path for c in rest.calls] == ["/rpc/dac_ta"]
    assert out["buoc"] == [{"cong_cu": "doc_ung_dung", "tom_tat": "Không đọc được ứng dụng «cua_don_vi_khac»"}]


def test_edit_mode_unsafe_change_gets_one_fix(consult):
    make, token = consult
    retyped = {**RUNNING, "cot": [{**RUNNING["cot"][0], "kieu": "so_nguyen"}]}
    refused = {"ok": False, "loi": [{"duong": "cot[0].kieu", "ma": "khong_sua_duoc",
                                     "thong_bao": "Không đổi kiểu của ô đã có; thêm ô mới nếu cần"}]}
    safe = {**RUNNING, "cot": [*RUNNING["cot"], {**SDT, "ten": "so_phong", "kieu": "so_nguyen"}]}
    app, ai, rest = make([answer("bao_thay_doi", "Em đổi ô Phòng thành số", dac_ta=retyped),
                          answer("cach_tam", "Ô Phòng đã có dữ liệu nên em thêm ô Số phòng, được không?",
                                 dac_ta=safe)], [refused, OK], specs={"muon_phong": RUNNING})
    out = post(app, token(role="tenant_admin"), EDIT).json()
    assert "khong_sua_duoc" in ai.asked[1][0][-1]["content"]
    assert out["ok"] is True and out["dac_ta"] == safe and len(rest.paths("/rpc/sua")) == 2


def test_edit_mode_fallback_also_uses_sua(consult):
    make, token = consult
    app, ai, rest = make([ChatResult("x", None), ChatResult("y", None), ChatResult(reply(SPEC), None)], [OK],
                         specs={"muon_phong": RUNNING})
    out = post(app, token(role="tenant_admin"), EDIT).json()
    assert out["dang"] == "de_xuat" and [c.url.path for c in rest.calls] == ["/rpc/dac_ta", "/rpc/sua"]
    messages, fmt = ai.asked[2]
    assert fmt is sinh_tu_van.FORMAT and "CHẾ ĐỘ SỬA" in messages[1]["content"]


def test_read_app_tool(consult):
    make, token = consult
    app, ai, rest = make([tool("doc_ung_dung", bang="muon_phong"), tool("doc_ung_dung", bang="Sai tên"),
                          answer("hoi", "Liên kết tới ứng dụng Mượn phòng nhé?")], [], specs={"muon_phong": RUNNING})
    out = post(app, token(role="tenant_admin"), LATER).json()
    first = json.loads(ai.asked[1][0][-1]["content"].split("\n", 1)[1])
    assert first == {"ok": True, "dac_ta": RUNNING, "loi": []}
    assert "Tham số sai cho doc_ung_dung" in ai.asked[2][0][-1]["content"]
    assert out["buoc"] == [{"cong_cu": "doc_ung_dung", "tom_tat": "Đã đọc ứng dụng «Mượn phòng» đang chạy"}]
    assert [c.url.path for c in rest.calls] == ["/rpc/dac_ta"]


@pytest.mark.parametrize("bang", ["Muon_phong", "a", "x" * 31, "muon phong", "rpc;drop"])
def test_bad_table_name_is_422(consult, bang):
    make, token = consult
    app, ai, rest = make([], [])
    r = post(app, token(role="tenant_admin"), {**EDIT, "bang": bang})
    assert r.status_code == 422 and ai.asked == [] and rest.calls == []
