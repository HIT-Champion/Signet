# Copyright 2026 Signet Team
# SPDX-License-Identifier: Apache-2.0
"""Quyền ứng dụng sinh: luôn đọc hiện hành từ DB, không cache quyền bị thu hồi."""
import json

from .hasura import Actor, HasuraClient


def literal(value: object) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def group(tenant: object, table: str, step: int) -> str:
    return f"a:{tenant}:{table}:{step}"


async def rights(hasura: HasuraClient, actor: Actor) -> dict:
    rows = await hasura.read_sql(
        "select coalesce(jsonb_object_agg(a.bang,sinh_khung.app_right(a.tenant_id,a.bang,"
        f"{literal(actor.user_id)},{literal(actor.role)})), '{{}}'::jsonb) "
        f"from sinh_khung.app_access a where a.tenant_id={literal(actor.tenant_id)}::uuid")
    return json.loads(rows[0][0]) if rows else {}


async def approvers(hasura: HasuraClient, tenant: object, table: str, step: int) -> set[str] | None:
    rows = await hasura.read_sql(
        "select case when exists(select 1 from sinh_khung.app_access a "
        f"where a.tenant_id={literal(tenant)}::uuid and a.bang={literal(table)}) "
        "then coalesce((select jsonb_agg(m.user_id) from sinh_khung.app_member m "
        "join core.users u on u.id=m.user_id and u.tenant_id=m.tenant_id and u.enabled "
        f"where m.tenant_id={literal(tenant)}::uuid and m.bang={literal(table)} "
        f"and {int(step)}=any(m.buoc)),'[]'::jsonb) else null end")
    value = json.loads(rows[0][0]) if rows and rows[0][0] not in ('NULL', '') else None
    return set(value) if value is not None else None
