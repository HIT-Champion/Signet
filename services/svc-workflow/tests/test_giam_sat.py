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

"""Giám sát quy trình (#603): phiên Flowable của đơn vị, sơ đồ từ BPMN đã deploy, Action processInstances/-Instance."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import OTHER, TENANT, FakeFlowable, actor
from svc_workflow.app import create_app
from svc_workflow.config import Settings
from svc_workflow.flowable import FlowableError
from svc_workflow.giam_sat import Monitor, MonitorError
from svc_workflow.so_do import layout_xml
from test_app import ENV, NoDirectory
from test_so_do import PROCESSES, ROOT, SECRET, graphql_type

NGHI_PHEP = (ROOT / "apps" / "nghi-phep" / "workflow" / "don-nghi-phep.bpmn20.xml").read_bytes()
NO_DI = re.sub(rb"<bpmndi:BPMNDiagram.*</bpmndi:BPMNDiagram>", b"", NGHI_PHEP, flags=re.S)
DONE = "2026-12-01T08:05:00Z"


def run(coro):
    return asyncio.run(coro)


def key_of(row: dict[str, Any]) -> str:
    return row["processDefinitionId"].partition(":")[0]


def definition_id(key: str, version: int) -> str:
    return f"{key}:{version}:def-{version}"


def process(pid: str, key: str, version: int = 1, *, tenant=TENANT, started: str = "2026-12-01T08:00:00Z",
            ended: str | None = None, reason: str | None = None, **variables: str) -> dict[str, Any]:
    names = {"nghi-phep.don": "Đơn nghỉ phép", "van-ban-den": "Văn bản đến"}
    return {"id": pid, "processDefinitionId": definition_id(key, version), "processDefinitionName": names.get(key),
            "startTime": started, "endTime": ended, "deleteReason": reason,
            "variables": [{"name": "tenantId", "value": str(tenant)}]
            + [{"name": k, "value": v} for k, v in variables.items()]}


def step(activity: str, kind: str, *, ended: str | None = DONE, assignee: str | None = None) -> dict[str, Any]:
    return {"activityId": activity, "activityType": kind, "activityName": activity, "startTime": "2026-12-01T08:00:00Z",
            "endTime": ended, "assignee": assignee, "processDefinitionId": definition_id("nghi-phep.don", 2)}


@dataclass
class MonitorFlowable(FakeFlowable):
    history: list[dict[str, Any]] = field(default_factory=list)
    defs: dict[str, dict[str, Any]] = field(default_factory=dict)
    resources: dict[tuple[str, str], bytes] = field(default_factory=dict)
    queries: list[dict[str, Any]] = field(default_factory=list)

    def deploy(self, key: str, version: int, raw: bytes) -> None:
        deployment = f"dep-{key}-{version}"
        self.defs[definition_id(key, version)] = {
            "id": definition_id(key, version), "key": key, "version": version, "name": key,
            "deploymentId": deployment,
            "resource": f"http://flowable/repository/deployments/{deployment}/resources/workflow%2F{key}.bpmn20.xml"}
        self.resources[(deployment, f"workflow/{key}.bpmn20.xml")] = raw

    def _matching(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        if self.down:
            raise FlowableError("down")
        self.queries.append(query)
        wanted = {v["name"]: v["value"] for v in query.get("variables", [])}
        return [r for r in self.history
                if all({v["name"]: v["value"] for v in r["variables"]}.get(k) == x for k, x in wanted.items())
                and ("finished" not in query or bool(r["endTime"]) == query["finished"])
                and query.get("processInstanceId", r["id"]) == r["id"]
                and query.get("processDefinitionKey", key_of(r)) == key_of(r)]

    async def definitions(self, **params: Any) -> list[dict[str, Any]]:
        assert params == {"latest": "true"}
        latest: dict[str, dict[str, Any]] = {}
        for d in self.defs.values():
            if d["key"] not in latest or d["version"] > latest[d["key"]]["version"]:
                latest[d["key"]] = d
        return list(latest.values())

    async def historic_process_page(self, query: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
        rows = sorted(self._matching(query), key=lambda r: r["startTime"], reverse=True)
        return rows[query["start"]:query["start"] + query["size"]], len(rows)

    async def historic_processes(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        return self._matching(query)

    async def definition(self, definition_id: str) -> dict[str, Any] | None:
        return self.defs.get(definition_id)

    async def resource(self, deployment_id: str, name: str) -> bytes | None:
        return self.resources.get((deployment_id, name))


@pytest.fixture
def flowable() -> MonitorFlowable:
    f = MonitorFlowable()
    f.deploy("nghi-phep.don", 1, NO_DI)
    f.deploy("nghi-phep.don", 2, NGHI_PHEP)
    f.history = [
        process("p-cu", "nghi-phep.don", 1, started="2026-11-20T08:00:00Z", ended=DONE, initiator="u-staff-dt"),
        process("p-moi", "nghi-phep.don", 2, started="2026-12-01T09:00:00Z", initiator="u-staff-dt"),
        process("p-huy", "nghi-phep.don", 2, started="2026-11-25T08:00:00Z", ended=DONE, reason="cancelled",
                initiator="u-staff-dt"),
        process("p-vb", "van-ban-den", 1, started="2026-11-30T08:00:00Z", documentId="d-1"),
        process("p-khac", "nghi-phep.don", 2, tenant=OTHER, started="2026-12-01T10:00:00Z", initiator="u-x"),
    ]
    f.add_task("t-duyet", "nghi-phep.duyet", process="p-moi", key="nghi-phep.don", assignee="u-manager-dt",
               created="2026-12-01T09:00:01Z")
    f.add_task("t-vb", "vbden.chiDao", process="p-vb", created="2026-11-30T08:00:02Z")
    f.activity_rows["p-moi"] = [step("guiDon", "startEvent"), step("f1", "sequenceFlow"),
                                step("duyet", "userTask", ended=None, assignee="u-manager-dt"),
                                step("quaHan", "boundaryEvent", ended=None)]
    return f


@pytest.fixture
def monitor(flowable, hasura) -> Monitor:
    return Monitor(flowable, hasura, str(PROCESSES))


# --- bố cục từ BPMN đã deploy ----------------------------------------------------------------------

def test_layout_of_a_deployed_app_process():
    found = layout_xml(NGHI_PHEP)
    assert found["key"] == "nghi-phep.don" and {"guiDon", "duyet", "quaHan", "daDuyet"} <= set(found["nodes"])
    assert found["exits"] == {"quaHan": ["f6"]}


@pytest.mark.parametrize("raw", [
    NO_DI,                                                              # không có DI: không vẽ được
    b"<?xml version='1.0'?><!DOCTYPE x [<!ENTITY a 'b'>]><x>&a;</x>",   # chặn như lúc cài ứng dụng
    b"khong phai xml", b"<definitions/>",
])
def test_unusable_deployed_bpmn_gives_no_layout(raw):
    assert layout_xml(raw) is None


# --- danh sách phiên --------------------------------------------------------------------------------

def test_running_instances_of_the_tenant_newest_first(monitor, flowable):
    page = run(monitor.instances(actor("director")))
    assert page["total"] == 2 and [r["id"] for r in page["items"]] == ["p-moi", "p-vb"]
    moi, vb = page["items"]
    assert moi == {"id": "p-moi", "key": "nghi-phep.don", "name": "Đơn nghỉ phép", "version": 2, "app": "nghi-phep",
                   "startedAt": "2026-12-01T09:00:00Z", "endedAt": None, "cancelled": False,
                   "startedBy": "Nguyễn Văn An", "current": [
                       {"name": "nghi-phep.duyet", "assignee": "Phạm Thị Thu", "since": "2026-12-01T09:00:01Z"}]}
    # văn bản đến không ghi người gửi; việc chỉ đạo chưa ai nhận
    assert (vb["app"], vb["startedBy"], vb["current"][0]["assignee"]) == (None, None, None)
    assert flowable.queries[0]["variables"] == [
        {"name": "tenantId", "value": str(TENANT), "operation": "equals", "type": "string"}]


def test_finished_and_all_pages(monitor):
    done = run(monitor.instances(actor("director"), "finished"))
    assert [(r["id"], r["version"], r["cancelled"], r["current"]) for r in done["items"]] == [
        ("p-huy", 2, True, []), ("p-cu", 1, False, [])]
    page = run(monitor.instances(actor("director"), "all", 1, 2))
    assert page["total"] == 4 and [r["id"] for r in page["items"]] == ["p-vb", "p-huy"]


@pytest.mark.parametrize("args", [("dang-chay", 0, 20), ("running", -1, 20), ("running", 0, 0),
                                  ("running", 0, 101), ("running", "0", 20), ("running", 0, True)])
def test_bad_page_arguments(monitor, args):
    with pytest.raises(MonitorError) as err:
        run(monitor.instances(actor("director"), *args))
    assert (err.value.status, err.value.code) == (400, "bad_request")


def test_flowable_down(monitor, flowable):
    flowable.down = True
    for call in (monitor.instances(actor("director")), monitor.instance(actor("director"), "p-moi")):
        with pytest.raises(MonitorError) as err:
            run(call)
        assert (err.value.status, err.value.code) == (503, "workflow_unavailable")


def test_names_missing_when_the_directory_has_no_one(monitor, hasura):
    hasura.users = {}
    assert run(monitor.instances(actor("director")))["items"][0]["startedBy"] is None


# --- một phiên --------------------------------------------------------------------------------------

def test_instance_draws_the_deployed_version_and_its_steps(monitor):
    detail = run(monitor.instance(actor("director"), "p-moi"))
    assert detail["instance"]["version"] == 2
    nodes = {n["id"]: n["state"] for n in detail["diagram"]["nodes"]}
    assert (nodes["guiDon"], nodes["duyet"], nodes["quaHan"], nodes["daDuyet"]) == ("done", "active", "", "")
    # không có đường đi, gateway, boundary chưa bắn
    assert [(s["id"], s["kind"], s["endedAt"], s["assignee"]) for s in detail["steps"]] == [
        ("guiDon", "startEvent", DONE, None), ("duyet", "userTask", None, "Phạm Thị Thu")]


def test_fired_boundary_shows_as_a_step(monitor, flowable):
    flowable.activity_rows["p-moi"] = [step("guiDon", "startEvent"), step("duyet", "userTask"),
                                       step("quaHan", "boundaryEvent"), step("f6", "sequenceFlow"),
                                       step("duyetHieuTruong", "userTask", ended=None)]
    detail = run(monitor.instance(actor("director"), "p-moi"))
    assert [s["id"] for s in detail["steps"]] == ["guiDon", "duyet", "quaHan", "duyetHieuTruong"]
    assert {n["id"]: n["state"] for n in detail["diagram"]["nodes"]}["quaHan"] == "done"


def test_version_without_di_has_no_diagram_but_keeps_steps(monitor, flowable):
    flowable.activity_rows["p-cu"] = [step("guiDon", "startEvent"), step("daDuyet", "endEvent")]
    detail = run(monitor.instance(actor("director"), "p-cu"))
    assert detail["diagram"] is None and [s["id"] for s in detail["steps"]] == ["guiDon", "daDuyet"]


def test_office_process_on_an_old_deployment_falls_back_to_the_image_file(monitor, flowable):
    flowable.defs[definition_id("van-ban-den", 1)] = {"deploymentId": "dep-vb", "resource": ""}
    detail = run(monitor.instance(actor("director"), "p-vb"))
    assert detail["diagram"]["key"] == "van-ban-den" and detail["instance"]["key"] == "van-ban-den"


@pytest.mark.parametrize("pid", ["p-khac", "khong-co", "../x", "", None])
def test_other_tenant_or_unknown_is_not_found(monitor, pid):
    with pytest.raises(MonitorError) as err:
        run(monitor.instance(actor("director"), pid))
    assert (err.value.status, err.value.code) == (404, "process_not_found")


# --- Action ----------------------------------------------------------------------------------------

@pytest.fixture
def client(hasura, flowable):
    settings = Settings.from_env({**ENV, "MOC_PROCESSES_DIR": str(PROCESSES)})
    app = create_app(settings, hasura=hasura, flowable=flowable, directory=NoDirectory())  # type: ignore[arg-type]
    with TestClient(app) as c:
        yield c


def action(c, name: str, role: str, payload: dict[str, Any]):
    return c.post(f"/actions/{name}", headers={"X-Moc-Action-Secret": SECRET}, json={
        "action": {"name": name}, "input": payload,
        "session_variables": {"x-hasura-role": role, "x-hasura-user-id": "u-director",
                              "x-hasura-tenant-id": str(TENANT)}})


def test_actions_for_director_with_the_graphql_shape(client):
    r = action(client, "processInstances", "director", {"state": None, "offset": None, "limit": None})
    assert r.status_code == 200
    page = r.json()
    assert set(page) == graphql_type("ProcessInstancePage") and page["total"] == 2
    assert all(set(i) == graphql_type("ProcessInstanceRow") for i in page["items"])
    assert all(set(c) == graphql_type("CurrentStep") for i in page["items"] for c in i["current"])
    r = action(client, "processInstance", "director", {"id": "p-moi"})
    assert r.status_code == 200
    detail = r.json()
    assert set(detail) == graphql_type("ProcessInstanceDetail")
    assert all(set(s) == graphql_type("ProcessStep") for s in detail["steps"])
    assert set(detail["diagram"]) == graphql_type("DocumentProcess")
    r = action(client, "processInstances", "director", {"state": "x"})
    assert r.status_code == 400 and r.json()["extensions"]["code"] == "bad_request"
    # quản trị đơn vị chỉ xem được như lãnh đạo; vai trò khác bị từ chối
    assert action(client, "processInstance", "tenant_admin", {"id": "p-moi"}).status_code == 200
    r = action(client, "processMaps", "tenant_admin", {})
    assert r.status_code == 200 and all(set(m) == graphql_type("ProcessMap") for m in r.json())
    for role in ("clerk", "staff", "manager"):
        r = action(client, "processInstance", role, {"id": "p-moi"})
        assert r.status_code == 403 and r.json()["extensions"]["code"] == "forbidden", role


def test_hasura_metadata_declares_the_actions():
    sdl = (ROOT / "db" / "metadata" / "actions.graphql").read_text(encoding="utf-8")
    assert "processInstances(state: String, offset: Int, limit: Int, key: String): ProcessInstancePage!" in sdl
    assert "processMaps: [ProcessMap!]!" in sdl
    assert "processInstance(id: String!): ProcessInstanceDetail!" in sdl
    meta = (ROOT / "db" / "metadata" / "actions.yaml").read_text(encoding="utf-8")
    for name in ("processInstances", "processInstance", "processMaps"):
        block = re.search(rf"^  - name: {name}\n(.*?)(?=^  - name: |^custom_types:)", meta, re.S | re.M)
        assert block, name
        assert "type: query" in block.group(1) and f"/actions/{name}'" in block.group(1)
        assert re.findall(r"- role: (\w+)", block.group(1)) == ["director", "tenant_admin"]
    for name in ("ProcessInstancePage", "ProcessInstanceRow", "CurrentStep", "ProcessInstanceDetail", "ProcessStep",
                 "ProcessMap"):
        assert f"    - name: {name}\n" in meta, name


def test_maps_list_each_latest_process_with_running_count_and_plain_diagram(monitor):
    maps = run(monitor.maps(actor("director")))
    assert [(m["key"], m["version"], m["running"]) for m in maps] == [("nghi-phep.don", 2, 1)]
    assert maps[0]["diagram"]["key"] == "nghi-phep.don"
    assert {n.get("state") for n in maps[0]["diagram"]["nodes"].values()} <= {None, ""}


def test_instances_filtered_by_process_key(monitor):
    page = run(monitor.instances(actor("director"), "all", key="van-ban-den"))
    assert [r["id"] for r in page["items"]] == ["p-vb"]
    with pytest.raises(MonitorError):
        run(monitor.instances(actor("director"), "all", key="../x"))
