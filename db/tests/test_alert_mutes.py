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

"""Tắt tạm cảnh báo theo đơn vị (core.alert_mutes, migration 1792281605500, F3.13, #660): chỉ svc-workflow (service)
đọc, ghi, mỗi đơn vị chỉ thấy dòng của mình; quản trị đơn vị và vai trò khác không thấy bảng (đi qua Action); tắt lại
thì ghi đè; hai cảnh báo về đường gửi và lệnh quá 168 giờ bị CHECK chặn; dòng sổ alert.muted, alert.unmuted hiện
tên cảnh báo, số giờ, giờ hết, không hiện lý do. Phần kiểm của svc-workflow có test riêng (services/svc-workflow/tests)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from conftest import GraphQLError, World, sql

# như alerts.py: dòng tắt và dòng sổ trong một mutation
MUTE = """mutation ($m: core_alert_mutes_insert_input!, $e: core_audit_log_insert_input!) {
  insert_core_alert_mutes_one(object: $m, on_conflict: {constraint: alert_mutes_pkey,
                                                        update_columns: [ends_at, reason, created_by, created_at]}) {
    alertname }
  insert_core_audit_log(objects: [$e]) { affected_rows } }"""
UNMUTE = """mutation ($a: String!, $e: core_audit_log_insert_input!) {
  delete_core_alert_mutes(where: {alertname: {_eq: $a}}) { affected_rows }
  insert_core_audit_log(objects: [$e]) { affected_rows } }"""
MUTES = "{ core_alert_mutes(order_by: {alertname: asc}) { alertname ends_at reason created_by } }"


def row(world: World, alertname: str, hours: int = 4, reason: str = "Nâng cấp Hasura") -> dict:
    now = datetime.now(UTC)
    return {"alertname": alertname, "ends_at": (now + timedelta(hours=hours)).isoformat(), "reason": reason,
            "created_by": world.admin_a.sub, "created_at": now.isoformat()}


def audit(world: World, action: str, alertname: str, diff: dict) -> dict:
    return {"actor_id": world.admin_a.sub, "actor_kind": "user", "action": action, "entity": "core.alert_mutes",
            "entity_id": alertname, "diff": diff}


def test_service_mutes_for_its_own_unit_and_muting_again_replaces(world: World) -> None:
    name = f"Mute{world.tag}"
    world.service_a.gql(MUTE, {"m": row(world, name), "e": audit(world, "alert.muted", name, {"alertname": name})})
    world.service_a.gql(MUTE, {"m": row(world, name, 1, "Xong sớm"),
                               "e": audit(world, "alert.muted", name, {"alertname": name})})
    mine = [m for m in world.service_a.gql(MUTES)["core_alert_mutes"] if m["alertname"] == name]
    assert [m["reason"] for m in mine] == ["Xong sớm"]
    assert sql(f"select tenant_id from core.alert_mutes where alertname = '{name}'") == [[world.tenant_a]]
    assert world.service_b.gql(MUTES)["core_alert_mutes"] == []
    # đơn vị B không gỡ được dòng của A
    gone = world.service_b.gql(UNMUTE, {"a": name, "e": audit(world, "alert.unmuted", name, {})})
    assert gone["delete_core_alert_mutes"]["affected_rows"] == 0
    gone = world.service_a.gql(UNMUTE, {"a": name, "e": audit(world, "alert.unmuted", name, {})})
    assert gone["delete_core_alert_mutes"]["affected_rows"] == 1


def test_unit_admins_and_other_roles_do_not_see_the_table(world: World) -> None:
    for user in (world.admin_a, world.director_a, world.clerk_a, world.staff_a1):
        for query, variables in ((MUTES, None), (MUTE, {"m": row(world, "SlowRoute"),
                                                        "e": audit(world, "alert.muted", "SlowRoute", {})})):
            with pytest.raises(GraphQLError):
                user.gql(query, variables)


@pytest.mark.parametrize(("alertname", "hours", "reason"), [
    ("AlertDeliveryFailing", 4, "x"), ("AlertmanagerDown", 4, "x"), ("Sai tên", 4, "x"), ("SlowRoute", 169, "x"),
    ("SlowRoute", 4, ""), ("SlowRoute", 4, "x" * 301),
])
def test_checks_refuse_delivery_alerts_long_mutes_and_bad_reasons(world: World, alertname: str, hours: int,
                                                                  reason: str) -> None:
    with pytest.raises(GraphQLError):
        world.service_a.gql(MUTE, {"m": row(world, alertname, hours, reason),
                                   "e": audit(world, "alert.muted", alertname, {"alertname": alertname})})
    # cùng giao dịch: không có dòng tắt thì cũng không có dòng sổ
    assert sql(f"select count(*) from core.audit_log where action = 'alert.muted' and entity_id = '{alertname}' "
               f"and tenant_id = '{world.tenant_a}'") == [["0"]]


def test_mute_rows_show_alert_hours_and_end_but_not_the_reason(world: World) -> None:
    name = f"Xem{world.tag}"
    ends = "2026-12-08T05:00:00Z"
    world.service_a.gql(MUTE, {"m": row(world, name), "e": audit(world, "alert.muted", name, {
        "alertname": name, "hours": 4, "ends_at": ends, "reason": "Nâng cấp Hasura"})})
    world.service_a.gql(UNMUTE, {"a": name, "e": audit(world, "alert.unmuted", name,
                                                       {"alertname": name, "ends_at": ends})})
    rows = world.admin_a.gql("""query ($e: String!) {
      core_audit_log(where: {entity: {_eq: "core.alert_mutes"}, entity_id: {_eq: $e}}, order_by: {id: asc}) {
        action actor_id overview } }""", {"e": name})["core_audit_log"]
    assert [(r["action"], r["actor_id"]) for r in rows] == [("alert.muted", world.admin_a.sub),
                                                            ("alert.unmuted", world.admin_a.sub)]
    assert rows[0]["overview"] == {"alertname": name, "hours": 4, "ends_at": ends, "reason": None}
    assert rows[1]["overview"] == {"alertname": name, "ends_at": ends}
