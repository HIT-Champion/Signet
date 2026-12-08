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
import re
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


# --- tắt tạm theo đơn vị (#660) ------------------------------------------------------------------------------------

class FakeAlertmanager:
    """API v2 của Alertmanager: chỉ danh sách cảnh báo đang giữ; ghi lại mọi yêu cầu để chắc không ai tạo lệnh tắt."""

    def __init__(self) -> None:
        self.alerts: list = []
        self.calls: list[tuple[str, str]] = []
        self.down = False

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append((request.method, request.url.path))
        if self.down:
            raise httpx2.ConnectError("không tới được", request=request)
        if (request.method, request.url.path) == ("GET", "/api/v2/alerts"):
            return httpx2.Response(200, json=self.alerts)
        return httpx2.Response(404, json="not found")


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
    return [w[1]["e"] for w in hasura.writes if w[0] in ("TatCanhBao", "BatLaiCanhBao")]


QUIET = {"alertname": "ComponentDown", "hours": 4, "reason": "Nâng cấp Hasura\ntối nay"}


def test_admin_mutes_an_alert_for_their_own_unit_only_with_audit(admins, flowable, am):
    with am_client(admins, flowable, am) as client:
        r = action(client, "muteAlert", QUIET)
        assert r.status_code == 200 and r.json()["alerts"] == []
        [row] = r.json()["mutes"]
        assert {k: row[k] for k in ("alertname", "reason", "created_by")} == {
            "alertname": "ComponentDown", "reason": "Nâng cấp Hasura tối nay", "created_by": "u-admin"}
        hours = datetime.fromisoformat(row["ends_at"]) - datetime.fromisoformat(row["created_at"])
        assert hours.total_seconds() == 4 * 3600
        # đơn vị khác không thấy, vẫn nhận; đơn vị tắt không nhận cả lúc bật lẫn lúc hết
        assert action(client, "alertMutes", user="u-admin-kt", tenant=OTHER).json()["mutes"] == []
        assert post(client).status_code == 204 and post(client, resolved(BODY)).status_code == 204
        assert {n["tenant_id"] for n in admins.notifications} == {OTHER}

        r = action(client, "unmuteAlert", {"alertname": "ComponentDown"})
        assert r.status_code == 200 and r.json()["mutes"] == []
        again = copy.deepcopy(BODY)
        again["alerts"][0]["startsAt"] = "2026-10-28T10:00:00Z"
        assert post(client, again).status_code == 204
    assert {n["tenant_id"] for n in admins.notifications} == {OTHER, TENANT}
    muted, unmuted = audit_rows(admins)
    assert muted == {"actor_id": "u-admin", "actor_kind": "user", "request_id": muted["request_id"],
                     "action": "alert.muted", "entity": "core.alert_mutes", "entity_id": "ComponentDown",
                     "diff": {"alertname": "ComponentDown", "hours": 4, "ends_at": row["ends_at"],
                              "reason": "Nâng cấp Hasura tối nay"}}
    assert muted["request_id"]                      # mã yêu cầu để nối sổ với nhật ký
    assert (unmuted["action"], unmuted["entity_id"], unmuted["diff"]) == (
        "alert.unmuted", "ComponentDown", {"alertname": "ComponentDown", "ends_at": row["ends_at"]})
    assert {w[2].tenant_id for w in admins.writes if w[0] in ("TatCanhBao", "BatLaiCanhBao")} == {TENANT}
    # quản trị đơn vị không bao giờ tạo, gỡ lệnh tắt của Alertmanager: chỉ đọc cảnh báo đang giữ
    assert set(am.calls) == {("GET", "/api/v2/alerts")}


def test_muting_again_replaces_the_end_and_reason(hasura, flowable, am):
    with am_client(hasura, flowable, am) as client:
        action(client, "muteAlert", QUIET)
        [row] = action(client, "muteAlert", {**QUIET, "hours": 1, "reason": "Xong sớm"}).json()["mutes"]
    assert (row["reason"], len(hasura.alert_mutes[TENANT])) == ("Xong sớm", 1)


def test_expired_mutes_neither_list_nor_hold_back_alerts(admins, flowable, am):
    admins.alert_mutes[TENANT] = {"ComponentDown": {"alertname": "ComponentDown", "ends_at": "2000-01-01T00:00:00Z",
                                                    "reason": "cũ", "created_by": "u-admin",
                                                    "created_at": "1999-12-31T23:00:00Z"}}
    with am_client(admins, flowable, am) as client:
        assert action(client, "alertMutes").json()["mutes"] == []
        assert action(client, "unmuteAlert", {"alertname": "ComponentDown"}).status_code == 404
        assert post(client).status_code == 204
    assert {n["tenant_id"] for n in admins.notifications} == {OTHER, TENANT} and audit_rows(admins) == []


def test_board_lists_the_alerts_alertmanager_holds_except_the_delivery_alerts(hasura, flowable, am):
    am.alerts = [{"labels": {"alertname": "ComponentDown"}, "annotations": {"summary": "Thành phần csdl gián đoạn"}},
                 {"labels": {"alertname": "ComponentDown"}, "annotations": {"summary": "Thành phần tim-kiem…"}},
                 {"labels": {"alertname": "DemoCanhBao"}}, {"labels": {"alertname": "sai tên"}}, "rác",
                 {"labels": {"alertname": "AlertDeliveryFailing"}}, {"labels": {"alertname": "AlertmanagerDown"}}]
    with am_client(hasura, flowable, am) as client:
        board = action(client, "alertMutes").json()
    assert board == {"mutes": [], "alerts": [{"alertname": "ComponentDown", "summary": "Thành phần csdl gián đoạn"},
                                             {"alertname": "DemoCanhBao", "summary": "DemoCanhBao"}]}


