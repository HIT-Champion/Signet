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

"""Tư vấn tạo ứng dụng sinh (#637): chỉ quản trị đơn vị, xem trước bằng token người gọi, mô hình sửa một lần khi
bộ kiểm của CSDL báo lỗi đặc tả, đầu ra mô hình ép theo schema strict."""

from __future__ import annotations

import json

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


def reply(spec: dict) -> str:
    return json.dumps({"giai_thich": "Mỗi lượt mượn là một dòng", "goi_y": ["Thêm số người"], "cau_hoi": [],
                       "chua_ho_tro": [], "dac_ta": spec}, ensure_ascii=False)


class FakeAi(NullAi):
    chat_available = True

    def __init__(self, replies: list[ChatResult]) -> None:
        self.replies, self.asked = replies, []

    async def chat(self, messages, *, format, options, timeout_s):
        self.asked.append((messages, format))
        return self.replies.pop(0)


class FakeRest:
    def __init__(self, results: list[dict]) -> None:
        self.results, self.calls = results, []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append(request)
        if request.url.path != "/rpc/tao" or request.headers.get("Content-Profile") != "sinh_tao":
            return httpx2.Response(404, json={"code": "PGRST202"})
        return httpx2.Response(200, json=self.results.pop(0))


OK = {"ok": True, "bang": "muon_phong", "duong_dan": "/sinh/#/muon_phong", "thao_tac": ["Tạo bảng"], "sql": "…",
      "xem_truoc": {"properties": {}}, "loi": []}
BAD = {"ok": False, "loi": [{"duong": "bang", "ma": "ten_sai", "thong_bao": "Tên sai"}]}


@pytest.fixture
def consult(settings, scanner, store, verifier, meili, vault, make_token):
    def make(replies: list[ChatResult], results: list[dict]):
        ai, rest = FakeAi(replies), FakeRest(results)
        app = create_app(settings, scanner=scanner, store=store, verifier=verifier, hasura=FakeHasura(), meili=meili,
                         vault=vault, ai=ai, rest=httpx2.AsyncClient(base_url="http://rest:3000",
                                                                     transport=httpx2.MockTransport(rest)))
        return app, ai, rest

    return make, make_token


def post(app, token: str, body: dict) -> httpx2.Response:
    with TestClient(app) as c:
        return c.post("/api/sinh/tu-van", json=body, headers={"Authorization": f"Bearer {token}"})


ASK = {"lich_su": [{"vai": "nguoi", "noi_dung": "Phòng CTSV cần quản lý mượn phòng"}], "dac_ta": None}


def test_only_tenant_admin(consult):
    make, token = consult
    app, ai, rest = make([], [])
    r = post(app, token(role="clerk"), ASK)
    assert r.status_code == 403 and ai.asked == [] and rest.calls == []


def test_answer_is_checked_with_the_callers_token(consult):
    make, token = consult
    app, ai, rest = make([ChatResult(reply(SPEC), None)], [OK])
    t = token(role="tenant_admin")
    r = post(app, t, {**ASK, "dac_ta": SPEC})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["giai_thich"] == "Mỗi lượt mượn là một dòng" and out["dac_ta"] == SPEC
    assert out["ok"] is True and out["xem_truoc"] == {"properties": {}} and out["loi"] == []
    [call] = rest.calls
    assert call.headers["Authorization"] == f"Bearer {t}"
    assert json.loads(call.content) == {"dac_ta": SPEC, "mo_ta": "", "thu": True}       # chỉ xem trước
    messages, fmt = ai.asked[0]
    assert fmt is sinh_tu_van.FORMAT and messages[0]["role"] == "system"
    assert "Đặc tả hiện tại" in messages[1]["content"] and messages[-1]["role"] == "user"


def test_spec_errors_get_one_fix(consult):
    make, token = consult
    fixed = {**SPEC, "bang": "muon_phong_2"}
    app, ai, rest = make([ChatResult(reply({**SPEC, "bang": "Mượn"}), None), ChatResult(reply(fixed), None)],
                         [BAD, OK])
    out = post(app, token(role="tenant_admin"), ASK).json()
    assert out["ok"] is True and out["dac_ta"] == fixed and len(rest.calls) == 2
    assert "ten_sai" in ai.asked[1][0][-1]["content"]                                  # lỗi gửi lại mô hình


@pytest.mark.parametrize("code", ["tat", "qua_han_muc"])
def test_errors_not_in_the_spec_are_not_retried(consult, code):
    make, token = consult
    app, ai, rest = make([ChatResult(reply(SPEC), None)], [{"ok": False, "loi": [{"ma": code, "duong": ""}]}])
    out = post(app, token(role="tenant_admin"), ASK).json()
    assert out["ok"] is False and out["loi"][0]["ma"] == code and len(ai.asked) == 1


@pytest.mark.parametrize("result", [ChatResult("không phải JSON", None), ChatResult(None, "model_unavailable"),
                                    ChatResult(json.dumps({"giai_thich": "x"}), None)])
def test_bad_model_output_is_503(consult, result):
    make, token = consult
    app, _, rest = make([result], [])
    r = post(app, token(role="tenant_admin"), ASK)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "ai_unavailable" and rest.calls == []


def test_too_many_turns_is_422(consult):
    make, token = consult
    app, ai, _ = make([], [])
    r = post(app, token(role="tenant_admin"), {"lich_su": [{"vai": "nguoi", "noi_dung": "x"}] * 21})
    assert r.status_code == 422 and ai.asked == []


def test_format_is_strict_everywhere():
    """API kiểu OpenAI (strict) từ chối schema có đối tượng thiếu required hay cho khóa lạ."""
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False and node["required"] == list(node["properties"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(sinh_tu_van.FORMAT)
