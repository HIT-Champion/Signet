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


"""Văn bản đi: kiểm PDF văn bản chính, phát hành bản dẫn xuất từ nó (API nội bộ), cổng xác thực."""

from __future__ import annotations

import hashlib
import io
import uuid

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject

from conftest import TENANT_A, pages_pdf
from svc_files.render import display_code

OTHER_TENANT = uuid.UUID("6f1c0d2e-0000-4000-8000-00000000000b")
SOURCE = pages_pdf(("Noi dung van ban chinh",), ("Trang hai",))


def locked(user: str) -> bytes:
    """SOURCE có mật khẩu; user rỗng: chỉ có mật khẩu chủ, ai cũng mở được."""
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(SOURCE)))
    writer.encrypt(user_password=user, owner_password="chu")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def signed_pdf() -> bytes:
    """SOURCE có một trường chữ ký đã điền (/FT /Sig có /V)."""
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(SOURCE)))
    value = writer._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Sig")}))
    field = writer._add_object(DictionaryObject({NameObject("/FT"): NameObject("/Sig"),
                                                 NameObject("/T"): TextStringObject("ky"), NameObject("/V"): value}))
    writer._root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject([field])})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def texts(pdf: bytes) -> list[str]:
    return [page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages]


def svc(make_token) -> dict:
    return {"Authorization": f"Bearer {make_token(azp='svc-workflow', tenant=None)}"}


# --- kiểm PDF văn bản chính lúc trình ---------------------------------------------------------------------


def check(client, make_token, file_id, tenant=TENANT_A):
    return client.post("/internal/main-pdf", headers=svc(make_token),
                       json={"tenant_id": str(tenant), "file_id": str(file_id), "actor_id": "u-chuyen-vien"})


@pytest.mark.parametrize(("data", "status", "code"), [
    (SOURCE, 200, None), (locked(""), 422, "main_unreadable"), (locked("bi-mat"), 422, "main_unreadable"),
    (b"%PDF-1.4 hong", 422, "main_unreadable"), (pages_pdf(), 422, "main_unreadable"),
    (signed_pdf(), 422, "main_signed"),
])
def test_main_pdf_must_open_unencrypted_unsigned_with_pages(client, hasura, store, make_token, data, status, code):
    doc = hasura.add_letter(TENANT_A, status="draft", symbol=None, verify_code=None)
    sha = hasura.add_main(store, doc, data)
    file_id = hasura.letters[doc]["files"][0]["file_id"]
    r = check(client, make_token, file_id)
    assert r.status_code == status
    if status == 200:
        assert r.json() == {"file_id": file_id, "pages": 2, "sha256": sha}
    else:
        assert r.json()["detail"]["code"] == code


def test_main_pdf_check_is_internal(client, hasura, store, make_token):
    doc = hasura.add_letter(TENANT_A, status="draft")
    hasura.add_main(store, doc, SOURCE)
    file_id = hasura.letters[doc]["files"][0]["file_id"]
    assert check(client, make_token, file_id, OTHER_TENANT).status_code == 404
    r = client.post("/internal/main-pdf", headers={"Authorization": f"Bearer {make_token(azp='app-office')}"},
                    json={"tenant_id": str(TENANT_A), "file_id": file_id, "actor_id": "u-chuyen-vien"})
    assert r.status_code == 403
    assert "/internal/main-pdf" not in client.get("/openapi.json").json()["paths"]


# --- phát hành: API nội bộ của svc-workflow ------------------------------------------------------------


def issue(client, token, doc_id, main_sha256, tenant=TENANT_A):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.post("/internal/issue", headers=headers, json={
        "tenant_id": str(tenant), "document_id": doc_id, "actor_id": "u-van-thu", "main_sha256": main_sha256})


def test_issue_requires_the_workflow_service_token(client, hasura, store, make_token):
    doc = hasura.add_letter(TENANT_A)
    sha = hasura.add_main(store, doc, SOURCE)
    assert issue(client, None, doc, sha).status_code == 401
    r = issue(client, make_token(azp="app-office"), doc, sha)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_a_service"
    assert len(hasura.files) == 1 and len(store.objects) == 1


def test_issue_derives_the_stamped_copy_from_the_approved_main(client, hasura, store, scanner, make_token):
    doc = hasura.add_letter(TENANT_A)
    sha = hasura.add_main(store, doc, SOURCE, version=3)
    main_id = hasura.letters[doc]["files"][0]["file_id"]
    r = issue(client, make_token(azp="svc-workflow", tenant=None), doc, sha)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["source"] == {"file_id": main_id, "version": 3, "sha256": sha}
    stored = store.objects[hasura.files[uuid.UUID(out["file_id"])]["object_key"]]
    assert out["sha256"] == hashlib.sha256(stored["data"]).hexdigest() == stored["sha256"]
    assert stored["content_type"] == "application/pdf" and scanner.scanned == stored["data"]
    row = hasura.files[uuid.UUID(out["file_id"])]
    assert row["filename"] == "05-TB-CNTT.pdf" and row["tenant_id"] == TENANT_A and row["created_by"] == "u-van-thu"
    # trang nguồn giữ nguyên từng byte nội dung, cuối thêm một trang xác thực có băm của bản chính
    issued, source = PdfReader(io.BytesIO(stored["data"])).pages, PdfReader(io.BytesIO(SOURCE)).pages
    assert len(issued) == len(source) + 1
    assert [p.get_contents().get_data() for p in issued[:-1]] == [p.get_contents().get_data() for p in source]
    last = texts(stored["data"])[-1]
    assert "05/TB-CNTT" in last and "19/10/2026" in last and display_code("ABCDE23456") in last
    assert sha in last.replace("\n", "")
    assert "Phạm Minh Đức" in last
    assert store.objects[f"tenant/{TENANT_A}/2026/10/{main_id}"]["data"] == SOURCE     # bản chính không đổi


