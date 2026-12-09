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


"""Văn bản đi: trình, duyệt hoặc trả lại, phát hành (Action submitOutgoing, completeTask cho việc vbdi.*)."""

from __future__ import annotations

import asyncio
import json

import httpx2
import pytest

from conftest import DEPT_DT, MAIN, OTHER, OUT, TENANT, actor
from svc_workflow.files import FilesClient, FilesError
from svc_workflow.flowable import FlowableClient
from svc_workflow.service_token import ServiceToken
from svc_workflow.workflow import BASE32, WorkflowError, new_verify_code

DRAFTER = actor("staff", "u-staff-dt", dept=DEPT_DT)
MANAGER = actor("manager", "u-manager-dt", dept=DEPT_DT)
DIRECTOR = actor("director", "u-director")
CLERK = actor("clerk", "u-clerk")
MANAGER_GROUP = f"t:{TENANT}:d:{DEPT_DT}:manager"
CLERK_GROUP = f"t:{TENANT}:clerk"


def run(coro):
    return asyncio.run(coro)


def writes(hasura, op):
    return [w for w in hasura.writes if w[0] == op]


def test_first_submission_starts_the_process_and_moves_to_review(workflow, hasura, flowable, files):
    result = run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert result == {"document_id": OUT, "status": "in_review"}
    started = flowable.started[0]
    assert (started["departmentId"], started["drafterId"], started["signerId"]) == (str(DEPT_DT), "u-staff-dt", "u-director")
    (_, variables, who), = writes(hasura, "Trinh")
    assert variables["set"] == {"status": "in_review", "signer_id": "u-director"}
    assert variables["event"]["kind"] == "office.document.submitted" and who.user_id == "u-staff-dt"
    # sự kiện trình ghi đúng văn bản chính đã kiểm (bytea "\x…" thành hex) — lần duyệt so với nó
    assert variables["event"]["data"] == {"signer_id": "u-director", "main": MAIN} and files.main_checks == ["f-main"]
    assert hasura.outgoing["process_id"] == f"proc-{OUT}"   # gắn khi còn trống, trước lúc chuyển trạng thái


def test_first_submission_puts_the_due_date_in_the_process(workflow, hasura, flowable):
    hasura.outgoing["due_on"] = "2026-12-20"
    run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert flowable.started[0]["dueOn"] == "2026-12-20"     # mọi bước (Hộp việc) đọc hạn từ biến này


@pytest.mark.parametrize("due", ["2026-12-31", None])
def test_resubmission_moves_the_due_date_or_clears_it(workflow, hasura, flowable, due):
    """Người soạn đổi hoặc bỏ hạn lúc sửa theo ý kiến trả lại: các bước sau không còn thấy hạn cũ."""
    hasura.outgoing.update(status="returned", process_id="p-out", signer_id="u-director", due_on=due)
    flowable.add_task("t-sua", "vbdi.chinhSua", assignee="u-staff-dt", doc=OUT, process="p-out")
    run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert flowable.completed == [("t-sua", {"signerId": "u-director", "dueOn": due or ""})]


def test_found_process_takes_the_due_date_of_this_submission(workflow, hasura, flowable):
    hasura.outgoing["due_on"] = "2026-12-24"
    flowable.processes[OUT] = "p-old"
    flowable.variables["p-old"] = {"signerId": "u-director", "dueOn": ""}
    flowable.add_task("t-phong", "vbdi.duyetPhong", groups=[MANAGER_GROUP], doc=OUT, process="p-old")
    run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert flowable.variables["p-old"]["dueOn"] == "2026-12-24"


def test_double_submission_submits_once(workflow, hasura, flowable):
    hasura.slow = flowable.slow = True

    async def twice():
        return await asyncio.gather(*(workflow.submit_outgoing(DRAFTER, OUT, "u-director") for _ in range(2)))

    assert run(twice()) == [{"document_id": OUT, "status": "in_review"}] * 2
    assert len(writes(hasura, "Trinh")) == 1 and len(flowable.started) == 1 and flowable.deleted == []