@pytest.mark.parametrize(("payload", "code"), [
    ({**QUIET, "alertname": "Slow Route"}, "bad_request"), ({**QUIET, "alertname": ""}, "bad_request"),
    ({**QUIET, "alertname": 5}, "bad_request"), ({**QUIET, "alertname": "x" * 101}, "bad_request"),
    ({**QUIET, "hours": 0}, "bad_request"), ({**QUIET, "hours": 169}, "bad_request"),
    ({**QUIET, "hours": "4"}, "bad_request"), ({**QUIET, "hours": 4.5}, "bad_request"),
    ({**QUIET, "hours": True}, "bad_request"), ({**QUIET, "reason": ""}, "bad_request"),
    ({**QUIET, "reason": " \x00 "}, "bad_request"), ({**QUIET, "reason": "x" * 301}, "bad_request"),
    ({**QUIET, "reason": None}, "bad_request"), ({"alertname": "SlowRoute", "hours": 4}, "bad_request"),
    ({**QUIET, "alertname": "AlertDeliveryFailing"}, "not_mutable"),
    ({**QUIET, "alertname": "AlertmanagerDown"}, "not_mutable"),
])
def test_mute_input_is_checked_before_anything_is_written(hasura, flowable, am, payload, code):
    with am_client(hasura, flowable, am) as client:
        r = action(client, "muteAlert", payload)
    assert r.status_code == 400 and r.json()["extensions"]["code"] == code
    assert hasura.alert_mutes == {} and audit_rows(hasura) == []


def test_only_hasura_and_tenant_admins_may_call(hasura, flowable, am):
    with am_client(hasura, flowable, am) as client:
        assert action(client, "alertMutes", secret="sai").status_code == 401
        for role in ("director", "clerk", "service", "tu_dong"):
            r = action(client, "muteAlert", QUIET, role=role)
            assert r.status_code == 403 and r.json()["extensions"]["code"] == "forbidden"
        for gone in ("silenceAlert", "unsilenceAlert", "alertSilences", "muteEverything"):
            assert action(client, gone, QUIET).status_code == 400, gone
        r = client.post("/actions/alerts/alertMutes", content=b"{khong-phai-json",
                        headers={"X-Moc-Action-Secret": "bi-mat-action"})
        assert r.status_code == 400
    assert hasura.alert_mutes == {} and am.calls == []


def test_unmute_refuses_bad_names_and_mutes_of_other_units(hasura, flowable, am):
    with am_client(hasura, flowable, am) as client:
        action(client, "muteAlert", QUIET)
        assert action(client, "unmuteAlert", {"alertname": "../../-/reload"}).status_code == 400
        assert action(client, "unmuteAlert", {"alertname": "SlowRoute"}).status_code == 404
        r = action(client, "unmuteAlert", {"alertname": "ComponentDown"}, user="u-admin-kt", tenant=OTHER)
        assert r.status_code == 404 and r.json()["extensions"]["code"] == "not_found"
    assert list(hasura.alert_mutes[TENANT]) == ["ComponentDown"] and len(audit_rows(hasura)) == 1


def test_mute_and_audit_row_fail_together(hasura, flowable, am):
    hasura.fail_writes = "Không gọi được Hasura"
    with am_client(hasura, flowable, am) as client:
        r = action(client, "muteAlert", QUIET)
    assert r.status_code == 503 and r.json()["extensions"]["code"] == "unavailable"
    assert hasura.alert_mutes == {} and audit_rows(hasura) == []


def test_units_can_mute_while_alertmanager_is_unreachable(hasura, flowable, am):
    am.down = True
    with am_client(hasura, flowable, am) as client:
        r = action(client, "muteAlert", QUIET)
    assert r.status_code == 200 and r.json()["alerts"] == [] and len(r.json()["mutes"]) == 1


def test_hasura_metadata_routes_the_actions_here_for_tenant_admins_only():
    root = Path(__file__).resolve().parents[3]
    sdl = (root / "db" / "metadata" / "actions.graphql").read_text(encoding="utf-8")
    for line in ("alertMutes: AlertMutes!",
                 "muteAlert(alertname: String!, hours: Int!, reason: String!): AlertMutes!",
                 "unmuteAlert(alertname: String!): AlertMutes!"):
        assert line in sdl
    meta = (root / "db" / "metadata" / "actions.yaml").read_text(encoding="utf-8")
    for name in ("alertMutes", "muteAlert", "unmuteAlert"):
        block = re.search(rf"^  - name: {name}\n(.*?)(?=^  - name: |^custom_types:)", meta, re.S | re.M)
        assert block and f"/actions/alerts/{name}'" in block.group(1), name
        assert re.findall(r"- role: (\w+)", block.group(1)) in (["tenant_admin"], []), name   # [] = *alert_admin
    assert "permissions: &alert_admin\n      - role: tenant_admin\n" in meta
    for name in ("AlertMutes", "AlertMute", "HeldAlert"):
        assert f"    - name: {name}\n" in meta, name
    # bản trước tạo lệnh tắt của Alertmanager cho cả bản cài: không còn đường nào tới đó
    for gone in ("alertSilences", "silenceAlert", "unsilenceAlert", "AlertSilence"):
        assert gone not in sdl and gone not in meta, gone
    code = (root / "services" / "svc-workflow" / "src" / "svc_workflow" / "alerts.py").read_text(encoding="utf-8")
    assert "/api/v2/silence" not in code