def test_issue_needs_the_approved_main(client, hasura, store, make_token):
    token = make_token(azp="svc-workflow", tenant=None)
    doc = hasura.add_letter(TENANT_A)
    r = issue(client, token, doc, "ab" * 32)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "no_main"
    hasura.add_main(store, doc, SOURCE, version=2)       # người soạn thay bản chính sau khi duyệt (lẽ ra CSDL chặn)
    r = issue(client, token, doc, "ab" * 32)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "main_changed"
    assert len(hasura.files) == 1 and len(store.objects) == 1


def test_issue_hashes_the_bytes_read_from_storage(client, hasura, store, make_token):
    doc = hasura.add_letter(TENANT_A)
    sha = hasura.add_main(store, doc, SOURCE)
    main_id = hasura.letters[doc]["files"][0]["file_id"]
    store.objects[f"tenant/{TENANT_A}/2026/10/{main_id}"]["data"] = pages_pdf(("Ban khac",))   # kho bị thay
    r = issue(client, make_token(azp="svc-workflow", tenant=None), doc, sha)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "main_changed"
    assert len(hasura.files) == 1


def test_issue_refuses_an_unreadable_main(client, hasura, store, make_token):
    doc = hasura.add_letter(TENANT_A)
    sha = hasura.add_main(store, doc, locked("bi-mat"))
    r = issue(client, make_token(azp="svc-workflow", tenant=None), doc, sha)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "main_unreadable"
    assert len(hasura.files) == 1


@pytest.mark.parametrize(("cols", "tenant", "status"), [
    ({"status": "in_review", "symbol": None, "verify_code": None}, TENANT_A, 409),
    ({}, OTHER_TENANT, 404),
])
def test_issue_refuses_unnumbered_or_foreign_documents(client, hasura, store, make_token, cols, tenant, status):
    doc = hasura.add_letter(TENANT_A, **cols)
    sha = hasura.add_main(store, doc, SOURCE)
    assert issue(client, make_token(azp="svc-workflow", tenant=None), doc, sha, tenant).status_code == status
    assert len(hasura.files) == 1


def test_issue_stores_nothing_when_scanner_is_down(client, hasura, store, scanner, make_token):
    scanner.down = True
    doc = hasura.add_letter(TENANT_A)
    sha = hasura.add_main(store, doc, SOURCE)
    r = issue(client, make_token(azp="svc-workflow", tenant=None), doc, sha)
    assert r.status_code == 503 and len(store.objects) == 1 and len(hasura.files) == 1


def test_issue_is_not_part_of_the_public_api(client):
    assert "/internal/issue" not in client.get("/openapi.json").json()["paths"]


def test_form_preview_is_gone(client, hasura, make_token):
    doc = hasura.add_letter(TENANT_A, status="draft", symbol=None, verify_code=None)
    r = client.get(f"/api/documents/{doc}/preview", headers={"Authorization": f"Bearer {make_token()}"})
    assert r.status_code == 404
    assert not any("preview" in path for path in client.get("/openapi.json").json()["paths"])


# --- cổng xác thực ------------------------------------------------------------------------------------------


@pytest.fixture
def issued(hasura):
    return hasura.add_letter(TENANT_A, status="issued", content_sha256="cd" * 32, is_public=False)


@pytest.mark.parametrize("code", ["ABCDE23456", "abcde-23456", "ABCDE 23456"])
def test_verify_by_code_needs_no_login(client, issued, code):
    r = client.get(f"/api/verify/{code}")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["result"] == "valid"
    assert body["document"] == {
        "symbol": "05/TB-CNTT", "issued_on": "2026-10-19", "type_name": "Thông báo",
        "issuer_name": "Khoa Công nghệ thông tin", "parent_name": "Trường Đại học Thử", "summary": None,
        "sha256": "cd" * 32, "verify_code": "ABCDE23456", "status": "issued", "signature": None,
    }


def test_valid_answer_is_json_ld_about_the_qr_url(client, issued):
    body = client.get("/api/verify/abcde-23456").json()
    assert body["@id"] == "https://moc.example/xac-thuc/ABCDE23456"     # đúng URL in trong mã QR
    assert body["@type"] == "schema:DigitalDocument" and body["@context"]["document"] == "@nest"
    # trường mới của văn bản phải ánh xạ trong @context, hoặc được ghi là cố ý bỏ qua
    assert set(body["document"]) - {"parent_name", "signature"} <= set(body["@context"])


def test_public_documents_show_their_summary(client, hasura, issued):
    hasura.letters[issued]["is_public"] = True
    assert client.get("/api/verify/ABCDE23456").json()["document"]["summary"] == "Về việc họp giao ban tháng 11"


@pytest.mark.parametrize("code", ["ZZZZZ22222", "ABC", "x" * 40])
def test_unknown_or_malformed_codes_are_not_found(client, issued, code):
    assert client.get(f"/api/verify/{code}").json() == {"result": "not_found", "document": None}


def test_unissued_documents_cannot_be_verified(client, hasura):
    hasura.add_letter(TENANT_A, status="approved", content_sha256="ef" * 32)
    assert client.get("/api/verify/ABCDE23456").json()["result"] == "not_found"


def test_verify_by_hash(client, issued):
    assert client.get("/api/verify", params={"sha256": "CD" * 32}).json()["result"] == "valid"
    assert client.get("/api/verify", params={"sha256": "00" * 32}).json()["result"] == "not_found"
    assert client.get("/api/verify", params={"sha256": "xyz"}).status_code == 422


def test_verify_reports_database_down(client, hasura, issued):
    hasura.down = True
    assert client.get("/api/verify/ABCDE23456").status_code == 503
