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
"""Sửa, gỡ ứng dụng đã tạo từ đặc tả (#662, migration 1792281605300_sinh_sua).

sinh_tao.dac_ta, sua, xoa gọi bằng vai của người dùng như PostgREST: chỉ quản trị của đơn vị đã tạo bảng; thay đổi
an toàn thì được, thay đổi làm mất hay sai dữ liệu thì khong_sua_duoc; mỗi lệnh DDL vào sổ kiểm toán.
"""

from __future__ import annotations

import copy
import json

import pytest

from conftest import SQLError, User, sql
from test_sinh import as_user
from test_sinh_luat import admin_b, comment, spec_luat
from test_sinh_tao import bat, fresh, spec, tao  # noqa: F401  (bat: bật công tắc cho mỗi test)


def call(user: User, statement: str) -> dict:
    return json.loads(as_user(user, statement))


def sua(user: User, bang: str, dac_ta: dict, *, thu: bool) -> dict:
    body = json.dumps(dac_ta, ensure_ascii=False)
    return call(user, f"select sinh_tao.sua('{bang}', $j${body}$j$::jsonb, 'Sửa theo góp ý', {str(thu).lower()})")


def xoa(user: User, bang: str, xac_nhan: str) -> dict:
    return call(user, f"select sinh_tao.xoa('{bang}', $x${xac_nhan}$x$)")


def codes(out: dict) -> list[tuple[str, str]]:
    return [(e["duong"], e["ma"]) for e in out["loi"]]


def labels(bang: str, cot: str) -> list[str]:
    return [r[0] for r in sql(f"select enumlabel from pg_enum where enumtypid = 'sinh.{bang}_{cot}'::regtype"
                              " order by enumsortorder")]


def created(user: User, dac_ta: dict) -> str:
    out = tao(user, dac_ta, thu=False)
    assert out["ok"] is True, out
    return dac_ta["bang"]


ROW = "(phong, ma_phieu, so_nguoi, ngay_muon) values ('Hội trường', 'P1', 30, '2026-12-05')"


def test_read_spec_only_for_the_creating_tenant(world):
    bang = created(world.admin_a, spec(fresh()))
    out = call(world.admin_a, f"select sinh_tao.dac_ta('{bang}')")
    assert out["ok"] is True and out["dac_ta"] == spec(bang)
    assert codes(call(admin_b(world), f"select sinh_tao.dac_ta('{bang}')")) == [("bang", "khong_co")]
    assert codes(call(world.admin_a, "select sinh_tao.dac_ta('bao_cao')")) == [("bang", "khong_co")]
    for statement in (f"select sinh_tao.dac_ta('{bang}')", f"select sinh_tao.xoa('{bang}', 'x')",
                      f"select sinh_tao.sua('{bang}', '{{}}'::jsonb)"):
        with pytest.raises(SQLError, match="permission denied"):
            as_user(world.staff_a1, statement)
    other = admin_b(world)
    assert codes(sua(other, bang, spec(bang), thu=True)) == [("bang", "khong_co")]
    assert codes(xoa(other, bang, "Mượn phòng")) == [("bang", "khong_co")]


