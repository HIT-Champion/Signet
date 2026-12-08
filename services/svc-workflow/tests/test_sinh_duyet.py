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

"""Duyệt dòng sinh trên Flowable (#664): hàng core.sinh_duyet_viec → quy trình sinh-duyet, duyệt qua PostgREST bằng
token người duyệt (trigger là nơi kiểm), báo người có vai của bước, lịch sử từ Flowable. Flowable, Hasura, PostgREST
đều giả: PostgREST giả chép luật của trigger moc_duyet và ghi hàng như trigger thật."""

from __future__ import annotations

import asyncio
import json
import pathlib
import uuid
from typing import Any

import httpx2
import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from conftest import OTHER, TENANT, actor
from svc_workflow.apps.auth import HASURA_CLAIMS, TokenVerifier
from svc_workflow.flowable import FlowableError, Task
from svc_workflow.giam_sat import Monitor, MonitorError
from svc_workflow.hasura import HasuraError
from svc_workflow.notify import Notifier
from svc_workflow.sinh_duyet import CHO, DA_DUYET, KEY, TU_CHOI, SinhDuyet, SinhDuyetError, inbox_entry
from test_app_api import ISSUER, KEY as JWT_KEY, StaticKeys, token

T = str(TENANT)
PROCESSES = pathlib.Path(__file__).resolve().parents[1] / "processes" / "sinh"
BANG = "dat_phong"
PEOPLE = {"u-staff": "staff", "u-m1": "manager", "u-m2": "manager", "u-dir": "director", "u-admin": "tenant_admin"}
NAMES = {"u-m2": "Trần Trưởng Phòng", "u-dir": "Lê Giám Đốc"}


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def tok(sub: str, *, azp: str = "app-sinh", tenant: uuid.UUID = TENANT) -> str:
    return token(sub, PEOPLE.get(sub, "staff"), tenant=tenant, dept=None, azp=azp)


