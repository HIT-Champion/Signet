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

"""Cảnh báo vận hành (alerts.py, #284): đọc webhook của Alertmanager, token, gửi quản trị mọi đơn vị, chống trùng;
người nhận quản trị đơn vị chọn, tắt tạm qua API của Alertmanager kèm sổ kiểm toán (#660).

Đường thật Prometheus → Alertmanager → svc-workflow → chuông: ``make demo-canh-bao`` (bước CI luồng chính)."""

from __future__ import annotations

import copy
import json
import re
import uuid
from datetime import datetime
from pathlib import Path

import httpx2
import pytest
from fastapi.testclient import TestClient

from conftest import OTHER, SCHEMAS, TENANT
from svc_workflow.alerts import KIND, MAX_ALERTS, BadAlert, parse
from svc_workflow.app import create_app
from svc_workflow.config import ConfigError, Settings

TOKEN = "gia-lap-" * 4      # giả lập; ít ký tự khác nhau để gitleaks không coi là khóa thật
ENV = {
    "HASURA_ADMIN_SECRET": "h", "MOC_ACTION_SECRET": "bi-mat-action", "FLOWABLE_ADMIN_PASSWORD": "f",
    "MOC_DIRECTORY_CLIENT_SECRET": "d", "MOC_DIRECTORY_SYNC_INTERVAL_S": "0", "MOC_RECONCILE_INTERVAL_S": "0",
    "MOC_PROCESSES_DIR": "/khong-co", "MOC_SCHEMAS_DIR": str(SCHEMAS), "MOC_ALERT_TOKEN": TOKEN,
}
STARTS = "2026-10-28T09:00:00.123456789Z"
ALERT = {
    "status": "firing",
    "labels": {"alertname": "ComponentDown", "severity": "critical", "component": "hasura", "critical": "true",
               "instance": "svc-files:8000", "job": "svc-files"},
    "annotations": {"summary": "Thành phần hasura gián đoạn — cả Signet ngừng phục vụ"},
    "startsAt": STARTS, "endsAt": "0001-01-01T00:00:00Z",
    "generatorURL": "http://prometheus:9090/graph?g0.expr=moc_component_up", "fingerprint": "4f2a0c1e9b8d7a65",
}
# thân webhook phiên bản 4 như Alertmanager gửi (receiver "signet" trong platform/monitoring/alertmanager.yml)
BODY = {
    "version": "4", "groupKey": '{}:{alertname="ComponentDown"}', "truncatedAlerts": 0, "status": "firing",
    "receiver": "signet", "groupLabels": {"alertname": "ComponentDown"}, "commonLabels": {}, "commonAnnotations": {},
    "externalURL": "http://alertmanager:9093", "alerts": [ALERT],
}


def resolved(body: dict) -> dict:
    out = copy.deepcopy(body)
    out["status"] = "resolved"
    for alert in out["alerts"]:
        alert.update(status="resolved", endsAt="2026-10-28T09:07:30Z")
    return out


# --- đọc webhook ----------------------------------------------------------------------------------------------------

def test_parse_keeps_rule_text_and_drops_other_labels():
    [(key, data)] = parse(BODY)
    assert key == f"{KIND}:4f2a0c1e9b8d7a65:{STARTS}:firing"
    assert data == {"status": "firing", "alert": "ComponentDown", "severity": "critical", "component": "hasura",
                    "message": "Thành phần hasura gián đoạn — cả Signet ngừng phục vụ", "starts_at": STARTS}
    [(key, data)] = parse(resolved(BODY))
    assert key.endswith(":resolved") and data["ends_at"] == "2026-10-28T09:07:30Z"


def test_parse_cleans_text_and_falls_back_to_the_alert_name():
    alert = {**ALERT, "labels": {"alertname": "SlowRoute", "route": "graph\nql"}, "annotations": {}}
    [(_, data)] = parse({"alerts": [alert]})
    assert data["message"] == "SlowRoute" and data["route"] == "graph ql" and data["severity"] == ""
    alert = {**ALERT, "annotations": {"summary": "x\x00" * 400}}
    [(_, data)] = parse({"alerts": [alert]})
    assert len(data["message"]) == 300 and data["message"].endswith("…") and "\x00" not in data["message"]