def test_only_the_drafter_submits(workflow, hasura):
    with pytest.raises(WorkflowError) as err:
        run(workflow.submit_outgoing(actor("staff", "u-staff-ktpm"), OUT, "u-director"))
    assert err.value.code == "not_your_document" and not hasura.writes


def test_draft_must_name_recipients_before_submission(workflow, hasura, flowable):
    hasura.outgoing["recipients"] = []
    with pytest.raises(WorkflowError, match="nơi nhận"):
        run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert not hasura.writes and not flowable.started


def test_submission_needs_a_main_pdf(workflow, hasura, flowable, files):
    hasura.main = None      # văn bản cũ chỉ có nội dung form, chưa tải PDF lên
    with pytest.raises(WorkflowError, match="chưa có văn bản chính") as err:
        run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert (err.value.code, err.value.status, err.value.fields) == ("invalid_data", 400, {"main_file": "required"})
    assert not hasura.writes and not flowable.started and not files.main_checks


@pytest.mark.parametrize(("error", "code", "status", "fields"), [
    (FilesError("svc-files trả 422", 422, "main_unreadable"), "invalid_data", 400, {"main_file": "unreadable"}),
    (FilesError("svc-files trả 422", 422, "main_signed"), "invalid_data", 400, {"main_file": "signed"}),
    (FilesError("svc-files trả 404", 404, "not_found"), "invalid_data", 400, {"main_file": "required"}),
    (FilesError("svc-files trả 503", 503, "storage_unavailable"), "files_unavailable", 503, None),
    (FilesError("Không gọi được svc-files: hết giờ"), "files_unavailable", 503, None),
])
def test_files_service_must_open_the_main_pdf_at_submission(workflow, hasura, flowable, files, error, code, status,
                                                            fields):
    files.main_error = error
    with pytest.raises(WorkflowError) as err:
        run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert (err.value.code, err.value.status, err.value.fields) == (code, status, fields)
    assert not hasura.writes and not flowable.started


@pytest.mark.parametrize("signer", ["u-manager-dt", "u-clerk", "khong-co"])
def test_signer_must_be_a_director_of_the_tenant(workflow, hasura, signer):
    with pytest.raises(WorkflowError, match="lãnh đạo đơn vị"):
        run(workflow.submit_outgoing(DRAFTER, OUT, signer))


def test_units_in_the_system_are_checked_before_submission(workflow, hasura, flowable):
    hasura.outgoing["recipient_tenant_ids"] = [str(OTHER)]
    assert run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))["status"] == "in_review"
    (_, variables, who), = [c for c in hasura.dispatch_calls if c[0] == "DispatchUnits"]
    assert variables == {"ids": [str(OTHER)]} and who.user_id == "u-staff-dt"


@pytest.mark.parametrize(("units", "restricted", "code", "message"), [
    ([str(OTHER)], True, "restricted", "Văn bản hạn chế không gửi liên thông trong hệ thống"),
    ([str(OTHER), str(TENANT)], False, "self", "chính đơn vị mình"),
    ([str(OTHER), "0f0f0f0f-0000-4000-8000-000000000000"], False, "unknown", "không có trong hệ thống"),
])
def test_units_in_the_system_must_be_other_real_units(workflow, hasura, flowable, units, restricted, code, message):
    hasura.outgoing.update(recipient_tenant_ids=units, restricted=restricted)
    with pytest.raises(WorkflowError, match=message) as err:
        run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert (err.value.code, err.value.status, err.value.fields) == ("invalid", 400, {"recipient_tenant_ids": code})
    assert not hasura.writes and not flowable.started