class Flow:
    """Flowable giả của đúng quy trình sinh-duyet: buoc1 → (duyet và soBuoc 2) buoc2 → xong."""

    def __init__(self) -> None:
        self.procs: dict[str, dict[str, Any]] = {}
        self.down = False
        self.n = 0

    def _check(self) -> None:
        if self.down:
            raise FlowableError("flowable down", 503)

    def _open(self, pid: str, step: int) -> None:
        self.n += 1
        p = self.procs[pid]
        p["open"] = Task(f"t{self.n}", f"Duyệt bước {step}", f"sinh.buoc{step}", None, pid, f"2026-12-08T0{self.n}:00",
                         p["vars"], process_definition_id=f"{KEY}:1:d1")
        p["groups"] = [f"t:{p['vars']['tenantId']}:{p['vars'][f'vai{step}']}"]
        p["acts"].append({"activityId": f"buoc{step}", "activityType": "userTask", "activityName": f"Duyệt bước {step}",
                          "startTime": p["open"].created_at, "endTime": None, "assignee": None})

    def _passed(self, p: dict[str, Any], *ids: str) -> None:
        kinds = {"conBuoc2": "exclusiveGateway", "xong": "endEvent", "batDau": "startEvent"}
        p["acts"] += [{"activityId": i, "activityType": kinds.get(i, "sequenceFlow"), "startTime": "2026-12-08T09:00",
                       "endTime": "2026-12-08T09:00"} for i in ids]
        if "xong" in ids:
            p["end"] = "2026-12-08T09:00"

    async def find_process(self, key: str, business_key: str) -> str | None:
        self._check()
        return next((pid for pid, p in self.procs.items() if p["bk"] == business_key), None)

    async def start_process(self, key: str, business_key: str, variables: dict[str, Any]) -> str:
        self._check()
        pid = f"p{len(self.procs) + 1}"
        self.procs[pid] = {"bk": business_key, "vars": dict(variables), "hist": [], "open": None, "deleted": None,
                           "acts": [], "end": None}
        self._passed(self.procs[pid], "batDau", "vaoBuoc1")
        self._open(pid, 1)
        return pid

    async def process_tasks(self, pid: str) -> list[Task]:
        self._check()
        task = self.procs[pid]["open"]
        return [task] if task else []

    async def task(self, task_id: str) -> Task | None:
        self._check()
        return next((p["open"] for p in self.procs.values() if p["open"] and p["open"].id == task_id), None)

    async def claim(self, task_id: str, user_id: str | None) -> None:
        for p in self.procs.values():
            if p["open"] and p["open"].id == task_id:
                t = p["open"]
                p["open"] = Task(t.id, t.name, t.form_key, user_id, t.process_instance_id, t.created_at, t.variables,
                                 t.process_definition_id)

    async def complete(self, task_id: str, variables: dict[str, Any]) -> None:
        self._check()
        pid, p = next((pid, p) for pid, p in self.procs.items() if p["open"] and p["open"].id == task_id)
        t = p["open"]
        p["vars"].update({k: "" if v is None else v for k, v in variables.items()})
        p["hist"].append({"formKey": t.form_key, "assignee": t.assignee, "startTime": t.created_at,
                          "endTime": "2026-12-08T09:00", "deleteReason": None})
        p["open"] = None
        p["acts"][-1].update(endTime="2026-12-08T09:00", assignee=t.assignee)
        if t.form_key == "sinh.buoc1" and p["vars"]["ketQua1"] == "duyet" and p["vars"]["soBuoc"] == 2:
            self._passed(p, "sauBuoc1", "conBuoc2", "vaoBuoc2")
            self._open(pid, 2)
        else:
            self._passed(p, *(("sauBuoc1", "conBuoc2", "ketThuc1") if t.form_key == "sinh.buoc1" else ("ketThuc2",)),
                         "xong")

    async def delete_process(self, pid: str, reason: str) -> None:
        self.procs[pid].update(open=None, deleted=reason, end="2026-12-08T09:30")

    # --- phần Giám sát quy trình (giam_sat.Monitor) đọc ---
    def _row(self, pid: str) -> dict[str, Any]:
        p = self.procs[pid]
        return {"id": pid, "processDefinitionId": f"{KEY}:1:d1", "processDefinitionName": "Duyệt dòng",
                "startTime": "2026-12-08T00:00", "endTime": p["end"], "deleteReason": p["deleted"],
                "variables": [{"name": k, "value": v} for k, v in p["vars"].items()]}

    async def historic_process_page(self, query: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
        tenant = query["variables"][0]["value"]
        rows = [self._row(pid) for pid, p in self.procs.items() if p["vars"]["tenantId"] == tenant]
        return rows, len(rows)

    async def historic_processes(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        return [self._row(pid) for pid in self.procs if pid == query.get("processInstanceId")]

    async def activities(self, pid: str) -> list[dict[str, Any]]:
        return self.procs[pid]["acts"]

    async def definition(self, definition_id: str) -> dict[str, Any]:
        return {"deploymentId": "dep1", "resource": "http://flowable/deployments/dep1/resources/sinh-duyet.bpmn20.xml"}

    async def resource(self, deployment_id: str, name: str) -> bytes:
        return (PROCESSES / name).read_bytes()

    async def historic_tasks(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        p = self.procs[query["processInstanceId"]]
        rows = list(p["hist"])
        if p["open"]:
            rows.append({"formKey": p["open"].form_key, "assignee": None, "startTime": p["open"].created_at,
                         "endTime": None})
        variables = [{"name": k, "value": v} for k, v in p["vars"].items()]
        return [{**r, "variables": variables} for r in rows]


class Db:
    """Hasura giả (hàng core.sinh_duyet_viec, danh bạ, thông báo) và PostgREST giả của một bảng hai bước."""

    def __init__(self, buoc: tuple[str, ...] = ("manager", "director")) -> None:
        self.vai = list(buoc)
        self.rows: dict[int, dict[str, Any]] = {}
        self.queue: list[dict[str, Any]] = []
        self.notified: list[tuple[str, str, str]] = []      # (người, kind, key)
        self.down = False
        self.patches = 0

    # --- trigger moc_duyet ---
    def _event(self, row: dict[str, Any], su_kien: str) -> None:
        self.queue.append({"id": len(self.queue) + 100, "tenant_id": row["tenant_id"], "bang": BANG, "dong": row["id"],
                           "su_kien": su_kien, "vai": self.vai, "created_by": row["created_by"],
                           **{k: row[k] for k in ("trang_thai", "buoc_duyet", "nguoi_duyet", "y_kien_duyet")}})

    def insert(self, dong: int, creator: str, tenant: uuid.UUID = TENANT) -> None:
        row = {"id": dong, "tenant_id": str(tenant), "created_by": creator, "trang_thai": CHO, "buoc_duyet": 1,
               "nguoi_duyet": None, "y_kien_duyet": None}
        self.rows[dong] = row
        self._event(row, "them")

    def delete(self, dong: int) -> None:
        self._event(self.rows.pop(dong), "xoa")

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        ns = jwt.decode(request.headers["authorization"][7:], options={"verify_signature": False})[HASURA_CLAIMS]
        vai, nguoi, tenant = ns["x-hasura-default-role"], ns["x-hasura-user-id"], ns["x-hasura-tenant-id"]
        assert request.url.path == f"/{BANG}"
        dong = int(request.url.params["id"].removeprefix("eq."))
        row = self.rows.get(dong)
        found = [row] if row and row["tenant_id"] == tenant else []          # RLS đơn vị
        if request.method == "GET":
            return httpx2.Response(200, json=found)
        self.patches += 1
        if not found:
            return httpx2.Response(200, json=[])
        body = json.loads(request.content)
        if row["trang_thai"] != CHO:
            return httpx2.Response(400, json={"code": "P0001", "message": "duyệt: dòng đã có kết quả"})
        if vai != self.vai[row["buoc_duyet"] - 1]:
            return httpx2.Response(403, json={"code": "42501", "message": f"duyệt: bước {row['buoc_duyet']} do vai "
                                                                         f"{self.vai[row['buoc_duyet'] - 1]} duyệt"})
        if nguoi == row["created_by"]:
            return httpx2.Response(403, json={"code": "42501", "message": "duyệt: người tạo dòng không tự duyệt"})
        row.update(trang_thai=body["trang_thai"], y_kien_duyet=body["y_kien_duyet"], nguoi_duyet=nguoi)
        if row["trang_thai"] == DA_DUYET and row["buoc_duyet"] < len(self.vai):
            row.update(buoc_duyet=row["buoc_duyet"] + 1, trang_thai=CHO)
        self._event(row, "quyet")
        return httpx2.Response(200, json=[row])

    # --- Hasura ---
    async def as_system(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.down:
            raise HasuraError("hasura down")
        if "SinhDuyetHang" in query:
            return {"core_sinh_duyet_viec": [dict(e) for e in self.queue[: variables["n"]]]}
        assert "SinhDuyetXong" in query
        self.queue = [e for e in self.queue if e["id"] != variables["id"]]
        return {"delete_core_sinh_duyet_viec_by_pk": {"id": variables["id"]}}

    async def as_service(self, actor_: Any, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        if "core_users" in query:
            return {"core_users": [{"id": u, "role": r, "department_id": None, "full_name": NAMES.get(u, u)}
                                   for u, r in PEOPLE.items()]}
        rows = variables["rows"]
        self.notified += [(r["user_id"], r["kind"], r["key"]) for r in rows]
        return {"insert_core_notifications": {"returning": [
            {**r, "id": i, "created_at": "2026-12-08T08:00"} for i, r in enumerate(rows)]}}


@pytest.fixture
def db() -> Db:
    return Db()


@pytest.fixture
def flow() -> Flow:
    return Flow()


@pytest.fixture
def sinh(db: Db, flow: Flow) -> SinhDuyet:
    verifier = TokenVerifier(ISSUER, "unused", keys=StaticKeys(JWT_KEY.public_key()))
    return SinhDuyet(db, flow, Notifier(db), "http://rest:3000", verifier,  # type: ignore[arg-type]
                     transport=httpx2.MockTransport(db.handler))


def open_task(flow: Flow) -> Task | None:
    return next(iter(flow.procs.values()))["open"]


def test_rows_drive_the_shared_process_and_notify_the_steps_role(sinh, db, flow):
    db.insert(7, "u-staff")
    assert run(sinh.run_once()) == 1 and db.queue == []
    task = open_task(flow)
    assert flow.procs["p1"]["bk"] == f"{T}:{BANG}:7" and task.form_key == "sinh.buoc1"
    assert flow.procs["p1"]["groups"] == [f"t:{T}:manager"]
    assert flow.procs["p1"]["vars"] == {"tenantId": T, "bang": BANG, "dong": "7", "initiator": "u-staff",
                                        "soBuoc": 2, "vai1": "manager", "vai2": "director"}
    assert sorted(db.notified) == [("u-m1", "sinh.duyet", f"sinh:{BANG}:7:1"), ("u-m2", "sinh.duyet", f"sinh:{BANG}:7:1")]

    run(sinh.decide(tok("u-m2"), BANG, "7", True, "  Đủ phòng  "))
    assert db.rows[7]["buoc_duyet"] == 2 and db.queue == []
    assert flow.procs["p1"]["hist"][0]["assignee"] == "u-m2"
    assert flow.procs["p1"]["vars"]["ketQua1"] == "duyet" and flow.procs["p1"]["vars"]["yKien1"] == "Đủ phòng"
    assert open_task(flow).form_key == "sinh.buoc2" and flow.procs["p1"]["groups"] == [f"t:{T}:director"]
    assert ("u-dir", "sinh.duyet", f"sinh:{BANG}:7:2") in db.notified

    run(sinh.decide(tok("u-dir"), BANG, "7", False))
    assert db.rows[7]["trang_thai"] == TU_CHOI and open_task(flow) is None
    assert flow.procs["p1"]["vars"]["ketQua2"] == "tu_choi" and flow.procs["p1"]["vars"]["yKien2"] == ""
    assert run(sinh.history(tok("u-staff"), TENANT, BANG, "7")) == [
        {"buoc": 1, "vai": "manager", "nguoi": "Trần Trưởng Phòng", "ket_qua": "duyet", "y_kien": "Đủ phòng",
         "bat_dau": "2026-12-08T01:00", "xong": "2026-12-08T09:00"},
        {"buoc": 2, "vai": "director", "nguoi": "Lê Giám Đốc", "ket_qua": "tu_choi", "y_kien": None,
         "bat_dau": "2026-12-08T02:00", "xong": "2026-12-08T09:00"}]


def test_a_refusal_of_the_trigger_never_reaches_flowable(sinh, db, flow):
    db.insert(8, "u-m1")
    run(sinh.run_once())
    assert ("u-m1", "sinh.duyet", f"sinh:{BANG}:8:1") not in db.notified        # người tạo không được báo
    for who, status, text in (("u-m1", 403, "không tự duyệt"), ("u-dir", 403, "bước 1 do vai manager")):
        with pytest.raises(SinhDuyetError) as e:
            run(sinh.decide(tok(who), BANG, "8", True))
        assert e.value.status == status and text in e.value.message
    assert open_task(flow).assignee is None and flow.procs["p1"]["hist"] == [] and db.queue == []
    with pytest.raises(SinhDuyetError) as e:                                   # khác đơn vị: RLS không cho thấy
        run(sinh.decide(token("u-m2", "manager", tenant=OTHER, dept=None, azp="app-sinh"), BANG, "8", True))
    assert e.value.status == 404
    with pytest.raises(SinhDuyetError) as e:
        run(sinh.decide(tok("u-m2"), "bang-sai", "8", True))
    assert e.value.status == 404 and db.patches == 3


def test_one_step_table_and_a_deleted_pending_row(flow):
    db = Db(("director",))
    sinh = SinhDuyet(db, flow, Notifier(db), "http://rest", None,  # type: ignore[arg-type]
                     transport=httpx2.MockTransport(db.handler))
    db.insert(1, "u-staff")
    db.insert(2, "u-staff")
    run(sinh.run_once())
    run(sinh.decide(tok("u-dir"), BANG, "1", True))
    assert flow.procs["p1"]["open"] is None and flow.procs["p1"]["vars"]["ketQua1"] == "duyet"
    db.delete(2)
    run(sinh.run_once())
    assert flow.procs["p2"]["deleted"] == "dong-da-xoa"


def test_flowable_down_keeps_the_queue_in_order(sinh, db, flow):
    db.insert(3, "u-staff")
    flow.down = True
    assert run(sinh.run_once()) == 0 and len(db.queue) == 1
    flow.down = False
    run(sinh.run_once())
    flow.down = True
    run(sinh.decide(tok("u-m1"), BANG, "3", True))         # CSDL đã ghi: vòng sau làm nốt
    assert db.rows[3]["buoc_duyet"] == 2 and len(db.queue) == 1
    flow.down = False
    assert run(sinh.run_once()) == 1
    assert flow.procs["p1"]["hist"][0]["assignee"] == "u-m1" and open_task(flow).form_key == "sinh.buoc2"


def test_inbox_lists_the_step_for_others_of_the_tenant_only(sinh, db, flow):
    db.insert(4, "u-m1")
    run(sinh.run_once())
    task = open_task(flow)
    assert inbox_entry(task, actor("manager", "u-m2")) == {
        "id": task.id, "name": "Duyệt bước 1", "form_key": "sinh.buoc1", "document_id": None,
        "created_at": task.created_at, "due_on": None, "urgency": "normal", "link": f"/sinh/?dong=4#{BANG}"}
    assert inbox_entry(task, actor("manager", "u-m1")) is None
    assert inbox_entry(task, actor("manager", "u-m2", tenant=OTHER)) is None


def test_office_complete_task_decides_through_the_database(sinh, db, flow):
    db.insert(5, "u-staff")
    run(sinh.run_once())
    task = open_task(flow)
    assert run(sinh.complete_task(actor("manager", "u-m2"), tok("u-m2"), task.id, "approve", None)) is None
    with pytest.raises(SinhDuyetError) as e:
        run(sinh.complete_task(actor("manager", "u-m2", tenant=OTHER), tok("u-m2"), task.id, "duyet", None))
    assert e.value.status == 404
    assert run(sinh.complete_task(actor("manager", "u-m2"), tok("u-m2"), task.id, "duyet", {"y_kien": "ok"})) == {
        "task_id": task.id, "document_id": None}
    assert db.rows[5]["y_kien_duyet"] == "ok" and open_task(flow).form_key == "sinh.buoc2"


def test_routes_need_a_token_of_app_sinh(sinh, db, flow):
    app = FastAPI()
    sinh.install(app)
    c = TestClient(app)
    db.insert(6, "u-staff")
    path = f"/api/workflow/sinh/duyet/{BANG}/6"
    assert c.post(path, json={"ket_qua": "duyet"}).status_code == 401
    r = c.post(path, json={"ket_qua": "duyet"}, headers={"Authorization": f"Bearer {tok('u-m1', azp='app-office')}"})
    assert r.status_code == 403
    bad = c.post(path, json={"ket_qua": "ok"}, headers={"Authorization": f"Bearer {tok('u-m1')}"})
    assert bad.status_code == 400
    r = c.post(path, json={"ket_qua": "duyet", "y_kien": "Được"}, headers={"Authorization": f"Bearer {tok('u-m1')}"})
    assert r.status_code == 200 and r.json()["buoc_duyet"] == 2
    r = c.post(path, json={"ket_qua": "duyet"}, headers={"Authorization": f"Bearer {tok('u-m2')}"})
    assert r.status_code == 403 and "director" in r.json()["detail"]["message"]
    r = c.get(path, headers={"Authorization": f"Bearer {tok('u-staff')}"})
    assert r.status_code == 200 and [s["ket_qua"] for s in r.json()] == ["duyet", None]
    missing = c.get(f"/api/workflow/sinh/duyet/{BANG}/99", headers={"Authorization": f"Bearer {tok('u-staff')}"})
    assert missing.status_code == 404


def test_director_of_the_tenant_watches_the_approval_on_the_monitor(sinh, db, flow):
    """Giám sát quy trình (/quy-trinh, Action processInstances, chỉ lãnh đạo đơn vị): phiên duyệt hiện cho đúng đơn vị,
    sơ đồ vẽ từ BPMN DI của bản deploy, bước đang chờ active, bước đã xong done, dòng bước có người duyệt."""
    monitor = Monitor(flow, db)  # type: ignore[arg-type]
    director = actor("director", "u-dir")
    db.insert(9, "u-staff")
    run(sinh.run_once())
    listed = run(monitor.instances(director))
    assert listed["total"] == 1
    assert listed["items"][0]["key"] == KEY and listed["items"][0]["startedBy"] == "u-staff"
    assert listed["items"][0]["current"] == [{"name": "Duyệt bước 1", "assignee": None, "since": "2026-12-08T01:00"}]
    assert run(monitor.instances(actor("director", "u-dir-b", tenant=OTHER)))["total"] == 0

    def states() -> dict[str, str]:
        detail = run(monitor.instance(director, "p1"))
        return {n["id"]: n["state"] for n in detail["diagram"]["nodes"]} | {
            e["id"]: e["state"] for e in detail["diagram"]["edges"]} | {"steps": detail["steps"]}

    assert {k: v for k, v in states().items() if k != "steps"} == {
        "batDau": "done", "buoc1": "active", "conBuoc2": "", "buoc2": "", "xong": "",
        "vaoBuoc1": "done", "sauBuoc1": "", "vaoBuoc2": "", "ketThuc1": "", "ketThuc2": ""}
    run(sinh.decide(tok("u-m2"), BANG, "9", True))
    after = states()
    assert (after["buoc1"], after["conBuoc2"], after["vaoBuoc2"], after["buoc2"]) == ("done", "done", "done", "active")
    step1 = next(s for s in after["steps"] if s["id"] == "buoc1")
    assert step1["assignee"] == "Trần Trưởng Phòng" and step1["endedAt"] == "2026-12-08T09:00"
    run(sinh.decide(tok("u-dir"), BANG, "9", False))
    done = states()
    assert (done["buoc2"], done["ketThuc2"], done["xong"], done["ketThuc1"]) == ("done", "done", "done", "")
    assert run(monitor.instances(director, "finished"))["items"][0]["endedAt"] == "2026-12-08T09:00"
    with pytest.raises(MonitorError):
        run(monitor.instance(actor("director", "u-dir-b", tenant=OTHER), "p1"))
