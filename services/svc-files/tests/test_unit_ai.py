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
"""Mô hình AI theo đơn vị (#658): chặn SSRF, khóa gắn đơn vị, quyền, công tắc, phạm vi mô hình của một lượt."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import uuid

import httpx2
import pytest
from conftest import TENANT_A, FakeHasura, FakeVault
from fastapi.testclient import TestClient

from svc_files import unit_ai
from svc_files.app import create_app
from svc_files.assist.ai import ChatResult, NullAi
from svc_files.sealed import SealError


@pytest.mark.parametrize("ip", ["10.1.2.3", "172.16.0.1", "192.168.1.1", "127.0.0.1", "169.254.169.254", "100.64.0.1",
                                "0.0.0.0", "::1", "fd00::1", "fe80::1", "::ffff:10.0.0.1", "::ffff:127.0.0.1",
                                "2002:a00:1::1", "224.0.0.1", "64:ff9b::a00:1", "64:ff9b::7f00:1"])
def test_private_addresses_are_not_public(ip):
    assert not unit_ai.public_ip(ip)


@pytest.mark.parametrize("ip", ["1.1.1.1", "8.8.8.8", "2606:4700::1111", "64:ff9b::101:101"])
def test_public_addresses(ip):
    assert unit_ai.public_ip(ip)


@pytest.mark.parametrize("url", ["http://api.example.com/v1", "https://u:p@api.example.com/v1", "ftp://x/v1",
                                 "https://api.example.com/v1?x=1", "https://api.example.com/v1#a", "https:///v1",
                                 "https://api.example.com:99999/v1", "https://api example.com/v1"])
def test_bad_endpoints(url):
    with pytest.raises(unit_ai.EndpointError) as exc:
        unit_ai.endpoint_host(url)
    assert exc.value.code == "endpoint_invalid"


def test_endpoint_host_is_lowercase():
    assert unit_ai.endpoint_host("https://API.Example.com:8443/v1") == "api.example.com"


def test_name_resolving_inside_is_blocked_unless_allowed():
    with pytest.raises(unit_ai.EndpointError) as exc:
        asyncio.run(unit_ai.pick_ip("localhost", 443, ()))
    assert exc.value.code == "endpoint_blocked"
    assert unit_ai.public_ip(asyncio.run(unit_ai.pick_ip("localhost", 443, ("localhost",)))) is False


def test_pinned_transport_refuses_internal_address_at_connect():
    async def go():
        async with unit_ai.client("https://127.0.0.1/v1", "", ()) as http:
            await http.get("/models")
    with pytest.raises(httpx2.ConnectError, match="endpoint_blocked"):
        asyncio.run(go())


def test_pinned_transport_sends_to_the_checked_ip_with_the_original_name():
    seen = []

    def handler(request):
        seen.append((request.url.host, request.headers["host"], request.extensions.get("sni_hostname")))
        return httpx2.Response(200, json={"data": []})

    async def go():
        transport = unit_ai.PinnedTransport(("localhost",), inner=httpx2.MockTransport(handler))
        async with httpx2.AsyncClient(base_url="https://localhost/v1", transport=transport) as http:
            return (await http.get("/models")).status_code
    assert asyncio.run(go()) == 200
    [(host, header, sni)] = seen
    assert host in ("127.0.0.1", "::1") and header == "localhost" and sni == "localhost"


def test_forget_closes_the_old_client_only_after_running_turns_had_time(monkeypatch):
    class Client:
        closed = False

        async def aclose(self):
            Client.closed = True

    units = unit_ai.UnitAi(enabled=True, allowed=(), hasura=None, vault=None)
    monkeypatch.setattr(unit_ai, "CLOSE_AFTER_S", 0.05)

    async def go():
        units._cache[TENANT_A] = unit_ai._Cached(0.0, None, Client())
        units.forget(TENANT_A)
        await asyncio.sleep(0)
        early = Client.closed
        await asyncio.sleep(0.1)
        return early, Client.closed
    assert asyncio.run(go()) == (False, True)
    assert not units._closing


def test_key_is_bound_to_the_tenant():
    vault = FakeVault()
    units = unit_ai.UnitAi(enabled=True, allowed=(), hasura=FakeHasura(), vault=vault)
    a, b = TENANT_A, uuid.uuid4()
    wrapped, sealed = asyncio.run(units.seal_key(a, "khoa-thu"))
    row = unit_ai.Row("https://api.example.com/v1", "m", wrapped, sealed, "u", "t")
    assert asyncio.run(units.open_key(a, row)) == "khoa-thu"
    with pytest.raises(SealError):
        asyncio.run(units.open_key(b, row))


def test_no_vault_means_no_saved_key():
    units = unit_ai.UnitAi(enabled=True, allowed=(), hasura=FakeHasura(), vault=None)
    with pytest.raises(unit_ai.EndpointError) as exc:
        asyncio.run(units.seal_key(TENANT_A, "khoa-thu"))
    assert exc.value.code == "vault_unavailable"


class Writer(NullAi):
    def __init__(self, name: str) -> None:
        self.chat_model, self.calls = name, 0

    @property
    def chat_available(self) -> bool:
        return True

    async def chat(self, messages, *, format, options, timeout_s):
        self.calls += 1
        return ChatResult('{"ok": true}', None)


class Units:
    enabled = True

    def __init__(self, got) -> None:
        self.got = got

    async def for_tenant(self, tenant_id):
        if isinstance(self.got, Exception):
            raise self.got
        return self.got


def test_scope_sends_the_turn_to_the_unit_model_and_back():
    default, unit = Writer("mac-dinh"), Writer("don-vi")
    scoped = unit_ai.ScopedAi(default, default_host=None)

    async def turn(units):
        async with unit_ai.unit_scope(units, TENANT_A):
            await scoped.chat([], format={}, options={}, timeout_s=1)
            return scoped.chat_model, scoped.chat_host

    assert asyncio.run(turn(Units((unit, "api.example.com")))) == ("don-vi", "api.example.com")
    assert asyncio.run(turn(Units(None))) == ("mac-dinh", None)
    assert (default.calls, unit.calls) == (1, 1)
    assert scoped.chat_model == "mac-dinh"


def test_broken_unit_config_does_not_fall_back_to_the_default():
    default = Writer("mac-dinh")
    scoped = unit_ai.ScopedAi(default)

    async def turn():
        async with unit_ai.unit_scope(Units(RuntimeError("két")), TENANT_A):
            return scoped.chat_available

    assert asyncio.run(turn()) is False and default.calls == 0


@pytest.fixture
def unit_app(settings, scanner, store, verifier, meili, vault, make_token):
    def make(enabled: bool):
        s = dataclasses.replace(settings, ask_unit_api=enabled)
        return create_app(s, scanner=scanner, store=store, verifier=verifier, hasura=FakeHasura(), meili=meili,
                          vault=vault)
    return make, make_token


def test_only_tenant_admin_reads_the_setting(unit_app):
    make, token = unit_app
    with TestClient(make(True)) as c:
        r = c.get("/api/ai/don-vi", headers={"Authorization": f"Bearer {token(role='clerk')}"})
    assert r.status_code == 403


def test_switch_off_refuses_changes(unit_app):
    make, token = unit_app
    auth = {"Authorization": f"Bearer {token(role='tenant_admin')}"}
    with TestClient(make(False)) as c:
        got = c.get("/api/ai/don-vi", headers=auth)
        r = c.post("/api/ai/don-vi/mo-hinh", json={"endpoint": "https://api.example.com/v1", "khoa": "k"},
                   headers=auth)
    assert got.status_code == 200 and got.json()["bat"] is False and got.json()["cau_hinh"] is None
    assert r.status_code == 409 and r.json()["detail"]["code"] == "unit_api_off"


def test_internal_endpoint_is_refused_before_any_request(unit_app, caplog):
    make, token = unit_app
    auth = {"Authorization": f"Bearer {token(role='tenant_admin')}"}
    with TestClient(make(True)) as c:
        r = c.post("/api/ai/don-vi/mo-hinh", json={"endpoint": "https://127.0.0.1/v1", "khoa": "k"}, headers=auth)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "endpoint_blocked"
    logged = [json.loads(m) for m in caplog.messages if "ai.unit_endpoint_failed" in m]
    assert logged == [{"event": "ai.unit_endpoint_failed", "host": "127.0.0.1", "code": "endpoint_blocked",
                       "message": "Endpoint trỏ vào địa chỉ nội bộ: không được phép"}]
    assert "k" not in logged[0].values()


@pytest.mark.parametrize("endpoint", ["http://api.example.com/v1", "https://u:p@api.example.com/v1"])
def test_malformed_endpoint_is_a_400_not_a_500(unit_app, caplog, endpoint):
    make, token = unit_app
    auth = {"Authorization": f"Bearer {token(role='tenant_admin')}"}
    with TestClient(make(True)) as c:
        r = c.post("/api/ai/don-vi/mo-hinh", json={"endpoint": endpoint, "khoa": "k"}, headers=auth)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "endpoint_invalid"
    logged = [json.loads(m) for m in caplog.messages if "ai.unit_endpoint_failed" in m]
    assert [(x["host"], x["code"]) for x in logged] == [(None, "endpoint_invalid")]


class SavingHasura(FakeHasura):
    """Hasura giả chấp nhận các câu quản trị của cấu hình AI đơn vị."""

    async def admin(self, query: str, variables: dict, headers: dict | None = None) -> dict:
        self.admin_queries.append(query)
        if "e" in variables:
            assert "insert_core_audit_log" in query      # cùng mutation với dòng cấu hình
            self.audits.append(variables["e"])
        return {"core_users": [{"id": "lead"}]} if "Directors" in query else {}


def test_save_and_drop_go_to_the_audit_log_without_the_key(settings, scanner, store, verifier, meili, vault,
                                                           make_token, monkeypatch):
    async def models(url, key, allowed):
        return ["m1"]
    monkeypatch.setattr(unit_ai, "list_models", models)
    hasura = SavingHasura()
    hasura.audits = []
    app = create_app(dataclasses.replace(settings, ask_unit_api=True), scanner=scanner, store=store,
                     verifier=verifier, hasura=hasura, meili=meili, vault=vault)
    auth = {"Authorization": f"Bearer {make_token(role='tenant_admin')}"}
    with TestClient(app) as c:
        saved = c.post("/api/ai/don-vi", json={"endpoint": "https://api.example.com/v1", "khoa": "khoa123",
                                                "model": "m1"}, headers=auth)
        dropped = c.post("/api/ai/don-vi/xoa", headers=auth)
    assert saved.status_code == 200 and dropped.status_code == 200
    assert [(e["tenant_id"], e["action"], e["entity"], e["entity_id"]) for e in hasura.audits] == \
        [(str(TENANT_A), "ai.unit_changed", "core.tenant_ai", str(TENANT_A))] * 2
    assert hasura.audits[0]["diff"] == {"host": "api.example.com", "model": "m1", "key_changed": True}
    assert hasura.audits[1]["diff"] == {"host": None, "model": None, "key_changed": True}
    assert "khoa123" not in repr(hasura.audits) and not hasura.events