@pytest.mark.parametrize(("error", "message"), [
    ('new row for relation "documents" violates check constraint "documents_restricted_local"',
     "Văn bản hạn chế không gửi liên thông"),
    ("documents_recipient_units: đơn vị nhận chỉ đổi được khi văn bản còn là dự thảo", "Đơn vị nhận trong hệ thống"),
    ('new row for relation "documents" violates check constraint "documents_recipient_units_other"',
     "Đơn vị nhận trong hệ thống"),
])
def test_database_refusals_of_units_read_in_vietnamese(workflow, hasura, error, message):
    hasura.fail_writes = error
    with pytest.raises(WorkflowError, match=message) as err:
        run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert (err.value.code, err.value.status) == ("constraint", 409)


def test_department_without_manager_cannot_review(workflow, hasura):
    hasura.users["u-manager-dt"]["enabled"] = False
    with pytest.raises(WorkflowError) as err:
        run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert err.value.code == "no_manager"


@pytest.mark.parametrize("status", ["approved", "issued"])
def test_cannot_submit_after_review(workflow, hasura, status):
    hasura.outgoing["status"] = status
    with pytest.raises(WorkflowError) as err:
        run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert err.value.code == "wrong_status"


def test_resubmission_after_return_finishes_revision_with_new_signer(workflow, hasura, flowable):
    hasura.users["u-director-2"] = {"id": "u-director-2", "department_id": None, "role": "director", "enabled": True}
    hasura.outgoing.update(status="returned", process_id="p-out", signer_id="u-director")
    flowable.add_task("t-sua", "vbdi.chinhSua", assignee="u-staff-dt", doc=OUT, process="p-out")
    run(workflow.submit_outgoing(DRAFTER, OUT, "u-director-2"))
    (_, variables, _), = writes(hasura, "Trinh")
    assert variables["set"] == {"status": "in_review", "signer_id": "u-director-2"}
    assert variables["event"]["kind"] == "office.document.resubmitted"
    assert flowable.completed == [("t-sua", {"signerId": "u-director-2", "dueOn": ""})] and not flowable.started


def test_retrying_a_submission_does_not_write_twice(workflow, hasura, flowable):
    hasura.outgoing.update(status="in_review", process_id="p-out", signer_id="u-director")
    flowable.add_task("t-sua", "vbdi.chinhSua", assignee="u-staff-dt", doc=OUT, process="p-out")
    run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert not hasura.writes and flowable.completed == [("t-sua", {"signerId": "u-director", "dueOn": ""})]


def test_first_submission_retried_with_another_signer_moves_the_signer_in_the_process(workflow, hasura, flowable):
    hasura.users["u-director-2"] = {"id": "u-director-2", "department_id": None, "role": "director", "enabled": True}
    flowable.then(OUT, "t-phong", "vbdi.duyetPhong", groups=[MANAGER_GROUP], doc=OUT)
    hasura.fail_once = "Trinh"      # quy trình đã khởi chạy và gắn, ghi trạng thái thì Hasura hết giờ chờ
    with pytest.raises(WorkflowError) as err:
        run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert err.value.status == 503 and hasura.outgoing["status"] == "draft"
    pid = hasura.outgoing["process_id"]
    assert flowable.variables[pid]["signerId"] == "u-director"

    # trình lại, chọn người ký khác: Flowable giao việc ký cho đúng người CSDL ghi (bản phát hành in tên người này)
    run(workflow.submit_outgoing(DRAFTER, OUT, "u-director-2"))
    assert flowable.variables[pid]["signerId"] == "u-director-2" and len(flowable.started) == 1
    (_, variables, _), = writes(hasura, "Trinh")
    assert variables["set"] == {"status": "in_review", "signer_id": "u-director-2"}
    assert variables["event"]["kind"] == "office.document.submitted"


def test_found_process_takes_the_signer_of_this_submission(workflow, hasura, flowable):
    flowable.processes[OUT] = "p-old"       # lần trình trước khởi chạy được mà chưa gắn được vào văn bản
    flowable.variables["p-old"] = {"signerId": "u-director-cu"}
    flowable.add_task("t-phong", "vbdi.duyetPhong", groups=[MANAGER_GROUP], doc=OUT, process="p-old")
    run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert hasura.outgoing["process_id"] == "p-old" and not flowable.started
    assert flowable.variables["p-old"]["signerId"] == "u-director"