def test_edit_preview_then_apply(world):
    bang = created(world.admin_a, spec(fresh()))
    as_user(world.staff_a1, f"insert into sinh.{bang} {ROW}")
    as_user(world.staff_a1, f"insert into sinh.bao_cao (ten, bang, nhom) values ('Tự thêm', '{bang}', 'phong')")
    s = spec(bang)
    s["nhan"]["vi"] = "Mượn phòng học"
    s["cot"][0]["lua_chon"] = ["Sân", "A1-305", "Hội trường", "Phòng họp"]
    s["cot"][1]["do_dai_toi_da"] = 40
    s["cot"][2].update(nhan={"vi": "Số người dự"}, toi_da=200)
    s["cot"][3]["bat_buoc"] = False
    s["cot"].insert(1, {"ten": "ghi_chu", "nhan": {"vi": "Ghi chú"}, "kieu": "chu_ngan", "bat_buoc": True,
                        "mac_dinh": "Không"})
    s["bao_cao"] = [{"ten": "Theo ngày", "nhom": "ngay_muon"}]
    before = sql(f"select (select count(*) from core.audit_log), (select count(*) from sinh_khung.tao_lan"
                 f" where bang = '{bang}')")
    preview = sua(world.admin_a, bang, s, thu=True)
    assert preview["ok"] is True, preview
    assert preview["thao_tac"] == [
        f"Thêm lựa chọn «Sân» cho sinh.{bang}.phong", f"Thêm lựa chọn «Phòng họp» cho sinh.{bang}.phong",
        f"Thêm cột sinh.{bang}.ghi_chu", f"Nới độ dài sinh.{bang}.ma_phieu lên 40 ký tự",
        f"Đổi luật so_nguoi_gioi_han của sinh.{bang}",
        f"Đổi nhãn, gợi ý, luật hiện trên trang của sinh.{bang}.so_nguoi",
        f"Bỏ bắt buộc sinh.{bang}.ngay_muon", "Thay báo cáo của đơn vị (1)", f"Đổi tên, giới thiệu của sinh.{bang}"]
    # cột mới luôn ở cuối bảng, như PostgREST sẽ trả
    assert list(preview["xem_truoc"]["properties"]) \
        == ["id", "phong", "ma_phieu", "so_nguoi", "ngay_muon", "muc_dich", "da_duyet", "ghi_chu"]
    assert preview["xem_truoc"]["required"] == ["id", "phong", "so_nguoi", "da_duyet", "ghi_chu"]
    assert preview["xem_truoc"]["properties"]["phong"]["enum"] == ["Sân", "A1-305", "Hội trường", "Phòng họp"]
    # xem trước chạy thật (kể cả ALTER TYPE … ADD VALUE) rồi hủy
    assert labels(bang, "phong") == ["A1-305", "Hội trường"]
    assert sql(f"select count(*) from pg_attribute where attrelid = 'sinh.{bang}'::regclass and attname = 'ghi_chu'") \
        == [["0"]]
    assert sql(f"select (select count(*) from core.audit_log), (select count(*) from sinh_khung.tao_lan"
               f" where bang = '{bang}')") == before

    assert sua(world.admin_a, bang, s, thu=False)["ok"] is True
    sql("select sinh_khung.kiem_tat_ca()")
    assert labels(bang, "phong") == ["Sân", "A1-305", "Hội trường", "Phòng họp"]
    assert as_user(world.staff_a1, f"select ghi_chu from sinh.{bang}") == "Không"
    assert sql(f"select format_type(atttypid, atttypmod), attnotnull from pg_attribute where attrelid ="
               f" 'sinh.{bang}'::regclass and attname in ('ma_phieu', 'ngay_muon') order by attname") \
        == [["character varying(40)", "f"], ["date", "f"]]
    assert comment(bang, "so_nguoi") == 'Số người dự\nluat: {"toi_da": 200}'
    with pytest.raises(SQLError, match="so_nguoi_gioi_han"):
        as_user(world.staff_a1, f"insert into sinh.{bang} (phong, so_nguoi) values ('Sân', 201)")
    as_user(world.staff_a1, f"insert into sinh.{bang} (phong, so_nguoi) values ('Sân', 5)")
    # báo cáo đặc tả cũ thay bằng cái mới; báo cáo người dùng tự thêm còn nguyên
    assert sql(f"select string_agg(ten, ',' order by ten) from sinh.bao_cao where bang = '{bang}'") \
        == [["Theo ngày,Tự thêm"]]
    assert sql(f"select loai, nguoi, dac_ta #>> '{{nhan,vi}}' from sinh_khung.tao_lan where bang = '{bang}'"
               " order by id") == [["tao", world.admin_a.sub, "Mượn phòng"],
                                   ["sua", world.admin_a.sub, "Mượn phòng học"]]
    assert call(world.admin_a, f"select sinh_tao.dac_ta('{bang}')")["dac_ta"] == s
    assert sql("select count(*) > 0 from core.audit_log where action = 'ddl' and diff ->> 'lenh' = 'ALTER TYPE'"
               f" and entity_id like '%{bang}_phong%'") == [["t"]]


