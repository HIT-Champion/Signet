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

"""Văn bản đi: nội dung dự thảo, văn bản chính (PDF), cấp số đi (office.number_outgoing), phát hành và khung nhìn
của cổng xác thực."""

from __future__ import annotations

import hashlib
import pathlib
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from conftest import (ADMIN_SECRET, INSERT_DOC, GraphQLError, Service, SQLError, gql_raw, insert_file, outgoing,
                      received, sql)

NUMBER = """
mutation ($id: uuid!, $code: String!) {
  office_number_outgoing(args: {document_id: $id, verify_code: $code}) {
    id status register_number symbol issued_on verify_code
  }
}"""

ISSUE = """
mutation ($id: uuid!, $sha: bytea!, $public: Boolean!, $file: office_document_files_insert_input!) {
  update_office_documents_by_pk(pk_columns: {id: $id}, _set: {status: "issued", content_sha256: $sha, is_public: $public}) {
    id status
  }
  insert_office_document_files_one(object: $file) { file_id }
}"""

VERIFY = """
query ($where: office_issued_documents_bool_exp!) {
  office_issued_documents(where: $where) {
    verify_code content_sha256 symbol issued_on type_code type_name issuer_name parent_name summary status
  }
}"""

ATTACH = """
mutation ($o: office_document_files_insert_input!) {
  insert_office_document_files_one(object: $o) { file_id role version }
}"""

BODY = "Khoa thông báo lịch họp giao ban tháng 11.\n\nĐề nghị các bộ môn cử đại diện tham dự đầy đủ."


def code(n: int) -> str:
    """Mã tra cứu đúng dạng: 10 ký tự base32."""
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
    raw = uuid.uuid4().int + n
    return "".join(alphabet[(raw >> (5 * i)) & 31] for i in range(10))


def verifier(where: dict) -> list[dict]:
    body = gql_raw(VERIFY, {"where": where}, headers={"X-Hasura-Admin-Secret": ADMIN_SECRET, "X-Hasura-Role": "verifier"})
    assert "errors" not in body, body
    return body["data"]["office_issued_documents"]


def draft(world, n: int, **overrides) -> str:
    doc = world.staff_a1.gql(INSERT_DOC, {"o": outgoing(n, body=BODY, recipients=["Các bộ môn"], **overrides)})
    return doc["insert_office_documents_one"]["id"]


def approve(world, doc_id: str) -> None:
    """Phần svc-workflow làm khi trình và duyệt đủ cấp: người ký, trạng thái."""
    world.service_a.gql(
        """mutation ($id: uuid!, $signer: String!) {
          update_office_documents_by_pk(pk_columns: {id: $id}, _set: {status: "approved", signer_id: $signer}) { id }
        }""",
        {"id": doc_id, "signer": world.director_a.sub},
    )


def as_clerk(world) -> Service:
    return Service(world.clerk_a.sub, "service", world.tenant_a)


def number(world, doc_id: str, n: int = 0) -> dict:
    return as_clerk(world).gql(NUMBER, {"id": doc_id, "code": code(n)})["office_number_outgoing"][0]


def issue(world, doc_id: str, content: bytes, *, public: bool) -> str:
    """Phần svc-workflow làm sau khi svc-files dựng PDF: tệp phát hành, băm, trạng thái issued."""
    file_id = sql(
        f"insert into core.files (tenant_id, object_key, filename, mime_type, size_bytes, sha256, scanned_at, created_by) "
        f"select '{world.tenant_a}', 'tenant/{world.tenant_a}/2026/10/' || gen_random_uuid(), 'van-ban.pdf', "
        f"'application/pdf', {len(content)}, '\\x{hashlib.sha256(content).hexdigest()}', now(), 'svc-files' returning id"
    )[0][0]
    as_clerk(world).gql(ISSUE, {
        "id": doc_id, "sha": "\\x" + hashlib.sha256(content).hexdigest(), "public": public,
        "file": {"document_id": doc_id, "file_id": file_id, "role": "issued", "added_by": world.clerk_a.sub},
    })
    return hashlib.sha256(content).hexdigest()


