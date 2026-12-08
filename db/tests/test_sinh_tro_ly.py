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
"""Nháp hội thoại và danh sách bảng đã tạo của trợ lý tạo ứng dụng (#661, migration 1792281605100_sinh_tro_ly).

Gọi bằng vai của người dùng như PostgREST (as_user): chỉ tenant_admin có EXECUTE; mỗi hàm chỉ thấy nháp của đúng
(đơn vị, người) trong token; bảng nháp ở sinh_khung, người dùng không đụng thẳng được.
"""

from __future__ import annotations

import json
import uuid

import pytest

from conftest import SQLError, User, sql
from test_sinh import as_user
from test_sinh_tao import spec, tao

LICH = [{"vai": "nguoi", "noi_dung": "Phòng CTSV cần quản lý mượn phòng"}, {"vai": "tro_ly", "noi_dung": "Ai nhập?"}]


def q(v) -> str:
    if v is None:
        return "null"
    return "$j$" + (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)) + "$j$"


def call(user: User, fn: str, **args) -> dict:
    named = ", ".join(f"{k} => {q(v)}" for k, v in args.items())
    return json.loads(as_user(user, f"select sinh_tao.{fn}({named})"))


def admin(tenant: str) -> User:
    """Quản trị đơn vị mới cho mỗi test: hạn mức 20 nháp tính theo người."""
    return User(f"qt-nhap-{uuid.uuid4().hex[:8]}", "tenant_admin", tenant)


def codes(out: dict) -> list[tuple[str, str]]:
    return [(e["duong"], e["ma"]) for e in out["loi"]]


def test_save_list_read_update_delete_own_draft(world):
    me = admin(world.tenant_a)
    saved = call(me, "nhap_luu", tieu_de="Mượn\n   phòng", lich_su=LICH)
    assert saved["ok"] is True and saved["loi"] == [], saved
    [row] = call(me, "nhap_ds")["nhap"]
    assert row["id"] == saved["id"] and row["tieu_de"] == "Mượn phòng" and row["bang"] is None   # gộp về một dòng
    again = call(me, "nhap_luu", id=saved["id"], tieu_de="Mượn phòng", lich_su=LICH,
                 dac_ta=spec("muon_phong_x"), bang="muon_phong_x")
    assert again == {"ok": True, "id": saved["id"], "loi": []}
    read = call(me, "nhap_doc", id=saved["id"])["nhap"]
    assert read["lich_su"] == LICH and read["dac_ta"]["bang"] == "muon_phong_x" and read["bang"] == "muon_phong_x"
    assert call(me, "nhap_xoa", id=saved["id"]) == {"ok": True, "loi": []}
    assert codes(call(me, "nhap_doc", id=saved["id"])) == [("id", "khong_co")]
    assert codes(call(me, "nhap_xoa", id=saved["id"])) == [("id", "khong_co")]
    assert call(me, "nhap_ds")["nhap"] == []


def test_newest_draft_first(world):
    me = admin(world.tenant_a)
    first = call(me, "nhap_luu", tieu_de="Một", lich_su=LICH)["id"]
    second = call(me, "nhap_luu", tieu_de="Hai", lich_su=LICH)["id"]
    assert [d["id"] for d in call(me, "nhap_ds")["nhap"]] == [second, first]


def test_other_people_and_units_never_see_a_draft(world):
    me = admin(world.tenant_a)
    mine = call(me, "nhap_luu", tieu_de="Của tôi", lich_su=LICH)["id"]
    for other in (admin(world.tenant_a), admin(world.tenant_b)):          # cùng đơn vị người khác, đơn vị khác
        assert call(other, "nhap_ds")["nhap"] == []
        assert codes(call(other, "nhap_doc", id=mine)) == [("id", "khong_co")]
        assert codes(call(other, "nhap_xoa", id=mine)) == [("id", "khong_co")]
        assert codes(call(other, "nhap_luu", id=mine, tieu_de="Ghi đè", lich_su=LICH)) == [("id", "khong_co")]
    assert call(me, "nhap_doc", id=mine)["nhap"]["tieu_de"] == "Của tôi"


