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

"""Người nhận cảnh báo vận hành (core.alert_recipients, migration 1792281605000, F3.13, #660): quản trị đơn vị chọn
người trong danh bạ của đơn vị mình, không chọn được người đơn vị khác, không thấy lựa chọn của đơn vị khác;
svc-workflow đọc khi gửi; vai trò khác không thấy bảng; mỗi lần thêm, bỏ một dòng sổ. Dòng sổ tắt tạm cảnh báo
(alert.silenced, alert.unsilenced) hiện tên cảnh báo, số giờ, giờ hết, không hiện lý do."""

from __future__ import annotations

import pytest
from conftest import GraphQLError, User, World, sql

PICK = """mutation ($u: String!) { insert_core_alert_recipients_one(object: {user_id: $u}) { user_id } }"""
DROP = """mutation ($u: String!) {
  delete_core_alert_recipients(where: {user_id: {_eq: $u}}) { affected_rows } }"""
CHOSEN = "{ core_alert_recipients { user_id } }"
AUDIT_VIEW = """query ($e: String!) {
  core_audit_log(where: {entity: {_eq: "core.alert_recipients"}, entity_id: {_eq: $e}}, order_by: {id: asc}) {
    action actor_id overview } }"""
DIRECTORY = """mutation ($o: [core_users_insert_input!]!) {
  insert_core_users(objects: $o, on_conflict: {constraint: users_pkey, update_columns: [role]}) { affected_rows } }"""


@pytest.fixture(scope="module")
def admin_b(world: World) -> User:
    """Quản trị đơn vị B; người được chọn phải có trong danh bạ core.users (khóa ngoại kèm tenant_id)."""
    admin = User(f"quan-tri-b-{world.tag}", "tenant_admin", world.tenant_b)
    world.service_a.gql(DIRECTORY, {"o": [{"id": u.sub, "username": u.sub, "full_name": u.sub, "role": u.role}
                                          for u in (world.admin_a, world.staff_a2)]})
    world.service_b.gql(DIRECTORY, {"o": [{"id": u.sub, "username": u.sub, "full_name": u.sub, "role": u.role}
                                          for u in (admin, world.clerk_b)]})
    return admin


def chosen(user: User) -> set[str]:
    return {r["user_id"] for r in user.gql(CHOSEN)["core_alert_recipients"]}


def test_admin_picks_and_drops_people_of_their_own_unit(world: World, admin_b: User) -> None:
    admin = world.admin_a
    assert admin.gql(PICK, {"u": world.staff_a2.sub})["insert_core_alert_recipients_one"] == {
        "user_id": world.staff_a2.sub}
    admin_b.gql(PICK, {"u": world.clerk_b.sub})
    # thuê ước do Hasura đặt từ token; mỗi đơn vị chỉ thấy lựa chọn của mình, svc-workflow cũng vậy theo phiên
    assert sql(f"select tenant_id from core.alert_recipients where user_id = '{world.staff_a2.sub}'") == [
        [world.tenant_a]]
    assert chosen(admin) == {world.staff_a2.sub} == chosen(world.service_a)
    assert chosen(admin_b) == {world.clerk_b.sub} == chosen(world.service_b)
    # quản trị A không bỏ được lựa chọn của B
    assert admin.gql(DROP, {"u": world.clerk_b.sub})["delete_core_alert_recipients"]["affected_rows"] == 0
    assert admin.gql(DROP, {"u": world.staff_a2.sub})["delete_core_alert_recipients"]["affected_rows"] == 1
    assert chosen(admin) == set() and chosen(admin_b) == {world.clerk_b.sub}
    admin_b.gql(DROP, {"u": world.clerk_b.sub})


def test_people_of_another_unit_or_outside_the_directory_cannot_be_picked(world: World, admin_b: User) -> None:
    for outsider in (world.clerk_b.sub, admin_b.sub, f"khong-co-{world.tag}"):
        with pytest.raises(GraphQLError):
            world.admin_a.gql(PICK, {"u": outsider})
    assert sql(f"select count(*) from core.alert_recipients where tenant_id = '{world.tenant_a}'") == [["0"]]


def test_other_roles_do_not_see_or_pick(world: World, admin_b: User) -> None:
    for user in (world.director_a, world.clerk_a, world.manager_a1, world.staff_a1):
        for query, variables in ((CHOSEN, None), (PICK, {"u": world.staff_a2.sub})):
            with pytest.raises(GraphQLError):
                user.gql(query, variables)


def test_each_pick_and_drop_is_in_the_unit_audit_log(world: World, admin_b: User) -> None:
    admin = world.admin_a
    admin.gql(PICK, {"u": world.admin_a.sub})
    admin.gql(DROP, {"u": world.admin_a.sub})
    rows = admin.gql(AUDIT_VIEW, {"e": f"{world.tenant_a}/{world.admin_a.sub}"})["core_audit_log"]
    assert [(r["action"], r["actor_id"]) for r in rows] == [("insert", admin.sub), ("delete", admin.sub)]
    assert rows[0]["overview"]["user_id"] == [None, world.admin_a.sub]
    assert admin_b.gql(AUDIT_VIEW, {"e": f"{world.tenant_a}/{world.admin_a.sub}"})["core_audit_log"] == []


def test_silence_rows_show_alert_hours_and_end_but_not_the_reason(world: World) -> None:
    # svc-workflow (alerts.py) ghi thay quản trị đơn vị mỗi lần tắt tạm, gỡ một cảnh báo; entity_id: id của Alertmanager
    silence = f"00000000-0000-4000-8000-{world.tag.lower():0>12}"
    for action, diff in (("alert.silenced", {"alertname": "SlowRoute", "hours": 4, "ends_at": "2026-12-08T05:00:00Z",
                                             "comment": "Nâng cấp Hasura"}),
                         ("alert.unsilenced", {"alertname": "SlowRoute", "ends_at": "2026-12-08T05:00:00Z"})):
        world.service_a.gql(
            """mutation ($o: core_audit_log_insert_input!) { insert_core_audit_log_one(object: $o) { id } }""",
            {"o": {"actor_id": world.admin_a.sub, "actor_kind": "user", "action": action, "entity": "ops.silence",
                   "entity_id": silence, "diff": diff}})
    rows = world.admin_a.gql("""query ($e: String!) {
      core_audit_log(where: {entity: {_eq: "ops.silence"}, entity_id: {_eq: $e}}, order_by: {id: asc}) {
        action actor_id overview } }""", {"e": silence})["core_audit_log"]
    assert [r["action"] for r in rows] == ["alert.silenced", "alert.unsilenced"]
    assert rows[0]["overview"] == {"alertname": "SlowRoute", "hours": 4, "ends_at": "2026-12-08T05:00:00Z",
                                   "comment": None}
    assert rows[1]["overview"] == {"alertname": "SlowRoute", "ends_at": "2026-12-08T05:00:00Z"}