def test_staff_writes_body_only_while_draft(world):
    doc = draft(world, 9301)
    world.staff_a1.gql("mutation ($id: uuid!, $b: String!) { update_office_documents_by_pk(pk_columns: {id: $id}, "
                       "_set: {body: $b}) { id } }", {"id": doc, "b": BODY + "\n\nTrân trọng."})
    approve(world, doc)
    changed = world.staff_a1.gql(
        "mutation ($id: uuid!) { update_office_documents(where: {id: {_eq: $id}}, _set: {body: \"sửa sau khi duyệt\"}) "
        "{ affected_rows } }", {"id": doc})
    assert changed["update_office_documents"]["affected_rows"] == 0
    assert sql(f"select body like '%Trân trọng.' from office.documents where id = '{doc}'") == [["t"]]


def test_staff_picks_the_letter_language_only_while_draft(world):
    """F2.9 (#398): tiếng Việt mặc định; người soạn chọn tiếng Anh khi soạn, sửa được tới lúc trình; ngôn ngữ khác
    bị chặn; mọi vai trò đọc được (svc-files dựng PDF theo cột này)."""
    vi, en = draft(world, 9321), draft(world, 9322, language="en")
    assert sql(f"select language from office.documents where id in ('{vi}', '{en}') order by language desc") \
        == [["vi"], ["en"]]
    set_language = ("mutation ($id: uuid!, $l: String!) { update_office_documents(where: {id: {_eq: $id}}, "
                    "_set: {language: $l}) { affected_rows } }")
    assert world.staff_a1.gql(set_language, {"id": vi, "l": "en"})["update_office_documents"]["affected_rows"] == 1
    with pytest.raises(GraphQLError, match="documents_language"):
        world.staff_a1.gql(set_language, {"id": vi, "l": "fr"})
    approve(world, en)
    assert world.staff_a1.gql(set_language, {"id": en, "l": "vi"})["update_office_documents"]["affected_rows"] == 0
    read = "query ($id: uuid!) { office_documents_by_pk(id: $id) { language } }"
    assert world.director_a.gql(read, {"id": en})["office_documents_by_pk"] == {"language": "en"}
    assert as_clerk(world).gql(read, {"id": vi})["office_documents_by_pk"] == {"language": "en"}


SET_DUE = ("mutation ($id: uuid!, $d: date) { update_office_documents(where: {id: {_eq: $id}}, _set: {due_on: $d}) "
           "{ affected_rows } }")


def vn_today() -> date:
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()


def due_of(doc_id: str) -> list[list[str]]:
    return sql(f"select coalesce(due_on::text, '-') from office.documents where id = '{doc_id}'")


def make_overdue(doc_id: str) -> None:
    """Dự thảo cũ có hạn đã qua: CSDL chỉ chặn lúc đặt hạn, nên ghi thẳng hạn quá khứ khi tắt trigger."""
    sql("alter table office.documents disable trigger documents_out_due; "
        "update office.documents set due_on = (now() at time zone 'Asia/Ho_Chi_Minh')::date - 3 "
        f"where id = '{doc_id}'; alter table office.documents enable trigger documents_out_due")


def test_drafter_sets_moves_and_clears_the_due_date_until_submission(world):
    today = vn_today()
    later = (today + timedelta(days=5)).isoformat()
    doc = draft(world, 9331, due_on=later)
    assert due_of(doc) == [[later]]
    moved = world.staff_a1.gql(SET_DUE, {"id": doc, "d": today.isoformat()})
    assert moved["update_office_documents"]["affected_rows"] == 1
    assert world.staff_a1.gql(SET_DUE, {"id": doc, "d": None})["update_office_documents"]["affected_rows"] == 1
    assert due_of(doc) == [["-"]]
    # dự thảo của người khác, hoặc đã trình: không đổi được hạn
    assert world.staff_a2.gql(SET_DUE, {"id": doc, "d": later})["update_office_documents"]["affected_rows"] == 0
    approve(world, doc)
    assert world.staff_a1.gql(SET_DUE, {"id": doc, "d": later})["update_office_documents"]["affected_rows"] == 0
    assert due_of(doc) == [["-"]]


