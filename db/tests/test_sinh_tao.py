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
"""Tạo ứng dụng sinh từ đặc tả (#637, migration 1792281604800_sinh_tao).

sinh_tao.tao(dac_ta, mo_ta, thu) gọi bằng vai của người dùng như PostgREST (as_user): chỉ tenant_admin có EXECUTE,
hàm chạy bằng quyền moc_studio nên khung gắn đơn vị, RLS, sổ kiểm toán như bảng tạo từ Studio. Công tắc, hạn mức,
sổ các lần tạo ở sinh_khung, người dùng không đụng được.
"""

from __future__ import annotations

import json
import pathlib
import uuid

import pytest

from conftest import SQLError, sql
from test_sinh import as_user


def spec(bang: str) -> dict:
    return {
        "phien_ban": 1, "bang": bang, "nhan": {"vi": "Mượn phòng", "en": "Room loans"},
        "gioi_thieu": "Sinh viên đăng ký mượn phòng",
        "cot": [
            {"ten": "phong", "nhan": {"vi": "Phòng", "en": "Room"}, "kieu": "mot_lua_chon",
             "lua_chon": ["A1-305", "Hội trường"], "bat_buoc": True},
            {"ten": "ma_phieu", "nhan": {"vi": "Mã phiếu"}, "kieu": "chu_ngan", "do_dai_toi_da": 20,
             "khong_trung": True},
            {"ten": "so_nguoi", "nhan": {"vi": "Số người"}, "kieu": "so_nguyen", "bat_buoc": True},
            {"ten": "ngay_muon", "nhan": {"vi": "Ngày mượn"}, "kieu": "ngay", "bat_buoc": True},
            {"ten": "muc_dich", "nhan": {"vi": "Mục đích"}, "kieu": "chu_dai", "goi_y": "Ghi rõ tên sự kiện"},
            {"ten": "da_duyet", "nhan": {"vi": "Đã duyệt"}, "kieu": "dung_sai"},
        ],
        "bao_cao": [{"ten": "Lượt mượn theo phòng", "nhom": "phong", "phep_tinh": "đếm", "kieu_hien": "cột"},
                    {"ten": "Số người theo ngày", "nhom": "ngay_muon", "phep_tinh": "tổng", "cot_so": "so_nguoi"}],
        "mau_in": [{"ten": "Phiếu mượn", "noi_dung": "# PHIẾU MƯỢN PHÒNG\nPhòng: {{phong}}\nNgày: {{ngay_muon}}"}],
    }


def tao(user, dac_ta: dict, *, thu: bool, mo_ta: str = "Phòng CTSV cần quản lý mượn phòng") -> dict:
    body = json.dumps(dac_ta, ensure_ascii=False)
    return json.loads(as_user(user, f"select sinh_tao.tao($j${body}$j$::jsonb, $m${mo_ta}$m$, {str(thu).lower()})"))


def fresh() -> str:
    return f"tao_{uuid.uuid4().hex[:8]}"


@pytest.fixture(autouse=True)
def bat():
    sql("update sinh_khung.tao_cai_dat set bat = true, toi_da_moi_ngay = 50")
    yield
    sql("update sinh_khung.tao_cai_dat set bat = false, toi_da_moi_ngay = 3")


def test_switch_is_off_by_default_and_refuses(world):
    assert sql("select bat, toi_da_moi_ngay from sinh_khung.tao_cai_dat") == [["t", "50"]]   # fixture vừa bật
    sql("update sinh_khung.tao_cai_dat set bat = false")
    out = tao(world.admin_a, spec(fresh()), thu=True)
    assert out["ok"] is False and [e["ma"] for e in out["loi"]] == ["tat"]


def test_preview_runs_everything_and_leaves_nothing(world):
    bang = fresh()
    before = sql("select count(*) from core.audit_log")
    out = tao(world.admin_a, spec(bang), thu=True)
    assert out["ok"] is True, out
    assert out["thao_tac"] == [f"Tạo kiểu lựa chọn sinh.{bang}_phong (2 giá trị)", f"Tạo bảng sinh.{bang} (6 cột)",
                               "Thêm báo cáo «Lượt mượn theo phòng»", "Thêm báo cáo «Số người theo ngày»",
                               "Thêm mẫu in «Phiếu mượn»"]
    preview = out["xem_truoc"]
    # đúng thứ tự cột như PostgREST sẽ trả, để formSchema() của /sinh vẽ ô theo thứ tự này
    assert list(preview["properties"]) == ["id", "phong", "ma_phieu", "so_nguoi", "ngay_muon", "muc_dich", "da_duyet"]
    assert preview["description"] == "Mượn phòng\nen: Room loans\nSinh viên đăng ký mượn phòng"
    assert preview["properties"]["phong"]["enum"] == ["A1-305", "Hội trường"]
    assert preview["properties"]["muc_dich"] == {"description": "Mục đích\nGhi rõ tên sự kiện",
                                                 "format": "character varying", "maxLength": 4000, "type": "string"}
    assert preview["required"] == ["id", "phong", "so_nguoi", "ngay_muon", "da_duyet"]
    assert "create table sinh." in out["sql"] and "unique (tenant_id, ma_phieu)" in out["sql"]
    assert sql(f"select to_regclass('sinh.{bang}') is null, to_regtype('sinh.{bang}_phong') is null") == [["t", "t"]]
    assert sql(f"select count(*) from sinh.bao_cao where bang = '{bang}'") == [["0"]]
    assert sql(f"select count(*) from sinh_khung.tao_lan where bang = '{bang}'") == [["0"]]
    assert sql("select count(*) from core.audit_log") == before


