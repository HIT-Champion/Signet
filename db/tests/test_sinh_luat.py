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
"""Luật cột cho ứng dụng tạo từ đặc tả (#663, migration 1792281605200_sinh_luat_cot).

Mặc định, giới hạn số, ngày sau ngày khác, chọn nhiều, liên kết sang bảng khác của cùng đơn vị: đặc tả sai bị từ chối
đúng đường, dữ liệu sai bị CSDL chặn ngay ở vai của người dùng (như PostgREST), chú thích cột có dòng "luat:".
"""

from __future__ import annotations

import json
import uuid

import pytest

from conftest import SQLError, User, sql
from test_sinh import as_user
from test_sinh_tao import bat, fresh, spec, tao  # noqa: F401  (bat: bật công tắc cho mỗi test)


def spec_luat(bang: str, dich: str | None = None) -> dict:
    cot = [
        {"ten": "so_nguoi", "nhan": {"vi": "Số người"}, "kieu": "so_nguyen", "bat_buoc": True,
         "toi_thieu": 1, "toi_da": 500, "mac_dinh": 10},
        {"ten": "kinh_phi", "nhan": {"vi": "Kinh phí"}, "kieu": "so_thuc", "toi_thieu": 0},
        {"ten": "tu_ngay", "nhan": {"vi": "Từ ngày"}, "kieu": "ngay", "mac_dinh": "hom_nay"},
        {"ten": "den_ngay", "nhan": {"vi": "Đến ngày", "en": "Until"}, "kieu": "ngay", "sau_cot": "tu_ngay",
         "goi_y": "Ngày về"},
        {"ten": "luc_gui", "nhan": {"vi": "Lúc gửi"}, "kieu": "ngay_gio", "mac_dinh": "bay_gio"},
        {"ten": "loai", "nhan": {"vi": "Loại"}, "kieu": "mot_lua_chon", "lua_chon": ["Trong nước", "Nước ngoài"],
         "mac_dinh": "Trong nước"},
        {"ten": "phuong_tien", "nhan": {"vi": "Phương tiện"}, "kieu": "nhieu_lua_chon",
         "lua_chon": ["Xe khách", "Máy bay", "Tàu hỏa"], "bat_buoc": True},
        {"ten": "ghi_chu", "nhan": {"vi": "Ghi chú"}, "kieu": "chu_ngan", "mac_dinh": "Không"},
        {"ten": "khan", "nhan": {"vi": "Khẩn"}, "kieu": "dung_sai", "mac_dinh": True},
    ]
    if dich:
        cot.append({"ten": "phong", "nhan": {"vi": "Phòng"}, "kieu": "lien_ket", "bang_lien_ket": dich})
    return {"phien_ban": 1, "bang": bang, "nhan": {"vi": "Đi công tác"}, "cot": cot,
            "bao_cao": [{"ten": "Theo loại", "nhom": "loai"}]}


def admin_b(world) -> User:
    return User(f"quan-tri-b-{world.tag}", "tenant_admin", world.tenant_b)


def comment(bang: str, cot: str) -> str:
    return sql(f"select col_description('sinh.{bang}'::regclass, (select attnum from pg_attribute"
               f" where attrelid = 'sinh.{bang}'::regclass and attname = '{cot}'))")[0][0]


def test_preview_carries_the_rules_as_json_schema(world):
    out = tao(world.admin_a, spec_luat(fresh()), thu=True)
    assert out["ok"] is True, out
    p = out["xem_truoc"]["properties"]
    assert (p["so_nguoi"]["minimum"], p["so_nguoi"]["maximum"], p["so_nguoi"]["default"]) == (1, 500, 10)
    assert p["kinh_phi"]["minimum"] == 0 and "maximum" not in p["kinh_phi"]
    assert (p["tu_ngay"]["default"], p["luc_gui"]["default"], p["loai"]["default"]) \
        == ("hom_nay", "bay_gio", "Trong nước")
    assert p["phuong_tien"] == {
        "type": "array", "format": "text[]", "items": {"type": "string", "enum": ["Xe khách", "Máy bay", "Tàu hỏa"]},
        "uniqueItems": True, "minItems": 1,
        "description": 'Phương tiện\nluat: {"kieu": "nhieu_lua_chon", "lua_chon": ["Xe khách", "Máy bay", "Tàu hỏa"]}'}
    assert p["den_ngay"]["description"] == 'Đến ngày\nen: Until\nluat: {"sau_cot": "tu_ngay"}\nNgày về'
    assert out["xem_truoc"]["x-moc-range"] == [["tu_ngay", "den_ngay"]]
    assert out["xem_truoc"]["required"] == ["id", "so_nguoi", "phuong_tien", "khan"]
    # đặc tả không có luật thì xem trước như trước #663: không có x-moc-range, không có dòng luat
    plain = tao(world.admin_a, spec(fresh()), thu=True)["xem_truoc"]
    assert "x-moc-range" not in plain and "luat:" not in json.dumps(plain, ensure_ascii=False)