@pytest.mark.parametrize("when", ["past", "far"])
def test_due_date_is_not_in_the_past_nor_after_2099(world, when):
    bad = (vn_today() - timedelta(days=1) if when == "past" else date(2100, 1, 1)).isoformat()
    with pytest.raises(GraphQLError, match="documents_out_due"):
        draft(world, 9332, due_on=bad)
    doc = draft(world, 9333)
    with pytest.raises(GraphQLError, match="documents_out_due"):
        world.staff_a1.gql(SET_DUE, {"id": doc, "d": bad})
    with pytest.raises(GraphQLError):                       # ngày không có thật: Hasura chặn ở kiểu date
        world.staff_a1.gql(SET_DUE, {"id": doc, "d": "2026-02-30"})
    assert due_of(doc) == [["-"]]


def test_overdue_draft_still_saves_and_gets_a_number(world):
    """Hạn đã qua không chặn lưu phần khác (giao diện gửi lại đúng hạn cũ), không chặn cấp số: văn bản đi vào sổ lúc
    cấp số, có thể sau hạn."""
    doc = draft(world, 9334)
    make_overdue(doc)
    (past,), = due_of(doc)
    world.staff_a1.gql("mutation ($id: uuid!, $b: String!, $d: date) { update_office_documents_by_pk("
                       "pk_columns: {id: $id}, _set: {body: $b, due_on: $d}) { id } }",
                       {"id": doc, "b": BODY + "\n\nTrân trọng.", "d": past})
    approve(world, doc)
    assert number(world, doc, 9334)["register_number"] > 0
    assert sql(f"select due_on < registered_at::date from office.documents where id = '{doc}'") == [["t"]]


def test_incoming_documents_have_no_body(world):
    with pytest.raises(GraphQLError, match="documents_body_only_out"):
        received(world.clerk_a, {"type_code": "CV", "symbol": "1/X", "issuer_name": "UBND", "issued_on": "2026-10-15",
                                 "summary": "Văn bản đến có nội dung", "body": "không được"})
    with pytest.raises(Exception, match="documents_body_only_out"):
        sql(f"insert into office.documents (tenant_id, direction, status, type_code, symbol, issuer_name, issued_on, "
            f"summary, body, created_by) values ('{world.tenant_a}', 'in', 'received', 'CV', '1/Y', 'UBND', "
            f"'2026-10-15', 'Văn bản đến có nội dung', 'x', 'thu')")


def put_main(user, doc_id: str, file_id: str) -> dict:
    """Lưu, thay văn bản chính như giao diện: chỉ chèn `main`, không gỡ bản cũ."""
    return user.gql(ATTACH, {"o": {"document_id": doc_id, "file_id": file_id, "role": "main"}})[
        "insert_office_document_files_one"]


def files_of(doc_id: str) -> list[list[str]]:
    return sql(f"select file_id, role, version from office.document_files where document_id = '{doc_id}' "
               f"order by version, role")


def set_status(world, doc_id: str, status: str) -> None:
    world.service_a.gql("mutation ($id: uuid!, $s: String!) { update_office_documents_by_pk(pk_columns: {id: $id}, "
                        "_set: {status: $s}) { id } }", {"id": doc_id, "s": status})


def test_replacing_the_main_pdf_keeps_the_old_one_as_draft(world):
    doc = draft(world, 9331)
    first, second, third = (insert_file(world.service_a, world.staff_a1, f"du-thao-{i}.pdf") for i in range(3))
    assert put_main(world.staff_a1, doc, first) == {"file_id": first, "role": "main", "version": 1}
    assert put_main(world.staff_a1, doc, second) == {"file_id": second, "role": "main", "version": 2}
    assert files_of(doc) == [[first, "draft", "1"], [second, "main", "2"]]
    set_status(world, doc, "returned")                   # bị trả lại: thay tiếp được, phiên bản nối tiếp
    assert put_main(world.staff_a1, doc, third)["version"] == 3
    assert files_of(doc) == [[first, "draft", "1"], [second, "draft", "2"], [third, "main", "3"]]