def test_create_builds_a_harnessed_app(world):
    bang = fresh()
    out = tao(world.admin_a, spec(bang), thu=False)
    assert out["ok"] is True and out["duong_dan"] == f"/sinh/#/{bang}", out
    sql("select sinh_khung.kiem_tat_ca()")
    assert sql(f"select relowner::regrole, relrowsecurity from pg_class where oid = 'sinh.{bang}'::regclass") \
        == [["moc_studio", "t"]]
    assert sql(f"select obj_description('sinh.{bang}'::regclass)") \
        == [["Mượn phòng\nen: Room loans\nSinh viên đăng ký mượn phòng"]]
    assert sql(f"select string_agg(attname || ':' || format_type(atttypid, atttypmod) || ':' || attnotnull, ','"
               f" order by attnum) from pg_attribute where attrelid = 'sinh.{bang}'::regclass and attnum > 0"
               " and not attisdropped and attname not in ('tenant_id', 'created_by', 'created_at')") \
        == [[f"id:bigint:true,phong:sinh.{bang}_phong:true,ma_phieu:character varying(20):false,"
             "so_nguoi:bigint:true,ngay_muon:date:true,muc_dich:character varying(4000):false,"
             "da_duyet:boolean:true"]]
    # báo cáo, mẫu in thuộc đơn vị người duyệt; sổ ghi đơn vị, người, lời mô tả, đặc tả
    assert sql(f"select count(*) filter (where tenant_id = '{world.tenant_a}'), count(*) from sinh.bao_cao"
               f" where bang = '{bang}'") == [["2", "2"]]
    assert sql(f"select tenant_id from sinh.mau_in where bang = '{bang}'") == [[world.tenant_a]]
    assert sql(f"select tenant_id, nguoi, mo_ta, dac_ta ->> 'bang' from sinh_khung.tao_lan where bang = '{bang}'") \
        == [[world.tenant_a, world.admin_a.sub, "Phòng CTSV cần quản lý mượn phòng", bang]]
    assert sql(f"select count(*) > 0 from core.audit_log where action = 'ddl' and entity_id like '%{bang}%'") \
        == [["t"]]
    # dùng được ngay, dữ liệu riêng từng đơn vị, không trùng trong một đơn vị
    row = "(phong, ma_phieu, so_nguoi, ngay_muon) values ('Hội trường', 'P1', 30, '2026-12-05')"
    as_user(world.staff_a1, f"insert into sinh.{bang} {row}")
    as_user(world.clerk_b, f"insert into sinh.{bang} {row}")             # đơn vị khác được trùng mã phiếu
    with pytest.raises(SQLError, match="duplicate key"):
        as_user(world.staff_a1b, f"insert into sinh.{bang} {row}")
    assert as_user(world.clerk_b, f"select count(*) from sinh.{bang}") == "1"
    again = tao(world.admin_a, spec(bang), thu=True)
    assert again["ok"] is False and [e["ma"] for e in again["loi"]][:1] == ["bang_da_co"]


def bad(change) -> dict:
    s = spec(fresh())
    change(s)
    return s


@pytest.mark.parametrize(("change", "path", "code"), [
    (lambda s: s.update(bang="rpc"), "bang", "ten_danh_rieng"),
    (lambda s: s.update(bang="pg_muon"), "bang", "ten_danh_rieng"),
    (lambda s: s.update(bang="select"), "bang", "ten_danh_rieng"),
    (lambda s: s.update(bang="bao_cao"), "bang", "bang_da_co"),
    (lambda s: s.update(bang="Muon Phong"), "bang", "ten_sai"),
    (lambda s: s.update(bang="a__b"), "bang", "ten_sai"),
    (lambda s: s["nhan"].update(vi="Hai\ndòng"), "nhan.vi", "ky_tu_la"),
    (lambda s: s["cot"][1].update(ten="phong"), "cot[1].ten", "ten_trung"),
    (lambda s: s["cot"][1].update(ten="tenant_id"), "cot[1].ten", "ten_danh_rieng"),
    (lambda s: s["cot"][1].update(kieu="tep"), "cot[1].kieu", "kieu_sai"),
    (lambda s: s["cot"][1].update(do_dai_toi_da=500), "cot[1].do_dai_toi_da", "kieu_sai"),
    (lambda s: s["cot"][0].update(lua_chon=["A", "A"]), "cot[0].lua_chon", "lua_chon_sai"),
    (lambda s: s["cot"][0].update(lua_chon=["A", "Ư" * 40]), "cot[0].lua_chon[1]", "qua_dai"),
    (lambda s: s["bao_cao"][0].update(nhom="so_nguoi"), "bao_cao[0].nhom", "cot_khong_co"),
    (lambda s: s["bao_cao"][1].update(cot_so="phong"), "bao_cao[1].cot_so", "cot_khong_co"),
    (lambda s: s["mau_in"][0].update(noi_dung="{{khong_co}}"), "mau_in[0].noi_dung", "cot_khong_co"),
    (lambda s: s.update(cot=[]), "cot", "thieu"),
])
def test_bad_specs_are_refused_with_a_path(world, change, path, code):
    out = tao(world.admin_a, bad(change), thu=True)
    assert out["ok"] is False and {"duong": path, "ma": code} in [{k: e[k] for k in ("duong", "ma")}
                                                                  for e in out["loi"]], out


