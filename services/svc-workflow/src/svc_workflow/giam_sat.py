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

"""Giám sát quy trình (#603): mọi phiên Flowable của một đơn vị, văn bản lẫn đơn của ứng dụng cắm thêm.

Mỗi phiên kèm bản deploy, người gửi, bước đang chờ; một phiên thêm sơ đồ vẽ từ BPMN của đúng bản đã deploy (ứng dụng
vừa cài vẽ được ngay) và dòng thời gian từng bước. Chỉ đọc. Không trả biến thô, dữ liệu form hay trích yếu văn bản:
chỉ khung quy trình và tên người, lấy theo danh bạ ``core.users``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from pathlib import Path
from typing import Any

from .flowable import FLOWABLE_ID, FlowableClient, FlowableError, Task
from .hasura import Actor, HasuraClient, HasuraError
from .notify import load_people
from .app_access import rights
from .sinh_bpmn import process_key
from .so_do import deployed_layout, layout, with_states

log = logging.getLogger("svc_workflow.giam_sat")

STATES: dict[str, dict[str, Any]] = {"running": {"finished": False}, "finished": {"finished": True}, "all": {}}
MAX_LIMIT = 100
# không phải "bước" với người xem: đường đi đã có trên sơ đồ, gateway chỉ rẽ nhánh
HIDDEN = frozenset({"sequenceFlow", "exclusiveGateway", "parallelGateway", "inclusiveGateway", "eventBasedGateway"})
SAFE_KEY = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*")
CACHE_LIMIT = 256


class MonitorError(Exception):
    """Lỗi trả cho Hasura: mã máy đọc + câu tiếng Việt, cùng dạng WorkflowError."""

    def __init__(self, code: str, message: str, status: int) -> None:
        super().__init__(message)
        self.code, self.message, self.status, self.fields = code, message, status, None


def _variables(row: dict[str, Any]) -> dict[str, Any]:
    return {v["name"]: v.get("value") for v in row.get("variables") or []}


def _definition(row: dict[str, Any]) -> tuple[str, int]:
    """Khóa và bản deploy từ ``processDefinitionId`` dạng ``<khóa>:<bản>:<id>``."""
    # shortcut: Flowable bỏ khóa khỏi id khi id dài quá 64 ký tự; apps/bpmn.MAX_KEY giữ khóa ngắn nên không gặp
    key, _, rest = str(row.get("processDefinitionId") or "").partition(":")
    version = rest.partition(":")[0]
    return (key, int(version)) if version.isdigit() else ("", 0)


class Monitor:
    def __init__(self, flowable: FlowableClient, hasura: HasuraClient, processes_dir: str = "") -> None:
        self.flowable = flowable
        self.hasura = hasura
        self.processes_dir = processes_dir
        self._layouts: dict[str, dict[str, Any] | None] = {}  # id định nghĩa → bố cục; định nghĩa không đổi

    async def instances(self, actor: Actor, state: Any = "running", offset: Any = 0, limit: Any = 20,
                        key: Any = None) -> dict:
        if state not in STATES or not _int(offset, 0, 10**6) or not _int(limit, 1, MAX_LIMIT) \
                or (key is not None and not (isinstance(key, str) and SAFE_KEY.fullmatch(key))):
            raise MonitorError("bad_request", f"state là running, finished hay all; limit từ 1 tới {MAX_LIMIT}", 400)
        query = {**STATES[state], "variables": [_tenant(actor)], "sort": "startTime", "order": "desc",
                 "start": offset, "size": limit, **({"processDefinitionKey": key} if key else {})}
        try:
            rows, total = await self.flowable.historic_process_page(query)
            access = await rights(self.hasura,actor)
            if any(not r['read'] for r in access.values()):
                all_rows = []
                cursor = 0
                while cursor < total:
                    page, total = await self.flowable.historic_process_page({**query,'start':cursor,'size':500})
                    if not page:
                        break
                    all_rows.extend(r for r in page if access.get(_variables(r).get('bang'),{}).get('read',True))
                    cursor += len(page)
                total = len(all_rows)
                rows = all_rows[offset:offset+limit]
            tasks = await asyncio.gather(*(self._open_tasks(r) for r in rows))
        except FlowableError as exc:
            raise MonitorError("workflow_unavailable", "Chưa lấy được quy trình, thử lại sau", 503) from exc
        names = await self._names(actor, {_starter(r) for r in rows} | {t.assignee for ts in tasks for t in ts})
        return {"total": total, "items": [_row(r, ts, names) for r, ts in zip(rows, tasks, strict=True)]}

    async def instance(self, actor: Actor, process_id: Any) -> dict:
        if not isinstance(process_id, str) or not FLOWABLE_ID.fullmatch(process_id):
            raise MonitorError("process_not_found", "Không tìm thấy phiên quy trình", 404)
        try:
            rows = await self.flowable.historic_processes({"processInstanceId": process_id,
                                                           "variables": [_tenant(actor)]})
            row = next((r for r in rows if r.get("id") == process_id
                        and _variables(r).get("tenantId") == str(actor.tenant_id)), None)
            if row is None:  # đơn vị khác hay không có: như nhau, không lộ là có
                raise MonitorError("process_not_found", "Không tìm thấy phiên quy trình", 404)
            access = await rights(self.hasura,actor)
            if not access.get(_variables(row).get('bang'),{}).get('read',True):
                raise MonitorError('process_not_found','Không tìm thấy phiên quy trình',404)
            tasks, activities = await asyncio.gather(self._open_tasks(row), self.flowable.activities(process_id))
            found = await self._layout(str(row.get("processDefinitionId") or ""), _definition(row)[0])
        except FlowableError as exc:
            raise MonitorError("workflow_unavailable", "Chưa lấy được quy trình, thử lại sau", 503) from exc
        names = await self._names(actor, {_starter(row)} | {t.assignee for t in tasks}
                                  | {a.get("assignee") for a in activities})
        return {"instance": _row(row, tasks, names),
                "diagram": with_states(found, activities) if found else None,
                "steps": _steps(activities, found, names)}

    async def maps(self, actor: Actor) -> list[dict[str, Any]]:
        """Mỗi quy trình (bản deploy mới nhất của từng khóa) kèm số phiên đang chạy của đơn vị và sơ đồ chưa tô."""
        try:
            defs = await self.flowable.definitions(latest="true")
            access = await rights(self.hasura,actor)
            hidden = {process_key(b) for b,r in access.items() if not r['read']}
            defs = [d for d in defs if d.get('key') not in hidden]

            async def one(d: dict[str, Any]) -> dict[str, Any]:
                _, running = await self.flowable.historic_process_page(
                    {"processDefinitionKey": d["key"], "finished": False, "variables": [_tenant(actor)],
                     "start": 0, "size": 1})
                return {"key": d["key"], "name": d.get("name"), "version": d.get("version") or 0,
                        "running": running, "diagram": await self._layout(str(d["id"]), d["key"])}

            found = await asyncio.gather(*(one(d) for d in defs if d.get("key") and d.get("id")))
        except FlowableError as exc:
            raise MonitorError("workflow_unavailable", "Chưa lấy được quy trình, thử lại sau", 503) from exc
        return sorted(found, key=lambda m: (-m["running"], str(m["name"] or m["key"]).casefold()))

    async def _open_tasks(self, row: dict[str, Any]) -> list[Task]:
        return [] if row.get("endTime") else await self.flowable.process_tasks(row["id"])

    async def _layout(self, definition_id: str, key: str) -> dict[str, Any] | None:
        if definition_id not in self._layouts:
            if len(self._layouts) >= CACHE_LIMIT:
                self._layouts.clear()
            self._layouts[definition_id] = await self._read_layout(definition_id, key)
        return self._layouts[definition_id]

    async def _read_layout(self, definition_id: str, key: str) -> dict[str, Any] | None:
        found = await deployed_layout(self.flowable, definition_id)
        # phiên Văn phòng chạy trên bản deploy trước khi có DI: vẽ theo tệp cùng khóa trong image, như documentProcess
        path = Path(self.processes_dir) / f"{key}.bpmn20.xml"
        if found is None and self.processes_dir and SAFE_KEY.fullmatch(key) and path.is_file():
            found = layout(path)
        return found

    async def _names(self, actor: Actor, ids: set[str | None]) -> dict[str, str]:
        """id → tên theo danh bạ của đơn vị; danh bạ lỗi thì thiếu tên chứ không hỏng trang."""
        wanted = {i for i in ids if i}
        if not wanted:
            return {}
        try:
            people = await load_people(self.hasura, Actor(actor.user_id, actor.tenant_id, "service", None))
        except HasuraError as exc:
            log.warning(json.dumps({"event": "monitor.directory_failed", "error": str(exc)[:300]}, ensure_ascii=False))
            return {}
        return {uid: people[uid].full_name for uid in wanted if uid in people}


def _int(value: Any, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _tenant(actor: Actor) -> dict[str, str]:
    return {"name": "tenantId", "value": str(actor.tenant_id), "operation": "equals", "type": "string"}


def _starter(row: dict[str, Any]) -> str | None:
    """Người gửi: ``initiator`` của đơn ứng dụng, người soạn của văn bản đi; văn bản đến không ghi."""
    variables = _variables(row)
    return variables.get("initiator") or variables.get("drafterId") or None


def _row(row: dict[str, Any], tasks: list[Task], names: dict[str, str]) -> dict[str, Any]:
    key, version = _definition(row)
    starter = _starter(row)
    return {
        "id": row["id"], "key": key, "name": row.get("processDefinitionName"), "version": version,
        "app": key.partition(".")[0] if "." in key else None,
        "startedAt": row["startTime"], "endedAt": row.get("endTime"),
        "cancelled": bool(row.get("endTime") and row.get("deleteReason")),
        "startedBy": names.get(starter) if starter else None,
        "current": [{"name": t.name, "assignee": names.get(t.assignee) if t.assignee else None, "since": t.created_at}
                    for t in sorted(tasks, key=lambda t: t.created_at)],
    }


def _steps(activities: list[dict[str, Any]], found: dict[str, Any] | None,
           names: dict[str, str]) -> list[dict[str, Any]]:
    # Flowable mở dòng của boundary cùng lúc với việc chủ dù nó chưa bắn: chỉ hiện boundary có đường ra đã đi
    taken = {a.get("activityId") for a in activities if a.get("activityType") == "sequenceFlow"}
    fired = {b for b, flows in (found or {}).get("exits", {}).items() if taken.intersection(flows)}
    return [{"id": a["activityId"], "kind": a.get("activityType") or "", "name": a.get("activityName"),
             "startedAt": a["startTime"], "endedAt": a.get("endTime"),
             "assignee": names.get(a["assignee"]) if a.get("assignee") else None}
            for a in activities
            if a.get("activityType") not in HIDDEN
            and (a.get("activityType") != "boundaryEvent" or a["activityId"] in fired)]