@pytest.mark.parametrize("body", [
    [], {"alerts": {}}, {"alerts": []}, {"alerts": [ALERT] * (MAX_ALERTS + 1)}, {"alerts": ["x"]},
    {"alerts": [{**ALERT, "status": "pending"}]},
    {"alerts": [{**ALERT, "fingerprint": "../../etc"}]},
    {"alerts": [{**ALERT, "fingerprint": 42}]},
    {"alerts": [{**ALERT, "startsAt": "hôm qua"}]},
    {"alerts": [{**ALERT, "labels": {"severity": "critical"}}]},
    {"alerts": [{**ALERT, "annotations": "tóm tắt"}]},
])
def test_parse_rejects_what_alertmanager_never_sends(body):
    with pytest.raises(BadAlert):
        parse(body)


# --- route ----------------------------------------------------------------------------------------------------------

class NoDirectory:
    async def aclose(self) -> None: ...


def admin(user: str) -> dict:
    return {"id": user, "department_id": None, "role": "tenant_admin", "enabled": True}


@pytest.fixture
def admins(hasura):
    """Một quản trị ở TENANT, một ở đơn vị khác; người dùng vai trò khác không nhận cảnh báo."""
    hasura.users["u-admin"] = admin("u-admin")
    hasura.tenant_users[OTHER] = {"u-admin-kt": admin("u-admin-kt"),
                                  "u-staff-kt": {**admin("u-staff-kt"), "role": "staff"},
                                  "u-admin-cu": {**admin("u-admin-cu"), "enabled": False}}
    return hasura


def client_for(hasura, flowable, env=ENV):
    app = create_app(Settings.from_env(env), hasura=hasura, flowable=flowable,  # type: ignore[arg-type]
                     directory=NoDirectory())  # type: ignore[arg-type]
    return TestClient(app)


def post(client, body=BODY, token=TOKEN, scheme="Bearer"):
    headers = {"Authorization": f"{scheme} {token}"} if token is not None else {}
    return client.post("/ops/alerts", json=body, headers=headers)


def test_alert_reaches_the_admins_of_every_tenant_once(admins, flowable):
    with client_for(admins, flowable) as client:
        assert post(client).status_code == 204
        assert post(client).status_code == 204          # Alertmanager gửi lại (repeat_interval): không thêm dòng
        assert post(client, resolved(BODY)).status_code == 204
    got = [(n["user_id"], n["tenant_id"], n["data"]["status"]) for n in admins.notifications]
    assert sorted(got) == sorted([("u-admin", TENANT, "firing"), ("u-admin-kt", OTHER, "firing"),
                                  ("u-admin", TENANT, "resolved"), ("u-admin-kt", OTHER, "resolved")])
    assert {(n["kind"], n["document_id"]) for n in admins.notifications} == {(KIND, None)}


def test_alert_that_fires_again_later_is_a_new_notification(admins, flowable):
    again = copy.deepcopy(BODY)
    again["alerts"][0]["startsAt"] = "2026-10-28T11:00:00Z"
    with client_for(admins, flowable) as client:
        for body in (BODY, resolved(BODY), again):
            assert post(client, body).status_code == 204
    assert [n["data"]["status"] for n in admins.notifications if n["user_id"] == "u-admin"] == [
        "firing", "resolved", "firing"]


@pytest.mark.parametrize(("token", "scheme"), [(None, "Bearer"), ("sai-" * 5, "Bearer"),
                                              (TOKEN, "Basic"), (TOKEN + "x", "Bearer"), ("", "Bearer")])
def test_wrong_or_missing_token_is_refused(admins, flowable, token, scheme):
    with client_for(admins, flowable) as client:
        r = post(client, token=token, scheme=scheme)
    assert r.status_code == 401 and r.json()["detail"]["code"] == "unauthorized"
    assert r.headers["www-authenticate"] == "Bearer"
    assert admins.notifications == []


def test_route_is_off_without_a_token(admins, flowable):
    env = {k: v for k, v in ENV.items() if k != "MOC_ALERT_TOKEN"}
    with client_for(admins, flowable, env) as client:
        assert post(client).status_code == 404
        assert post(client, token="").status_code == 404
    assert admins.notifications == []


def test_bad_body_is_400(admins, flowable):
    with client_for(admins, flowable) as client:
        r = client.post("/ops/alerts", content=b"{khong-phai-json", headers={"Authorization": f"Bearer {TOKEN}"})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_request"
        assert post(client, {"alerts": []}).status_code == 400
    assert admins.notifications == []


def test_database_down_is_503_so_alertmanager_retries(admins, flowable):
    admins.fail_notify = True
    with client_for(admins, flowable) as client:
        r = post(client)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "database_unavailable"