@pytest.fixture(scope="module")
def app(world) -> str:
    sql("update sinh_khung.tao_cai_dat set bat = true, toi_da_moi_ngay = 50")   # chạy trước fixture bat của từng test
    bang = created(world.admin_a, spec(fresh()))
    as_user(world.staff_a1, f"insert into sinh.{bang} {ROW}")              # muc_dich trống
    return bang


@pytest.mark.parametrize(("change", "path"), [
    (lambda s: s.update(bang="ten_khac"), "bang"),
    (lambda s: s["cot"][2].update(kieu="so_thuc"), "cot[2].kieu"),
    (lambda s: s["cot"][0].update(lua_chon=["A1-305", "Phòng họp"]), "cot[0].lua_chon"),       # bỏ một lựa chọn
    (lambda s: s["cot"][0].update(lua_chon=["Hội trường", "A1-305"]), "cot[0].lua_chon"),      # đổi thứ tự
    (lambda s: s["cot"][0].update(lua_chon=["A1-305", "Hội trường", "Sân"], mac_dinh="Sân"), "cot[0].mac_dinh"),
    (lambda s: s["cot"][1].update(do_dai_toi_da=10), "cot[1].do_dai_toi_da"),
    (lambda s: s["cot"][1].update(khong_trung=False), "cot[1].khong_trung"),
    (lambda s: s["cot"][4].update(bat_buoc=True), "cot[4].bat_buoc"),                          # còn dòng trống
    (lambda s: s["cot"].append({"ten": "lop", "nhan": {"vi": "Lớp"}, "kieu": "chu_ngan", "bat_buoc": True}),
     "cot[6].bat_buoc"),
    (lambda s: s.update(cot=[c for c in s["cot"] if c["ten"] != "so_nguoi"]), "cot"),         # cột có dữ liệu
    (lambda s: s["cot"][2].update(toi_da=10), ""),                                             # dòng có 30 người
])
def test_unsafe_edits_are_refused(world, app, change, path):
    s = spec(app)
    change(s)
    out = sua(world.admin_a, app, s, thu=True)
    assert out["ok"] is False and (path, "khong_sua_duoc") in codes(out), out


def test_empty_column_can_be_dropped_with_its_choices(world, app):
    s = spec(app)
    s["cot"].append({"ten": "ca", "nhan": {"vi": "Ca"}, "kieu": "mot_lua_chon", "lua_chon": ["Sáng", "Chiều"]})
    assert sua(world.admin_a, app, s, thu=False)["ok"] is True
    assert sql(f"select to_regtype('sinh.{app}_ca') is not null") == [["t"]]
    out = sua(world.admin_a, app, spec(app), thu=False)
    assert out["ok"] is True and out["thao_tac"] == [f"Bỏ cột sinh.{app}.ca"], out
    assert sql(f"select to_regtype('sinh.{app}_ca') is null") == [["t"]]


def test_edit_quota_is_separate_from_create_quota(world):
    other = admin_b(world)
    bang = created(other, spec(fresh()))
    tao_truoc = sql(f"select sinh_khung.tao_dem('{world.tenant_b}')")
    fake = (f"insert into sinh_khung.tao_lan (tenant_id, nguoi, bang, mo_ta, dac_ta, loai) select '{world.tenant_b}',"
            " 'thu', 'khong_co', '', '{}', 'sua' from generate_series(1, 20)")
    sql(fake)
    try:
        assert sql(f"select sinh_khung.tao_dem('{world.tenant_b}')") == tao_truoc
        assert ("", "qua_han_muc") in codes(sua(other, bang, spec(bang), thu=True))
    finally:
        sql(f"delete from sinh_khung.tao_lan where tenant_id = '{world.tenant_b}' and nguoi = 'thu'")