def test_rules_are_enforced_by_the_database(world):
    bang = fresh()
    out = tao(world.admin_a, spec_luat(bang), thu=False)
    assert out["ok"] is True, out
    sql("select sinh_khung.kiem_tat_ca()")
    luat = comment(bang, "so_nguoi").split("\n")
    assert luat[0] == "Số người" and json.loads(luat[1].removeprefix("luat: ")) \
        == {"toi_thieu": 1, "toi_da": 500, "mac_dinh": 10}
    assert comment(bang, "kinh_phi") == 'Kinh phí\nluat: {"toi_thieu": 0}'
    # mặc định: số, hôm nay theo giờ Việt Nam, bây giờ, lựa chọn, chữ, đúng/sai
    got = as_user(world.staff_a1, f"insert into sinh.{bang} (phuong_tien) values ('{{Máy bay}}') returning"
                                  " so_nguoi, tu_ngay = (now() at time zone 'Asia/Ho_Chi_Minh')::date,"
                                  " luc_gui is not null, loai, ghi_chu, khan, phuong_tien")
    assert got == "10|t|t|Trong nước|Không|t|{\"Máy bay\"}"
    as_user(world.staff_a1, f"insert into sinh.{bang} (so_nguoi, kinh_phi, tu_ngay, den_ngay, phuong_tien)"
                            " values (500, 0, '2026-12-01', '2026-12-01', '{Xe khách,Tàu hỏa}')")
    for row, rule in [
        ("(so_nguoi, phuong_tien) values (0, '{Máy bay}')", "so_nguoi_gioi_han"),
        ("(so_nguoi, phuong_tien) values (501, '{Máy bay}')", "so_nguoi_gioi_han"),
        ("(kinh_phi, phuong_tien) values (-0.5, '{Máy bay}')", "kinh_phi_gioi_han"),
        ("(tu_ngay, den_ngay, phuong_tien) values ('2026-12-05', '2026-12-04', '{Máy bay}')", "den_ngay_sau_cot"),
        ("(phuong_tien) values ('{Ô tô}')", "phuong_tien_lua_chon"),
        ("(phuong_tien) values ('{Máy bay,Máy bay}')", "phuong_tien_lua_chon"),
        ("(phuong_tien) values ('{Máy bay,NULL}')", "phuong_tien_lua_chon"),
        ("(phuong_tien) values ('{}')", "phuong_tien_lua_chon"),          # bắt buộc: ít nhất một
        ("(phuong_tien) values (null)", "phuong_tien"),
    ]:
        with pytest.raises(SQLError, match=rule):
            as_user(world.staff_a1, f"insert into sinh.{bang} {row}")
    assert sql(f"select count(*) from pg_constraint where conrelid = 'sinh.{bang}'::regclass and contype = 'u'"
               " and conkey::int[] = array[(select attnum from pg_attribute where attrelid = conrelid"
               " and attname = 'tenant_id'), 1]") == [["1"]]                 # unique (tenant_id, id)


def test_link_stays_inside_the_tenant(world):
    dich = fresh()
    assert tao(world.admin_a, spec(dich), thu=False)["ok"] is True
    # bảng tạo trước #663 không có unique (tenant_id, id): liên kết thêm vào, một lần
    sql(f"alter table sinh.{dich} drop constraint {dich}_tenant_id_id_key")
    s = spec_luat(fresh(), dich)
    s["cot"].append({"ten": "phong_phu", "nhan": {"vi": "Phòng phụ"}, "kieu": "lien_ket", "bang_lien_ket": dich})
    out = tao(world.admin_a, s, thu=False)
    assert out["ok"] is True, out
    assert out["thao_tac"].count(f"Thêm khóa (tenant_id, id) cho sinh.{dich} để liên kết") == 1
    bang = s["bang"]
    assert comment(bang, "phong") == f'Phòng\nluat: {{"kieu": "lien_ket", "bang_lien_ket": "{dich}"}}'
    row = "(phong, ma_phieu, so_nguoi, ngay_muon) values ('Hội trường', '{m}', 3, '2026-12-05') returning id"
    cua_a = as_user(world.staff_a1, f"insert into sinh.{dich} {row.format(m='A1')}")
    cua_b = as_user(world.clerk_b, f"insert into sinh.{dich} {row.format(m='B1')}")
    insert = f"insert into sinh.{bang} (phuong_tien, phong) values ('{{{{Máy bay}}}}', {{}})"
    as_user(world.staff_a1, insert.format(cua_a))
    as_user(world.clerk_b, insert.format(cua_b))                      # B dùng bảng chung, trỏ tới dòng của B
    with pytest.raises(SQLError, match=f"{bang}_phong_lien_ket|violates foreign key"):
        as_user(world.staff_a1, insert.format(cua_b))                 # id có thật nhưng của đơn vị khác
    with pytest.raises(SQLError, match="violates foreign key"):
        as_user(world.clerk_b, f"update sinh.{bang} set phong = {cua_a}")
    with pytest.raises(SQLError, match="violates foreign key"):
        as_user(world.staff_a1, f"delete from sinh.{dich} where id = {cua_a}")   # dòng đang được trỏ tới