def test_token_is_checked_and_never_printed():
    settings = Settings.from_env(ENV)
    assert settings.alert_token == TOKEN and TOKEN not in repr(settings)
    assert Settings.from_env({**ENV, "MOC_ALERT_TOKEN": " "}).alert_token == ""
    for bad in ("ngan", "co dau cach 0123456789", "x" * 201):
        with pytest.raises(ConfigError, match="MOC_ALERT_TOKEN"):
            Settings.from_env({**ENV, "MOC_ALERT_TOKEN": bad})


# --- người nhận (#660) ----------------------------------------------------------------------------------------------

def test_chosen_recipients_replace_the_admins_of_their_own_unit_only(admins, flowable):
    admins.users["u-it"] = {**admin("u-it"), "role": "staff"}
    admins.alert_recipients[TENANT] = {"u-it"}
    with client_for(admins, flowable) as client:
        assert post(client).status_code == 204
    # đơn vị đã chọn: chỉ người được chọn (quản trị không nhận nữa); đơn vị chưa chọn: mọi quản trị như cũ
    assert sorted((n["user_id"], n["tenant_id"]) for n in admins.notifications) == [
        ("u-admin-kt", OTHER), ("u-it", TENANT)]


def test_recipient_whose_account_is_closed_falls_back_to_the_admins(admins, flowable):
    admins.users["u-nghi"] = {**admin("u-nghi"), "role": "staff", "enabled": False}
    admins.alert_recipients[TENANT] = {"u-nghi", "u-khong-co"}
    with client_for(admins, flowable) as client:
        assert post(client).status_code == 204
    assert {n["user_id"] for n in admins.notifications if n["tenant_id"] == TENANT} == {"u-admin"}


# --- tắt tạm (#660) -------------------------------------------------------------------------------------------------

class FakeAlertmanager:
    """API v2 của Alertmanager: lệnh tắt (tạo, đọc, gỡ = hết hạn), cảnh báo đang giữ; ghi lại thân các lần tạo."""

    def __init__(self) -> None:
        self.silences: dict[str, dict] = {}
        self.alerts: list = []
        self.posted: list[dict] = []
        self.down = False

    def add(self, created_by: str, alertname: str = "SlowRoute", state: str = "active") -> str:
        sid = str(uuid.uuid4())
        self.silences[sid] = {"id": sid, "status": {"state": state}, "createdBy": created_by, "comment": "bảo trì",
                              "startsAt": "2026-12-08T01:00:00Z", "endsAt": "2026-12-08T05:00:00Z",
                              "matchers": [{"name": "alertname", "value": alertname, "isRegex": False,
                                            "isEqual": True}]}
        return sid

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if self.down:
            raise httpx2.ConnectError("không tới được", request=request)
        method, path = request.method, request.url.path
        if (method, path) == ("GET", "/api/v2/silences"):
            return httpx2.Response(200, json=list(self.silences.values()))
        if (method, path) == ("GET", "/api/v2/alerts"):
            return httpx2.Response(200, json=self.alerts)
        if (method, path) == ("POST", "/api/v2/silences"):
            body = json.loads(request.content)
            self.posted.append(body)
            sid = str(uuid.uuid4())
            self.silences[sid] = {**body, "id": sid, "status": {"state": "active"}}
            return httpx2.Response(200, json={"silenceID": sid})
        sid = path.removeprefix("/api/v2/silence/")
        if sid in self.silences and method == "GET":
            return httpx2.Response(200, json=self.silences[sid])
        if sid in self.silences and method == "DELETE":
            self.silences[sid]["status"] = {"state": "expired"}
            return httpx2.Response(200)
        return httpx2.Response(404, json="silence not found")


@pytest.fixture
def am() -> FakeAlertmanager:
    return FakeAlertmanager()


def am_client(hasura, flowable, am):
    client = client_for(hasura, flowable)
    client.app.state.alerts.alertmanager = httpx2.AsyncClient(base_url="http://alertmanager:9093",
                                                              transport=httpx2.MockTransport(am))
    return client


def action(client, name, payload=None, *, user="u-admin", tenant=TENANT, role="tenant_admin", secret="bi-mat-action"):
    body = {"action": {"name": name}, "input": payload or {},
            "session_variables": {"x-hasura-role": role, "x-hasura-user-id": user, "x-hasura-tenant-id": str(tenant)}}
    return client.post(f"/actions/alerts/{name}", json=body, headers={"X-Moc-Action-Secret": secret})