def test_remove_needs_the_name_and_no_foreign_rows(world):
    bang = created(world.admin_a, spec(fresh()))
    assert codes(xoa(world.admin_a, bang, "Mượn phòng học")) == [("xac_nhan", "xac_nhan_sai")]
    as_user(world.clerk_b, f"insert into sinh.{bang} {ROW}")
    assert codes(xoa(world.admin_a, bang, "Mượn phòng")) == [("bang", "khong_xoa_duoc")]
    sql(f"delete from sinh.{bang}")
    noi = spec_luat(fresh(), bang)
    created(world.admin_a, noi)
    out = xoa(world.admin_a, bang, "Mượn phòng")
    assert codes(out) == [("bang", "khong_xoa_duoc")] and f"sinh.{noi['bang']}" in out["loi"][0]["thong_bao"]
    assert xoa(world.admin_a, noi["bang"], "Đi công tác")["ok"] is True


def test_remove_drops_table_types_reports_and_templates(world):
    bang = created(world.admin_a, spec(fresh()))
    as_user(world.staff_a1, f"insert into sinh.{bang} {ROW}")
    assert xoa(world.admin_a, bang, " Mượn phòng ") == {"ok": True, "loi": []}
    assert sql(f"select to_regclass('sinh.{bang}') is null, to_regtype('sinh.{bang}_phong') is null,"
               f" (select count(*) from sinh.bao_cao where bang = '{bang}'),"
               f" (select count(*) from sinh.mau_in where bang = '{bang}')") == [["t", "t", "0", "0"]]
    assert sql(f"select loai from sinh_khung.tao_lan where bang = '{bang}' order by id") == [["tao"], ["xoa"]]
    assert sql(f"select count(*) from core.audit_log where action = 'ddl' and diff ->> 'lenh' = 'DROP TABLE'"
               f" and entity_id = 'sinh.{bang}'") == [["1"]]
    assert codes(call(world.admin_a, f"select sinh_tao.dac_ta('{bang}')")) == [("bang", "khong_co")]
    assert codes(xoa(world.admin_a, bang, "Mượn phòng")) == [("bang", "khong_co")]
    # tên trống lại: đơn vị khác tạo được, và là chủ mới
    assert created(admin_b(world), spec(bang)) == bang
    assert codes(call(world.admin_a, f"select sinh_tao.dac_ta('{bang}')")) == [("bang", "khong_co")]


def test_rules_and_links_can_be_edited(world):
    dich = created(world.admin_a, spec(fresh()))
    s = spec_luat(fresh())
    bang = created(world.admin_a, s)
    as_user(world.staff_a1, f"insert into sinh.{bang} (phuong_tien) values ('{{Máy bay}}')")
    s2 = copy.deepcopy(s)
    s2["cot"][6]["lua_chon"].append("Tàu thủy")
    s2["cot"][0].update(toi_thieu=5, mac_dinh=20)
    del s2["cot"][3]["sau_cot"]
    s2["cot"].append({"ten": "phong", "nhan": {"vi": "Phòng"}, "kieu": "lien_ket", "bang_lien_ket": dich})
    out = sua(world.admin_a, bang, s2, thu=False)
    assert out["ok"] is True, out
    as_user(world.staff_a1, f"insert into sinh.{bang} (phuong_tien, tu_ngay, den_ngay) values ('{{Tàu thủy}}',"
                            " '2026-12-05', '2026-12-01')")                 # bỏ luật ngày
    assert as_user(world.staff_a1, f"select so_nguoi from sinh.{bang} order by id desc limit 1") == "20"
    with pytest.raises(SQLError, match="so_nguoi_gioi_han"):
        as_user(world.staff_a1, f"insert into sinh.{bang} (phuong_tien, so_nguoi) values ('{{Máy bay}}', 4)")
    with pytest.raises(SQLError, match="violates foreign key"):
        as_user(world.staff_a1, f"insert into sinh.{bang} (phuong_tien, phong) values ('{{Máy bay}}', -1)")