def test_link_only_to_own_existing_apps(world):
    cua_b = fresh()
    assert tao(admin_b(world), spec(cua_b), thu=False)["ok"] is True
    bang = fresh()
    for dich in (cua_b, "bao_cao", bang, f"khong_co_{uuid.uuid4().hex[:6]}"):
        out = tao(world.admin_a, spec_luat(bang, dich), thu=True)
        assert out["ok"] is False and {"duong": "cot[9].bang_lien_ket", "ma": "bang_khong_co"} \
            in [{k: e[k] for k in ("duong", "ma")} for e in out["loi"]], (dich, out)


def bad(change) -> dict:
    s = spec_luat(fresh())
    change(s["cot"])
    return s


@pytest.mark.parametrize(("change", "path", "code"), [
    (lambda c: c[6].update(mac_dinh="Máy bay"), "cot[6].mac_dinh", "khong_ap_dung"),
    (lambda c: c.append({"ten": "lk", "nhan": {"vi": "LK"}, "kieu": "lien_ket"}), "cot[9].bang_lien_ket", "thieu"),
    (lambda c: c.append({"ten": "lk", "nhan": {"vi": "LK"}, "kieu": "lien_ket", "bang_lien_ket": "x", "mac_dinh": 1}),
     "cot[9].mac_dinh", "khong_ap_dung"),
    (lambda c: c[0].update(mac_dinh="10"), "cot[0].mac_dinh", "kieu_sai"),
    (lambda c: c[0].update(mac_dinh=1.5), "cot[0].mac_dinh", "kieu_sai"),
    (lambda c: c[0].update(mac_dinh=1000), "cot[0].mac_dinh", "ngoai_khoang"),
    (lambda c: c[2].update(mac_dinh="2026-02-30"), "cot[2].mac_dinh", "kieu_sai"),
    (lambda c: c[2].update(mac_dinh="ngay_mai"), "cot[2].mac_dinh", "kieu_sai"),
    (lambda c: c[4].update(mac_dinh="2026-12-01T08:00:00"), "cot[4].mac_dinh", "kieu_sai"),
    (lambda c: c[5].update(mac_dinh="Ngoài vũ trụ"), "cot[5].mac_dinh", "lua_chon_sai"),
    (lambda c: c[7].update(do_dai_toi_da=3, mac_dinh="Không ạ"), "cot[7].mac_dinh", "qua_dai"),
    (lambda c: c[8].update(mac_dinh="có"), "cot[8].mac_dinh", "kieu_sai"),
    (lambda c: c[7].update(toi_thieu=1), "cot[7].toi_thieu", "khong_ap_dung"),
    (lambda c: c[0].update(toi_thieu=600), "cot[0].toi_da", "ngoai_khoang"),
    (lambda c: c[0].update(toi_da="500"), "cot[0].toi_da", "kieu_sai"),
    (lambda c: c[0].update(toi_da=2.5), "cot[0].toi_da", "kieu_sai"),
    (lambda c: c[0].update(sau_cot="tu_ngay"), "cot[0].sau_cot", "khong_ap_dung"),
    (lambda c: c[3].update(sau_cot="khong_co"), "cot[3].sau_cot", "cot_khong_co"),
    (lambda c: c[3].update(sau_cot="den_ngay"), "cot[3].sau_cot", "cot_khong_co"),
    (lambda c: c[3].update(sau_cot="ghi_chu"), "cot[3].sau_cot", "cot_khong_co"),
    (lambda c: c[6].update(lua_chon=["Máy bay"]), "cot[6].lua_chon", "lua_chon_sai"),
    (lambda c: c[6].update(lua_chon=["A", "A"]), "cot[6].lua_chon", "lua_chon_sai"),
    (lambda c: c[6].update(khong_trung=True), "cot[6].khong_trung", "kieu_sai"),
])
def test_bad_rules_are_refused_with_a_path(world, change, path, code):
    out = tao(world.admin_a, bad(change), thu=True)
    assert out["ok"] is False and {"duong": path, "ma": code} in [{k: e[k] for k in ("duong", "ma")}
                                                                  for e in out["loi"]], out


def test_reports_do_not_group_by_multiple_choice(world):
    s = spec_luat(fresh())
    s["bao_cao"] = [{"ten": "Theo phương tiện", "nhom": "phuong_tien"}]
    out = tao(world.admin_a, s, thu=True)
    assert out["ok"] is False and [(e["duong"], e["ma"]) for e in out["loi"]] == [("bao_cao[0].nhom", "cot_khong_co")]


def test_new_helpers_are_not_executable_by_users():
    rows = sql("select p.oid::regprocedure::text from pg_proc p where p.pronamespace = 'sinh_khung'::regnamespace"
               " and p.proname in ('tao_cot', 'tao_phu', 'tao_chu', 'tao_dem', 'tao_kiem_so', 'tao_chu_thich')"
               " and has_function_privilege('tenant_admin', p.oid, 'execute')")
    assert rows == []