def test_signer_cannot_move_once_the_signing_task_exists(workflow, hasura, flowable):
    hasura.outgoing.update(process_id="p-out")
    flowable.variables["p-out"] = {"signerId": "u-director-cu"}
    flowable.add_task("t-ky", "vbdi.duyetDonVi", assignee="u-director-cu", doc=OUT, process="p-out")
    with pytest.raises(WorkflowError) as err:
        run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert (err.value.code, err.value.status) == ("signer_locked", 409)
    assert not hasura.writes and flowable.variables["p-out"] == {"signerId": "u-director-cu"}


def test_flowable_client_overwrites_process_variables_with_put():
    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append((request.method, request.url.path, json.loads(request.content)))
        return httpx2.Response(201, json=json.loads(request.content))

    async def put() -> None:
        client = FlowableClient("http://flowable:8080/flowable-rest/service", "rest-admin", "x",
                                transport=httpx2.MockTransport(handler))
        try:
            await client.set_variables("p-1", {"signerId": "u-director-2"})
        finally:
            await client.aclose()

    run(put())
    # PUT ghi đè biến đã có (POST thì Flowable trả 409 khi biến đã có)
    assert seen == [("PUT", "/flowable-rest/service/runtime/process-instances/p-1/variables",
                     [{"name": "signerId", "type": "string", "value": "u-director-2"}])]


def test_resubmission_waits_until_the_return_reaches_the_process(workflow, hasura, flowable):
    hasura.outgoing.update(status="in_review", process_id="p-out", signer_id="u-director")
    flowable.add_task("t-phong", "vbdi.duyetPhong", groups=[MANAGER_GROUP], doc=OUT, process="p-out")
    flowable.then("t-phong", "t-sua", "vbdi.chinhSua", assignee="u-staff-dt", doc=OUT)
    flowable.fail_complete = 1
    with pytest.raises(WorkflowError, match="Đã lưu"):
        run(workflow.complete_task(MANAGER, "t-phong", "return", {"note": "Sửa lại nơi nhận"}))
    hasura.outgoing["status"] = "returned"      # như CSDL sau DoiTrangThai; Flowable vẫn ở bước duyệt cấp phòng

    with pytest.raises(WorkflowError) as err:
        run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert (err.value.code, err.value.status) == ("return_pending", 409)
    assert not writes(hasura, "Trinh") and hasura.outgoing["status"] == "returned"

    # lãnh đạo phòng bấm lại: Flowable sang bước sửa; người soạn trình lại được
    run(workflow.complete_task(MANAGER, "t-phong", "return", {"note": "Sửa lại nơi nhận"}))
    run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    assert len(writes(hasura, "Trinh")) == 1 and hasura.outgoing["status"] == "in_review"
    assert flowable.completed == [("t-phong", {"outcome": "return"}),
                                  ("t-sua", {"signerId": "u-director", "dueOn": ""})]


def test_department_approval_records_event_and_moves_to_signer(workflow, hasura, flowable):
    hasura.outgoing["status"] = "in_review"
    flowable.add_task("t-phong", "vbdi.duyetPhong", groups=[MANAGER_GROUP], doc=OUT)
    run(workflow.complete_task(MANAGER, "t-phong", "approve", {"note": "Đồng ý trình ký"}))
    (_, variables, _), = writes(hasura, "GhiSuKien")
    assert variables["event"]["kind"] == "office.document.reviewed" and variables["event"]["data"]["main"] == MAIN
    assert flowable.completed == [("t-phong", {"outcome": "approve"})]