def test_main_must_be_a_pdf(world):
    doc = draft(world, 9332)
    pdf = insert_file(world.service_a, world.staff_a1)
    put_main(world.staff_a1, doc, pdf)
    word = insert_file(world.service_a, world.staff_a1, "du-thao.docx",
                       mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    with pytest.raises(GraphQLError, match="document_files_out_main"):
        put_main(world.staff_a1, doc, word)
    assert files_of(doc) == [[pdf, "main", "1"]]         # bản cũ không bị đổi thành draft
    world.staff_a1.gql(ATTACH, {"o": {"document_id": doc, "file_id": word, "role": "attachment"}})   # tệp kèm thì được


def test_main_is_fixed_once_submitted(world):
    doc = draft(world, 9333)
    pdf, late = insert_file(world.service_a, world.staff_a1), insert_file(world.service_a, world.staff_a1)
    put_main(world.staff_a1, doc, pdf)
    set_status(world, doc, "in_review")
    with pytest.raises(GraphQLError):
        put_main(world.staff_a1, doc, late)
    with pytest.raises(GraphQLError, match="document_files_out_main"):     # cả vai trò service: trigger chặn
        world.service_a.gql(ATTACH, {"o": {"document_id": doc, "file_id": late, "role": "main",
                                           "added_by": world.staff_a1.sub}})
    assert files_of(doc) == [[pdf, "main", "1"]]


def test_staff_cannot_delete_main_or_attach_a_draft(world):
    doc = draft(world, 9334)
    pdf, extra = insert_file(world.service_a, world.staff_a1), insert_file(world.service_a, world.staff_a1)
    put_main(world.staff_a1, doc, pdf)
    world.staff_a1.gql(ATTACH, {"o": {"document_id": doc, "file_id": extra, "role": "attachment"}})
    gone = world.staff_a1.gql("mutation ($d: uuid!) { delete_office_document_files(where: {document_id: {_eq: $d}}) "
                              "{ affected_rows } }", {"d": doc})
    assert gone["delete_office_document_files"]["affected_rows"] == 1        # chỉ tệp kèm
    assert files_of(doc) == [[pdf, "main", "1"]]
    with pytest.raises(GraphQLError, match="check constraint|permission"):
        world.staff_a1.gql(ATTACH, {"o": {"document_id": doc, "file_id": extra, "role": "draft"}})


MAIN_PDF_MIGRATION = (pathlib.Path(__file__).resolve().parents[2]
                      / "db/migrations/default/1792281605900_outgoing_main_pdf/up.sql")


def test_migration_turns_old_drafts_of_editable_documents_into_attachments(world):
    """Trước đây `draft` là tệp người soạn tự gắn: migration đổi thành `attachment`, trừ văn bản đã trình."""
    editable, submitted = draft(world, 9335), draft(world, 9336)
    set_status(world, submitted, "in_review")
    old = {doc: insert_file(world.service_a, world.staff_a1, "du-thao.pdf") for doc in (editable, submitted)}
    for doc, file_id in old.items():
        sql(f"insert into office.document_files (tenant_id, document_id, file_id, role, added_by) "
            f"select tenant_id, id, '{file_id}', 'draft', 'kiem-thu' from office.documents where id = '{doc}'")
    # chạy đúng câu UPDATE của migration, giới hạn vào hai văn bản của test để không đụng dữ liệu test khác
    update = MAIN_PDF_MIGRATION.read_text().split("update office.document_files f", 1)[1].split(";", 1)[0]
    sql(f"update office.document_files f{update} and f.document_id in ('{editable}', '{submitted}')")
    assert files_of(editable) == [[old[editable], "attachment", "1"]]
    assert files_of(submitted) == [[old[submitted], "draft", "1"]]


def test_numbers_are_consecutive_and_symbols_follow_decree_30(world):
    notice, letter = draft(world, 9302), draft(world, 9303, type_code="CV", summary="V/v cử cán bộ dự tập huấn")
    for d in (notice, letter):
        approve(world, d)
    first, second = number(world, notice, 1), number(world, letter, 2)

    assert second["register_number"] == first["register_number"] + 1
    today = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()
    assert first["issued_on"] == today and first["status"] == "approved"
    # văn bản có tên loại: số/tên loại-đơn vị; công văn: số/đơn vị-phòng soạn thảo; số < 10 có số 0 ở trước
    n1, n2 = first["register_number"], second["register_number"]
    assert first["symbol"] == f"{n1:02d}/TB-A{world.tag}"
    assert second["symbol"] == f"{n2:02d}/A{world.tag}-ĐT"

    events = sql(f"select kind, actor_id, data->>'symbol' from office.document_events where document_id = '{notice}'")
    assert events == [["office.document.numbered", world.clerk_a.sub, first["symbol"]]]
    registers = sql(f"select direction, last_number from office.registers where tenant_id = '{world.tenant_a}' "
                    f"and direction = 'out'")
    assert registers == [["out", str(n2)]]


def test_numbering_twice_keeps_the_first_number_and_code(world):
    doc = draft(world, 9304)
    approve(world, doc)
    first, again = number(world, doc, 3), number(world, doc, 4)
    assert (again["register_number"], again["symbol"], again["verify_code"]) == \
           (first["register_number"], first["symbol"], first["verify_code"])
    assert sql(f"select count(*) from office.document_events where document_id = '{doc}'") == [["1"]]


def test_parallel_numbering_gets_distinct_consecutive_numbers(world):
    docs = [draft(world, 9310 + i) for i in range(8)]
    for d in docs:
        approve(world, d)
    with ThreadPoolExecutor(max_workers=8) as pool:
        numbers = sorted(r["register_number"] for r in pool.map(lambda p: number(world, p[1], p[0]), enumerate(docs)))
    assert numbers == list(range(numbers[0], numbers[0] + 8))


def test_only_approved_outgoing_documents_get_a_number(world):
    doc = draft(world, 9305)
    with pytest.raises(GraphQLError, match="chưa được cấp số"):
        number(world, doc)
    incoming = received(world.clerk_a, {"type_code": "CV", "symbol": f"9/UBND{world.tag}", "issuer_name": "UBND",
                                        "issued_on": "2026-10-15", "summary": "Văn bản đến không cấp số đi"})
    with pytest.raises(GraphQLError, match="chỉ văn bản đi"):
        number(world, incoming["id"])


def test_other_tenant_cannot_number(world):
    doc = draft(world, 9306)
    approve(world, doc)
    with pytest.raises(GraphQLError, match="không có văn bản"):
        world.service_b.gql(NUMBER, {"id": doc, "code": code(5)})
    assert sql(f"select register_number is null from office.documents where id = '{doc}'") == [["t"]]


@pytest.mark.parametrize("who", ["clerk_a", "director_a", "staff_a1"])
def test_users_cannot_number_directly(world, who):
    body = getattr(world, who).raw(NUMBER, {"id": str(uuid.uuid4()), "code": code(6)})
    assert "errors" in body and "office_number_outgoing" in body["errors"][0]["message"]


def test_issued_document_must_carry_hash_and_number(world):
    doc = draft(world, 9307)
    approve(world, doc)
    with pytest.raises(GraphQLError, match="documents_out_issued_complete"):
        world.service_a.gql('mutation ($id: uuid!) { update_office_documents_by_pk(pk_columns: {id: $id}, '
                            '_set: {status: "issued"}) { id } }', {"id": doc})


def test_verifier_finds_one_issued_document_by_code_or_hash(world):
    doc = draft(world, 9308, summary="Thông báo tuyển sinh thạc sĩ đợt 2 năm 2026")
    approve(world, doc)
    numbered = number(world, doc, 7)
    # đã có số, mã nhưng chưa phát hành: cổng xác thực chưa thấy
    assert verifier({"verify_code": {"_eq": numbered["verify_code"]}}) == []

    sha = issue(world, doc, f"PDF thử {world.tag}".encode(), public=False)
    by_code = verifier({"verify_code": {"_eq": numbered["verify_code"]}})
    by_hash = verifier({"content_sha256": {"_eq": "\\x" + sha}})
    assert by_code == by_hash and len(by_code) == 1
    found = by_code[0]
    assert found["symbol"] == numbered["symbol"] and found["status"] == "issued"
    assert found["issuer_name"] == "Đơn vị thử A" and found["type_name"] == "Thông báo"
    assert found["content_sha256"] == "\\x" + sha
    assert found["summary"] is None, "trích yếu chỉ hiện khi văn bản được đánh dấu công khai"

    world.service_a.gql('mutation ($id: uuid!) { update_office_documents_by_pk(pk_columns: {id: $id}, '
                        '_set: {is_public: true}) { id } }', {"id": doc})
    assert verifier({"verify_code": {"_eq": numbered["verify_code"]}})[0]["summary"].startswith("Thông báo tuyển sinh")


def test_verifier_cannot_list_or_read_anything_else(world):
    assert len(verifier({})) <= 1
    body = gql_raw("{ office_documents { id } }", headers={"X-Hasura-Admin-Secret": ADMIN_SECRET,
                                                           "X-Hasura-Role": "verifier"})
    assert "errors" in body


@pytest.mark.parametrize("who", ["clerk_a", "director_a", "staff_a1", "admin_a"])
def test_users_do_not_see_the_verification_view(world, who):
    body = getattr(world, who).raw("{ office_issued_documents { verify_code } }")
    assert "errors" in body and "office_issued_documents" in body["errors"][0]["message"]


def test_tenant_admin_edits_letterhead_but_no_one_else_does(world):
    update = """mutation ($id: uuid!) { update_core_tenants_by_pk(pk_columns: {id: $id},
                _set: {parent_name: "Trường Đại học Thử", place_name: "Hà Nội", head_title: "Trưởng khoa"}) { id } }"""
    world.admin_a.gql(update, {"id": world.tenant_a})
    row = world.staff_a1.gql("query ($id: uuid!) { core_tenants_by_pk(id: $id) { parent_name place_name head_title } }",
                             {"id": world.tenant_a})["core_tenants_by_pk"]
    assert row == {"parent_name": "Trường Đại học Thử", "place_name": "Hà Nội", "head_title": "Trưởng khoa"}
    for user in (world.clerk_a, world.director_a):
        assert "errors" in user.raw(update, {"id": world.tenant_a}), user.role
    assert world.admin_a.gql(update, {"id": world.tenant_b})["update_core_tenants_by_pk"] is None


def test_short_name_reads_like_name_and_only_the_operator_sets_it(world):
    # #466: tên ngắn cho chỗ hẹp của giao diện — mọi vai trò của đơn vị đọc được như name; quản trị đơn vị không sửa
    # được (người vận hành đặt bằng `moc tenant create --short-name`); chuỗi trắng bị CSDL từ chối
    sql(f"update core.tenants set short_name = 'ĐV Thử' where id = '{world.tenant_a}'")
    try:
        query = "query ($id: uuid!) { core_tenants_by_pk(id: $id) { name short_name } }"
        for user in (world.staff_a1, world.clerk_a, world.director_a, world.admin_a):
            assert user.gql(query, {"id": world.tenant_a})["core_tenants_by_pk"]["short_name"] == "ĐV Thử", user.role
        assert world.staff_a1.gql(query, {"id": world.tenant_b})["core_tenants_by_pk"] is None
        update = """mutation ($id: uuid!) { update_core_tenants_by_pk(pk_columns: {id: $id},
                    _set: {short_name: "Khác"}) { id } }"""
        assert "errors" in world.admin_a.raw(update, {"id": world.tenant_a})
        with pytest.raises(SQLError):
            sql(f"update core.tenants set short_name = '  ' where id = '{world.tenant_a}'")
    finally:
        sql(f"update core.tenants set short_name = null where id = '{world.tenant_a}'")