@pytest.mark.parametrize(("args", "want"), [
    ({"lich_su": []}, ("lich_su", "kieu_sai")),
    ({"lich_su": LICH * 20 + LICH[:1]}, ("lich_su", "kieu_sai")),                 # 41 lượt
    ({"lich_su": None}, ("lich_su", "kieu_sai")),
    ({"lich_su": ["chữ"]}, ("lich_su[0]", "kieu_sai")),
    ({"lich_su": [{"vai": "khac", "noi_dung": "x"}]}, ("lich_su[0]", "kieu_sai")),
    ({"lich_su": [{"vai": "nguoi", "noi_dung": "x", "them": 1}]}, ("lich_su[0]", "kieu_sai")),
    ({"lich_su": [{"vai": "nguoi", "noi_dung": ""}]}, ("lich_su[0].noi_dung", "thieu")),
    ({"lich_su": [{"vai": "nguoi", "noi_dung": "x" * 4001}]}, ("lich_su[0].noi_dung", "qua_dai")),
    ({"tieu_de": ""}, ("tieu_de", "thieu")),
    ({"tieu_de": "x" * 121}, ("tieu_de", "qua_dai")),
    ({"dac_ta": [1]}, ("dac_ta", "kieu_sai")),
    ({"dac_ta": {"gioi_thieu": "x" * 80_001}}, ("dac_ta", "qua_dai")),
    ({"bang": "Muon Phong"}, ("bang", "ten_sai")),
])
def test_bad_drafts_are_refused_with_a_path(world, args, want):
    me = admin(world.tenant_a)
    out = call(me, "nhap_luu", **{"tieu_de": "Nháp", "lich_su": LICH, **args})
    assert out["ok"] is False and want in codes(out), out
    assert call(me, "nhap_ds")["nhap"] == []


def test_twenty_drafts_per_person(world):
    me = admin(world.tenant_a)
    ids = [call(me, "nhap_luu", tieu_de=f"Nháp {i}", lich_su=LICH)["id"] for i in range(20)]
    assert codes(call(me, "nhap_luu", tieu_de="Thêm", lich_su=LICH)) == [("", "qua_han_muc")]
    assert call(me, "nhap_luu", id=ids[0], tieu_de="Sửa vẫn được", lich_su=LICH)["ok"] is True
    assert call(admin(world.tenant_a), "nhap_luu", tieu_de="Người khác", lich_su=LICH)["ok"] is True


@pytest.mark.parametrize("statement", [
    "select sinh_tao.nhap_ds()",
    "select sinh_tao.nhap_doc(gen_random_uuid())",
    "select sinh_tao.nhap_xoa(gen_random_uuid())",
    "select sinh_tao.nhap_luu(tieu_de => 'x', lich_su => '[]')",
    "select sinh_tao.da_tao()",
])
def test_other_roles_cannot_call(world, statement):
    with pytest.raises(SQLError, match="permission denied"):
        as_user(world.staff_a1, statement)


@pytest.mark.parametrize("statement", [
    "select count(*) from sinh_khung.tro_ly_nhap",
    "delete from sinh_khung.tro_ly_nhap",
])
def test_tenant_admin_cannot_touch_the_table(world, statement):
    with pytest.raises(SQLError, match="permission denied"):
        as_user(world.admin_a, statement)


def test_functions_run_as_studio_and_only_admins_execute():
    rows = sql("select p.proname, p.proowner::regrole, p.prosecdef, has_function_privilege('staff', p.oid, 'execute'),"
               " has_function_privilege('tenant_admin', p.oid, 'execute') from pg_proc p"
               " where p.pronamespace = 'sinh_tao'::regnamespace and p.proname in"
               " ('nhap_luu', 'nhap_ds', 'nhap_doc', 'nhap_xoa', 'da_tao') order by p.proname")
    assert rows == [[n, "moc_studio", "t", "f", "t"] for n in ("da_tao", "nhap_doc", "nhap_ds", "nhap_luu", "nhap_xoa")]


@pytest.fixture
def bat():
    sql("update sinh_khung.tao_cai_dat set bat = true, toi_da_moi_ngay = 50")
    yield
    sql("update sinh_khung.tao_cai_dat set bat = false, toi_da_moi_ngay = 3")


def test_da_tao_lists_only_existing_tables_of_the_unit(world, bat):
    bang = f"tl_{uuid.uuid4().hex[:8]}"
    assert tao(world.admin_a, spec(bang), thu=False)["ok"] is True
    gone = f"tl_{uuid.uuid4().hex[:8]}"           # có trong sổ nhưng bảng không còn
    sql(f"insert into sinh_khung.tao_lan (tenant_id, nguoi, bang, mo_ta, dac_ta)"
        f" values ('{world.tenant_a}', 'x', '{gone}', '', '{{}}')")
    out = call(world.admin_a, "da_tao")
    assert out["ok"] is True
    mine = {b["bang"]: b for b in out["bang"]}
    assert mine[bang]["nhan"] == "Mượn phòng" and mine[bang]["gioi_thieu"] == "Sinh viên đăng ký mượn phòng"
    assert gone not in mine
    assert bang not in {b["bang"] for b in call(admin(world.tenant_b), "da_tao")["bang"]}