@pytest.mark.parametrize(("main", "code"), [
    (None, "no_main"),
    ({"version": 2, "file": {"id": "f-moi", "sha256": "\\x" + "ef" * 32}}, "main_changed"),
])
def test_approval_needs_the_main_of_the_latest_submission(workflow, hasura, flowable, main, code):
    hasura.outgoing["status"] = "in_review"
    hasura.main = main
    flowable.add_task("t-phong", "vbdi.duyetPhong", groups=[MANAGER_GROUP], doc=OUT)
    with pytest.raises(WorkflowError) as err:
        run(workflow.complete_task(MANAGER, "t-phong", "approve", {}))
    assert (err.value.code, err.value.status) == (code, 409)
    assert not hasura.writes and not flowable.claims and not flowable.completed

    # trả lại vẫn được: người soạn tải văn bản chính lên rồi trình lại
    run(workflow.complete_task(MANAGER, "t-phong", "return", {"note": "Tải lại văn bản chính"}))
    (_, variables, _), = writes(hasura, "DoiTrangThai")
    assert variables["status"] == "returned" and "main" not in variables["event"]["data"]
    assert flowable.completed == [("t-phong", {"outcome": "return"})]


def test_resubmitting_a_new_main_lets_the_reviewer_approve_it(workflow, hasura, flowable):
    new = {"file_id": "f-moi", "version": 2, "sha256": "ef" * 32}
    hasura.main = {"version": 2, "file": {"id": "f-moi", "sha256": "\\x" + new["sha256"]}}
    hasura.outgoing.update(status="returned", process_id="p-out", signer_id="u-director")
    flowable.add_task("t-sua", "vbdi.chinhSua", assignee="u-staff-dt", doc=OUT, process="p-out")
    flowable.then("t-sua", "t-phong", "vbdi.duyetPhong", groups=[MANAGER_GROUP], doc=OUT)
    run(workflow.submit_outgoing(DRAFTER, OUT, "u-director"))
    run(workflow.complete_task(MANAGER, "t-phong", "approve", {}))
    (_, variables, _), = writes(hasura, "GhiSuKien")
    assert variables["event"]["data"]["main"] == new     # so với lần trình lại, không với lần trình đầu


def test_returning_needs_a_reason_and_sets_status(workflow, hasura, flowable):
    hasura.outgoing["status"] = "in_review"
    flowable.add_task("t-phong", "vbdi.duyetPhong", groups=[MANAGER_GROUP], doc=OUT)
    with pytest.raises(WorkflowError) as err:
        run(workflow.complete_task(MANAGER, "t-phong", "return", {}))
    assert err.value.code == "invalid_data"
    run(workflow.complete_task(MANAGER, "t-phong", "return", {"note": "Sửa lại nơi nhận"}))
    (_, variables, _), = writes(hasura, "DoiTrangThai")
    assert variables["status"] == "returned" and variables["event"]["note"] == "Sửa lại nơi nhận"
    assert flowable.completed == [("t-phong", {"outcome": "return"})]



def test_retry_with_another_choice_finishes_the_saved_one(workflow, hasura, flowable):
    hasura.outgoing["status"] = "in_review"
    flowable.add_task("t-phong", "vbdi.duyetPhong", groups=[MANAGER_GROUP], doc=OUT)
    flowable.fail_complete = 1
    with pytest.raises(WorkflowError, match="Đã lưu"):
        run(workflow.complete_task(MANAGER, "t-phong", "return", {"note": "Sửa lại nơi nhận"}))
    # bấm lại nhưng chọn đồng ý: Flowable đi đúng nhánh đã ghi (trả lại), không ghi thêm
    run(workflow.complete_task(MANAGER, "t-phong", "approve", {"note": "Đồng ý trình ký"}))
    assert [w[0] for w in hasura.writes] == ["DoiTrangThai"]
    assert flowable.completed == [("t-phong", {"outcome": "return"})]