def audit_rows(hasura) -> list[dict]:
    return [w[1]["e"] for w in hasura.writes if w[0] == "GhiSoTatCanhBao"]


QUIET = {"alertname": "SlowRoute", "hours": 4, "comment": "Nâng cấp Hasura\ntối nay"}


def test_admin_silences_an_alert_lists_it_and_removes_it_with_audit(hasura, flowable, am):
    with am_client(hasura, flowable, am) as client:
        r = action(client, "silenceAlert", QUIET)
        assert r.status_code == 200
        [(sid, sent)] = [(s["id"], p) for s, p in zip(am.silences.values(), am.posted, strict=True)]
        assert sent["matchers"] == [{"name": "alertname", "value": "SlowRoute", "isRegex": False, "isEqual": True}]
        assert sent["createdBy"] == f"signet:{TENANT}:u-admin" and sent["comment"] == "Nâng cấp Hasura tối nay"
        hours = datetime.fromisoformat(sent["endsAt"]) - datetime.fromisoformat(sent["startsAt"])
        assert hours.total_seconds() == 4 * 3600
        [row] = r.json()["silences"]
        assert row | {"starts_at": None} == {
            "id": sid, "matchers": 'alertname="SlowRoute"', "alertname": "SlowRoute", "starts_at": None,
            "ends_at": sent["endsAt"], "comment": "Nâng cấp Hasura tối nay", "unit": str(TENANT)[:8],
            "created_by": "u-admin", "mine": True}

        # quản trị đơn vị khác thấy lệnh (cả bản cài bị tắt) và đơn vị tạo, không thấy ai tạo, không gỡ được
        [seen] = action(client, "alertSilences", user="u-admin-kt", tenant=OTHER).json()["silences"]
        assert (seen["mine"], seen["created_by"], seen["unit"]) == (False, None, str(TENANT)[:8])
        r = action(client, "unsilenceAlert", {"id": sid}, user="u-admin-kt", tenant=OTHER)
        assert r.status_code == 403 and r.json()["extensions"]["code"] == "not_yours"
        assert am.silences[sid]["status"]["state"] == "active"

        r = action(client, "unsilenceAlert", {"id": sid})
        assert r.status_code == 200 and r.json()["silences"] == []
        assert am.silences[sid]["status"]["state"] == "expired"
    created, removed = audit_rows(hasura)
    assert created == {"actor_id": "u-admin", "actor_kind": "user", "request_id": created["request_id"],
                       "action": "alert.silenced", "entity": "ops.silence", "entity_id": sid,
                       "diff": {"alertname": "SlowRoute", "hours": 4, "ends_at": sent["endsAt"],
                                "comment": "Nâng cấp Hasura tối nay"}}
    assert created["request_id"]                    # mã yêu cầu để nối sổ với nhật ký
    assert (removed["action"], removed["entity_id"], removed["diff"]) == (
        "alert.unsilenced", sid, {"alertname": "SlowRoute", "ends_at": sent["endsAt"]})
    # chỉ dòng sổ của đơn vị người làm
    assert {w[2].tenant_id for w in hasura.writes if w[0] == "GhiSoTatCanhBao"} == {TENANT}


def test_board_lists_live_silences_and_the_alerts_alertmanager_holds(hasura, flowable, am):
    am.add("admin")                                         # tạo bằng amtool trong container
    am.add(f"signet:{TENANT}:u-admin", "Cu", state="expired")
    am.alerts = [{"labels": {"alertname": "ComponentDown"}, "annotations": {"summary": "Thành phần csdl gián đoạn"}},
                 {"labels": {"alertname": "ComponentDown"}, "annotations": {"summary": "Thành phần tim-kiem…"}},
                 {"labels": {"alertname": "DemoCanhBao"}}, {"labels": {"alertname": "sai tên"}}, "rác"]
    with am_client(hasura, flowable, am) as client:
        board = action(client, "alertSilences").json()
    [row] = board["silences"]
    assert (row["alertname"], row["unit"], row["mine"], row["created_by"]) == ("SlowRoute", None, False, None)
    assert board["alerts"] == [{"alertname": "ComponentDown", "summary": "Thành phần csdl gián đoạn"},
                               {"alertname": "DemoCanhBao", "summary": "DemoCanhBao"}]