def test_not_json_object_is_refused(world):
    out = json.loads(as_user(world.admin_a, "select sinh_tao.tao('[1]'::jsonb)"))
    assert out["ok"] is False and out["loi"][0]["ma"] == "kieu_sai"


def test_quota_per_tenant_per_day(world):
    used = int(sql(f"select sinh_khung.tao_dem('{world.tenant_a}')")[0][0])   # chỉ lần tạo, không lần sửa, gỡ
    sql(f"update sinh_khung.tao_cai_dat set toi_da_moi_ngay = {used + 1}")
    assert tao(world.admin_a, spec(fresh()), thu=False)["ok"] is True
    out = tao(world.admin_a, spec(fresh()), thu=False)
    assert out["ok"] is False and [e["ma"] for e in out["loi"]] == ["qua_han_muc"]


@pytest.mark.parametrize("statement", [
    "select sinh_tao.tao('{}'::jsonb)",                                        # vai khác tenant_admin
])
def test_other_roles_cannot_call(world, statement):
    with pytest.raises(SQLError, match="permission denied"):
        as_user(world.staff_a1, statement)


@pytest.mark.parametrize("statement", [
    "create table sinh.tu_tao (id bigint primary key)",                        # không tạo bảng thẳng
    "select count(*) from sinh_khung.tao_cai_dat",                             # không đọc, sửa công tắc, sổ
    "update sinh_khung.tao_cai_dat set bat = true, toi_da_moi_ngay = 50",
    "select count(*) from sinh_khung.tao_lan",
    "select sinh_khung.tao_loi('', '', '')",                                   # không gọi hàm phụ
    "select sinh_khung.tao_kiem_ten('', '\"ab\"', '{}')",
    "drop table sinh.bao_cao",
])
def test_tenant_admin_gets_nothing_beyond_the_function(world, statement):
    with pytest.raises(SQLError, match="permission denied|must be owner"):
        as_user(world.admin_a, statement)


def test_only_tao_is_executable_by_users():
    # mọi hàm của hai bảng sổ, công tắc và hàm phụ: PUBLIC không có EXECUTE
    rows = sql("select p.oid::regprocedure::text from pg_proc p where p.pronamespace in"
               " ('sinh_tao'::regnamespace, 'sinh_khung'::regnamespace) and p.proname like 'tao%'"
               " and has_function_privilege('staff', p.oid, 'execute')")
    assert rows == []
    assert sql("select proowner::regrole, prosecdef from pg_proc where oid = 'sinh_tao.tao'::regproc") \
        == [["moc_studio", "t"]]



# Thư viện mẫu của trợ lý tạo ứng dụng (#661): trợ lý đưa đặc tả mẫu cho người dùng làm điểm bắt đầu, nên mỗi mẫu
# phải qua được đúng bộ kiểm của hàm tạo
MAU = pathlib.Path(__file__).resolve().parents[2] / "services/svc-files/src/svc_files/sinh_mau.json"


@pytest.mark.parametrize("mau", json.loads(MAU.read_text(encoding="utf-8")), ids=lambda m: m["ma"])
def test_assistant_templates_pass_the_checker(world, mau):
    out = tao(world.admin_a, mau["dac_ta"], thu=True)
    assert out["ok"] is True, out
    # mẫu có duyệt (#664) thì biểu mẫu xem trước có trạng thái duyệt; luật cột (#663) thành default, minimum, maximum
    props = out["xem_truoc"]["properties"]
    assert ("trang_thai" in props) == bool(mau["dac_ta"].get("duyet")), props
    for c in mau["dac_ta"]["cot"]:
        for key, rule in (("default", "mac_dinh"), ("minimum", "toi_thieu"), ("maximum", "toi_da")):
            if c.get(rule) is not None:
                assert props[c["ten"]][key] == c[rule], (c["ten"], props[c["ten"]])