def test_signer_approval_sets_approved(workflow, hasura, flowable):
    hasura.outgoing.update(status="in_review", signer_id="u-director")
    flowable.add_task("t-ky", "vbdi.duyetDonVi", assignee="u-director", doc=OUT)
    with pytest.raises(WorkflowError) as err:
        run(workflow.complete_task(actor("director", "u-director-khac"), "t-ky", "approve", {}))
    assert err.value.code == "not_your_task"
    run(workflow.complete_task(DIRECTOR, "t-ky", "approve", {}))
    (_, variables, _), = writes(hasura, "DoiTrangThai")
    assert variables["status"] == "approved" and variables["event"]["kind"] == "office.document.approved"
    assert variables["event"]["data"]["main"] == MAIN


def test_review_needs_document_in_review(workflow, hasura, flowable):
    hasura.outgoing["status"] = "draft"
    flowable.add_task("t-phong", "vbdi.duyetPhong", groups=[MANAGER_GROUP], doc=OUT)
    with pytest.raises(WorkflowError) as err:
        run(workflow.complete_task(MANAGER, "t-phong", "approve", {}))
    assert err.value.code == "wrong_status" and not hasura.writes


def test_revision_task_is_finished_by_resubmitting_not_complete_task(workflow, flowable):
    flowable.add_task("t-sua", "vbdi.chinhSua", assignee="u-staff-dt", doc=OUT)
    with pytest.raises(WorkflowError) as err:
        run(workflow.complete_task(DRAFTER, "t-sua", "done", {}))
    assert err.value.code == "use_submit" and not flowable.completed


def test_issuing_numbers_renders_and_records_hash(workflow, hasura, flowable, files):
    hasura.outgoing.update(status="approved", signer_id="u-director")
    flowable.add_task("t-ph", "vbdi.phatHanh", groups=[CLERK_GROUP], doc=OUT)
    run(workflow.complete_task(CLERK, "t-ph", "issue", {"is_public": True}))

    # svc-files dựng từ đúng văn bản chính đã ký duyệt
    assert len(hasura.numbered) == 1 and files.calls == [("u-clerk", OUT, MAIN["sha256"])]
    (_, variables, who), = writes(hasura, "PhatHanh")
    assert variables["sha"] == "\\x" + "ab" * 32 and variables["public"] is True
    assert variables["file"] == {"document_id": OUT, "file_id": "f-1", "role": "issued", "added_by": "u-clerk"}
    data = variables["event"]["data"]
    assert (data["symbol"], data["verify_code"], data["is_public"]) == ("05/TB-CNTT", hasura.numbered[0]["code"], True)
    assert data["source"] == MAIN
    assert who.user_id == "u-clerk" and flowable.claims == [("t-ph", "u-clerk")]
    assert flowable.completed == [("t-ph", {"outcome": "issue"})]


@pytest.mark.parametrize(("code", "status"), [("no_main", 409), ("main_changed", 409), ("main_unreadable", 422)])
def test_files_service_refusing_the_main_keeps_its_code(workflow, hasura, flowable, files, code, status):
    hasura.outgoing.update(status="approved", signer_id="u-director")
    flowable.add_task("t-ph", "vbdi.phatHanh", groups=[CLERK_GROUP], doc=OUT)
    files.issue_error = FilesError(f"svc-files trả {status}", status, code)
    with pytest.raises(WorkflowError) as err:
        run(workflow.complete_task(CLERK, "t-ph", "issue", {}))
    assert (err.value.code, err.value.status) == (code, status)
    assert not writes(hasura, "PhatHanh") and flowable.claims == [("t-ph", "u-clerk"), ("t-ph", None)]


@pytest.mark.parametrize(("main", "code"), [
    (None, "no_main"),
    ({"version": 2, "file": {"id": "f-moi", "sha256": "\\x" + "ef" * 32}}, "main_changed"),
])
def test_issue_checks_the_approved_main_before_numbering(workflow, hasura, flowable, files, main, code):
    hasura.outgoing.update(status="approved", signer_id="u-director")
    hasura.main = main
    flowable.add_task("t-ph", "vbdi.phatHanh", groups=[CLERK_GROUP], doc=OUT)
    with pytest.raises(WorkflowError) as err:
        run(workflow.complete_task(CLERK, "t-ph", "issue", {}))
    assert (err.value.code, err.value.status) == (code, 409)
    assert not hasura.numbered and not files.calls and not flowable.claims