@pytest.mark.parametrize("payload", [
    {**QUIET, "alertname": "Slow Route"}, {**QUIET, "alertname": ""}, {**QUIET, "alertname": 5},
    {**QUIET, "alertname": "x" * 101}, {**QUIET, "hours": 0}, {**QUIET, "hours": 169}, {**QUIET, "hours": "4"},
    {**QUIET, "hours": 4.5}, {**QUIET, "hours": True}, {**QUIET, "comment": ""}, {**QUIET, "comment": " \x00 "},
    {**QUIET, "comment": "x" * 301}, {**QUIET, "comment": None}, {"alertname": "SlowRoute", "hours": 4},
])
def test_silence_input_is_checked_before_alertmanager_is_called(hasura, flowable, am, payload):
    with am_client(hasura, flowable, am) as client:
        r = action(client, "silenceAlert", payload)
    assert r.status_code == 400 and r.json()["extensions"]["code"] == "bad_request"
    assert am.posted == [] and audit_rows(hasura) == []


def test_only_hasura_and_tenant_admins_may_call(hasura, flowable, am):
    with am_client(hasura, flowable, am) as client:
        assert action(client, "alertSilences", secret="sai").status_code == 401
        for role in ("director", "clerk", "service", "tu_dong"):
            r = action(client, "silenceAlert", QUIET, role=role)
            assert r.status_code == 403 and r.json()["extensions"]["code"] == "forbidden"
        assert action(client, "silenceEverything").status_code == 400
        r = client.post("/actions/alerts/alertSilences", content=b"{khong-phai-json",
                        headers={"X-Moc-Action-Secret": "bi-mat-action"})
        assert r.status_code == 400
    assert am.posted == []


def test_unsilence_refuses_bad_unknown_expired_and_amtool_silences(hasura, flowable, am):
    by_amtool = am.add("admin")
    expired = am.add(f"signet:{TENANT}:u-admin", state="expired")
    with am_client(hasura, flowable, am) as client:
        assert action(client, "unsilenceAlert", {"id": "../../-/reload"}).status_code == 400
        assert action(client, "unsilenceAlert", {"id": str(uuid.uuid4())}).status_code == 404
        assert action(client, "unsilenceAlert", {"id": expired}).status_code == 404
        r = action(client, "unsilenceAlert", {"id": by_amtool})
        assert r.status_code == 403 and r.json()["extensions"]["code"] == "not_yours"
    assert am.silences[by_amtool]["status"]["state"] == "active" and audit_rows(hasura) == []


def test_silence_without_an_audit_row_is_removed_at_once(hasura, flowable, am):
    hasura.fail_writes = "Không gọi được Hasura"
    with am_client(hasura, flowable, am) as client:
        r = action(client, "silenceAlert", QUIET)
    assert r.status_code == 503 and r.json()["extensions"]["code"] == "unavailable"
    [silence] = am.silences.values()
    assert silence["status"]["state"] == "expired"


def test_alertmanager_unreachable_is_503(hasura, flowable, am):
    am.down = True
    with am_client(hasura, flowable, am) as client:
        for name, payload in (("alertSilences", None), ("silenceAlert", QUIET)):
            r = action(client, name, payload)
            assert r.status_code == 503 and r.json()["extensions"]["code"] == "alertmanager_unavailable"
    assert audit_rows(hasura) == []


def test_hasura_metadata_routes_the_actions_here_for_tenant_admins_only():
    root = Path(__file__).resolve().parents[3]
    sdl = (root / "db" / "metadata" / "actions.graphql").read_text(encoding="utf-8")
    for line in ("alertSilences: AlertSilences!",
                 "silenceAlert(alertname: String!, hours: Int!, comment: String!): AlertSilences!",
                 "unsilenceAlert(id: String!): AlertSilences!"):
        assert line in sdl
    meta = (root / "db" / "metadata" / "actions.yaml").read_text(encoding="utf-8")
    for name in ("alertSilences", "silenceAlert", "unsilenceAlert"):
        block = re.search(rf"^  - name: {name}\n(.*?)(?=^  - name: |^custom_types:)", meta, re.S | re.M)
        assert block and f"/actions/alerts/{name}'" in block.group(1), name
        assert re.findall(r"- role: (\w+)", block.group(1)) in (["tenant_admin"], []), name   # [] = *alert_admin
    assert "permissions: &alert_admin\n      - role: tenant_admin\n" in meta
    for name in ("AlertSilences", "AlertSilence", "HeldAlert"):
        assert f"    - name: {name}\n" in meta, name