def test_issue_fails_cleanly_when_files_service_is_down(workflow, hasura, flowable, files):
    hasura.outgoing.update(status="approved", signer_id="u-director")
    flowable.add_task("t-ph", "vbdi.phatHanh", groups=[CLERK_GROUP], doc=OUT)
    files.down = True
    with pytest.raises(WorkflowError) as err:
        run(workflow.complete_task(CLERK, "t-ph", "issue", {}))
    assert err.value.status == 503 and err.value.code == "files_unavailable"
    assert not writes(hasura, "PhatHanh") and flowable.claims == [("t-ph", "u-clerk"), ("t-ph", None)]

    # bấm lại khi svc-files đã lên: dùng lại số và mã đã cấp
    files.down = False
    first_code = hasura.outgoing["verify_code"]
    run(workflow.complete_task(CLERK, "t-ph", "issue", {}))
    assert hasura.outgoing["verify_code"] == first_code and len(writes(hasura, "PhatHanh")) == 1


def test_retry_after_issue_was_recorded_only_finishes_flowable(workflow, hasura, flowable, files):
    hasura.outgoing.update(status="issued", signer_id="u-director")
    hasura.events_with_task.add("t-ph")
    flowable.add_task("t-ph", "vbdi.phatHanh", groups=[CLERK_GROUP], doc=OUT)
    run(workflow.complete_task(CLERK, "t-ph", "issue", {}))
    assert not files.calls and not hasura.writes and flowable.completed == [("t-ph", {"outcome": "issue"})]


def test_issue_needs_signer_approval(workflow, hasura, flowable, files):
    hasura.outgoing["status"] = "in_review"
    flowable.add_task("t-ph", "vbdi.phatHanh", groups=[CLERK_GROUP], doc=OUT)
    with pytest.raises(WorkflowError) as err:
        run(workflow.complete_task(CLERK, "t-ph", "issue", {}))
    assert err.value.code == "wrong_status" and not files.calls


def test_verify_codes_are_ten_base32_characters():
    codes = {new_verify_code() for _ in range(200)}
    assert len(codes) == 200 and all(len(c) == 10 and set(c) <= set(BASE32) for c in codes)


def test_files_client_sends_the_main_and_reads_refusal_codes():
    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append((request.url.path, json.loads(request.content), request.headers.get("x-request-id")))
        status, code = (422, "main_unreadable") if request.url.path == "/internal/main-pdf" else (409, "main_changed")
        return httpx2.Response(status, json={"detail": {"code": code, "message": "?"}})

    def keycloak(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"access_token": "tok", "expires_in": 300})

    async def go():
        token = ServiceToken("http://keycloak:8080", "moc", "svc-workflow", "s",
                             transport=httpx2.MockTransport(keycloak))
        client = FilesClient("http://svc-files:8000", token, transport=httpx2.MockTransport(handler))
        refused = []
        try:
            for call in (lambda: client.main_pdf(DRAFTER, "f-main"), lambda: client.issue(CLERK, OUT, MAIN["sha256"])):
                with pytest.raises(FilesError) as err:
                    await call()
                refused.append((err.value.status, err.value.code))
        finally:
            await client.aclose()
        return refused

    assert run(go()) == [(422, "main_unreadable"), (409, "main_changed")]
    assert seen == [
        ("/internal/main-pdf", {"tenant_id": str(TENANT), "file_id": "f-main", "actor_id": "u-staff-dt"}, "req-1"),
        ("/internal/issue", {"tenant_id": str(TENANT), "document_id": OUT, "actor_id": "u-clerk",
                             "main_sha256": MAIN["sha256"]}, "req-1"),
    ]
