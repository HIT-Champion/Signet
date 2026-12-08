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
"""Duyệt một hoặc hai bước cho ứng dụng tạo từ đặc tả (#664, migration 1792281605400_sinh_duyet).

Trigger moc_duyet đọc vai, người từ claim: dòng mới luôn Chờ duyệt ở bước 1; chỉ vai của bước đang chờ duyệt được,
người tạo dòng không tự duyệt, người duyệt không sửa ô khác; dòng đã có kết quả chỉ quản trị đơn vị sửa, xóa được.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json

import pytest

from conftest import SQLError, sql
from test_sinh import as_user, studio
from test_sinh_sua import ROW, codes, created, sua, xoa
from test_sinh_tao import bat, fresh, spec, tao  # noqa: F401  (bat: bật công tắc cho mỗi test)

HAI_BUOC = [{"vai": "manager", "nhan": {"vi": "Trưởng phòng duyệt", "en": "Manager"}},
            {"vai": "director", "nhan": {"vi": "Giám đốc duyệt"}}]


def dspec(bang: str, buoc: list | None = None) -> dict:
    d = spec(bang)
    d["duyet"] = {"buoc": HAI_BUOC if buoc is None else buoc}
    d["bao_cao"].append({"ten": "Theo trạng thái", "nhom": "trang_thai", "phep_tinh": "đếm"})
    return d


def state(bang: str, ma: str) -> list:
    return json.loads(sql(f"select json_build_array(trang_thai, buoc_duyet, y_kien_duyet, nguoi_duyet,"
                          f" luc_duyet is not null, so_nguoi) from sinh.{bang} where ma_phieu = '{ma}'")[0][0])


def row(user, bang: str, ma: str) -> None:
    as_user(user, f"insert into sinh.{bang} (phong, ma_phieu, so_nguoi, ngay_muon, trang_thai, buoc_duyet)"
                  f" values ('A1-305', '{ma}', 10, '2026-12-05', 'Đã duyệt', 2)")


def test_create_adds_columns_trigger_and_comment_line(world):
    bang = fresh()
    preview = tao(world.admin_a, dspec(bang), thu=True)
    assert preview["ok"] is True, preview
    text = json.dumps(preview["xem_truoc"], ensure_ascii=False)
    for col in ("trang_thai", "buoc_duyet", "y_kien_duyet", "nguoi_duyet", "luc_duyet"):
        assert f'"{col}"' in text
    assert sql(f"select to_regclass('sinh.{bang}')") == [['NULL']]
    created(world.admin_a, dspec(bang))
    note = sql(f"select obj_description('sinh.{bang}'::regclass)")[0][0]
    line = next(x for x in note.splitlines() if x.startswith("duyet: "))
    assert [b["vai"] for b in json.loads(line[7:])["buoc"]] == ["manager", "director"]
    assert sql(f"select tgenabled from pg_trigger where tgrelid = 'sinh.{bang}'::regclass and tgname = 'moc_duyet'") \
        == [["O"]]
    assert sql(f"select count(*) from sinh.bao_cao where bang = '{bang}' and nhom = 'trang_thai'") == [['1']]
    sql("select sinh_khung.kiem_tat_ca()")


def test_two_step_approval(world):
    bang = created(world.admin_a, dspec(fresh()))
    row(world.staff_a1, bang, "P1")
    assert state(bang, "P1") == ["Chờ duyệt", 1, None, None, False, 10]       # máy đặt trạng thái, bước
    approve = f"update sinh.{bang} set trang_thai = 'Đã duyệt' where ma_phieu = 'P1'"
    for user in (world.staff_a1, world.director_a):
        with pytest.raises(SQLError, match="bước 1 do vai manager"):
            as_user(user, approve)
    with pytest.raises(SQLError, match="không sửa các ô khác"):
        as_user(world.manager_a2,
                f"update sinh.{bang} set trang_thai = 'Đã duyệt', so_nguoi = 99 where ma_phieu = 'P1'")
    as_user(world.manager_a2, approve)
    assert state(bang, "P1") == ["Chờ duyệt", 2, None, world.manager_a2.sub, True, 10]
    with pytest.raises(SQLError, match="bước 2 do vai director"):
        as_user(world.manager_a1, approve)
    as_user(world.staff_a1, f"update sinh.{bang} set so_nguoi = 12 where ma_phieu = 'P1'")    # còn chờ: sửa được
    as_user(world.director_a, approve)
    assert state(bang, "P1") == ["Đã duyệt", 2, None, world.director_a.sub, True, 12]
    with pytest.raises(SQLError, match="dòng đã có kết quả"):
        as_user(world.director_a, f"update sinh.{bang} set trang_thai = 'Từ chối' where ma_phieu = 'P1'")
    with pytest.raises(SQLError, match="chỉ quản trị đơn vị sửa"):
        as_user(world.staff_a1, f"update sinh.{bang} set so_nguoi = 13 where ma_phieu = 'P1'")
    with pytest.raises(SQLError, match="chỉ quản trị đơn vị xóa"):
        as_user(world.staff_a1, f"delete from sinh.{bang} where ma_phieu = 'P1'")
    as_user(world.admin_a, f"update sinh.{bang} set so_nguoi = 13 where ma_phieu = 'P1'")
    assert state(bang, "P1")[:2] == ["Đã duyệt", 2]

    row(world.manager_a1, bang, "P2")
    with pytest.raises(SQLError, match="người tạo dòng không tự duyệt"):
        as_user(world.manager_a1, f"update sinh.{bang} set trang_thai = 'Đã duyệt' where ma_phieu = 'P2'")
    as_user(world.manager_a2, f"update sinh.{bang} set trang_thai = 'Từ chối', y_kien_duyet = 'Trùng lịch'"
                              " where ma_phieu = 'P2'")
    assert state(bang, "P2") == ["Từ chối", 1, "Trùng lịch", world.manager_a2.sub, True, 10]
    as_user(world.admin_a, f"delete from sinh.{bang} where ma_phieu = 'P2'")


def test_each_approval_change_queues_a_workflow_event(world):
    """Migration 1792281605600: thêm dòng, quyết định một bước, xóa dòng còn chờ → một dòng hàng cho svc-workflow (đưa
    quy trình sinh-duyet theo CSDL); sửa ô nghiệp vụ thì không. Trigger chạy quyền moc_harness để ghi được hàng."""
    bang = created(world.admin_a, dspec(fresh()))
    row(world.staff_a1, bang, "Q1")
    row(world.staff_a1, bang, "Q2")
    as_user(world.manager_a2, f"update sinh.{bang} set trang_thai = 'Đã duyệt', y_kien_duyet = 'Được'"
                              " where ma_phieu = 'Q1'")
    as_user(world.staff_a1, f"update sinh.{bang} set so_nguoi = 11 where ma_phieu = 'Q1'")
    as_user(world.staff_a1, f"delete from sinh.{bang} where ma_phieu = 'Q2'")
    hang = sql("select su_kien, vai::text, created_by, trang_thai, buoc_duyet, coalesce(nguoi_duyet, '-'),"
               f" coalesce(y_kien_duyet, '-') from core.sinh_duyet_viec where bang = '{bang}' order by id")
    vai, s = '["manager", "director"]', world.staff_a1.sub
    assert hang == [["them", vai, s, "Chờ duyệt", "1", "-", "-"], ["them", vai, s, "Chờ duyệt", "1", "-", "-"],
                    ["quyet", vai, s, "Chờ duyệt", "2", world.manager_a2.sub, "Được"],
                    ["xoa", vai, s, "Chờ duyệt", "1", "-", "-"]]
    assert sql("select prosecdef, proowner::regrole::text from pg_proc"
               " where oid = 'sinh_khung.duyet()'::regprocedure") == [["t", "moc_harness"]]


def test_another_unit_cannot_decide_delete_or_queue(world):
    """Trigger chạy quyền moc_harness nhưng không đọc, sửa bảng nào: dòng bị đụng vẫn do RLS của người gọi chọn. Vai
    manager của đơn vị B duyệt, xóa dòng của đơn vị A theo mã hay thêm dòng mang đơn vị A: không dòng nào đổi,
    hàng của đơn vị A không thêm gì."""
    bang = created(world.admin_a, dspec(fresh()))
    row(world.staff_a1, bang, "X1")
    manager_b = dataclasses.replace(world.clerk_b, role="manager")
    as_user(manager_b, f"update sinh.{bang} set trang_thai = 'Đã duyệt' where ma_phieu = 'X1'")
    as_user(manager_b, f"delete from sinh.{bang} where ma_phieu = 'X1'")
    with contextlib.suppress(SQLError):   # thêm dòng mang đơn vị A: bị từ chối thì hàng ghi trong trigger cũng lùi
        as_user(manager_b, f"insert into sinh.{bang} (tenant_id, phong, ma_phieu, so_nguoi, ngay_muon)"
                           f" values ('{world.tenant_a}', 'A1-305', 'X2', 10, '2026-12-05')")
    assert state(bang, "X1") == ["Chờ duyệt", 1, None, None, False, 10]
    assert sql(f"select su_kien from core.sinh_duyet_viec where bang = '{bang}' and tenant_id = '{world.tenant_a}'"
               " order by id") == [["them"]]


@pytest.mark.parametrize(("change", "error"), [
    (lambda d: d["duyet"]["buoc"].append({"vai": "tenant_admin", "nhan": {"vi": "Ba"}}), ("duyet.buoc", "thieu")),
    (lambda d: d["duyet"].update(buoc=[]), ("duyet.buoc", "thieu")),
    (lambda d: d["duyet"]["buoc"][0].update(vai="staff"), ("duyet.buoc[0].vai", "kieu_sai")),
    (lambda d: d["duyet"]["buoc"][1].update(vai="manager"), ("duyet.buoc[1].vai", "vai_trung")),
    (lambda d: d["duyet"]["buoc"][1].pop("nhan"), ("duyet.buoc[1].nhan", "thieu")),
    (lambda d: d["cot"].append({"ten": "trang_thai", "nhan": {"vi": "Tình trạng"}, "kieu": "chu_ngan"}),
     ("cot[6].ten", "ten_danh_rieng")),
])
def test_bad_approval_specs(world, change, error):
    d = dspec(fresh(), [dict(b) for b in HAI_BUOC])
    change(d)
    assert error in codes(tao(world.admin_a, d, thu=True))


def test_harness_keeps_the_trigger(world):
    bang = created(world.admin_a, dspec(fresh()))
    for statement in (f"drop trigger moc_duyet on sinh.{bang}", f"alter table sinh.{bang} disable trigger moc_duyet"):
        with pytest.raises(SQLError, match="khung:"):
            studio(statement)
    sql("select sinh_khung.kiem_tat_ca()")


def test_edit_adds_approval_only_to_an_empty_app_then_remove(world):
    rong = created(world.admin_a, spec(fresh()))
    out = sua(world.admin_a, rong, dspec(rong), thu=False)
    assert out["ok"] is True, out
    assert sql(f"select count(*) from pg_trigger where tgrelid = 'sinh.{rong}'::regclass and tgname = 'moc_duyet'") \
        == [['1']]
    row(world.staff_a1, rong, "P1")
    assert state(rong, "P1")[:2] == ["Chờ duyệt", 1]
    doi = dspec(rong, [{"vai": "director", "nhan": {"vi": "Giám đốc"}}])
    assert ("duyet", "khong_sua_duoc") in codes(sua(world.admin_a, rong, doi, thu=True))
    assert ("duyet", "khong_sua_duoc") in codes(sua(world.admin_a, rong, spec(rong), thu=True))
    nhan = dspec(rong, [dict(HAI_BUOC[0]), {"vai": "director", "nhan": {"vi": "Ban giám đốc"}}])
    assert sua(world.admin_a, rong, nhan, thu=False)["ok"] is True                  # chỉ đổi nhãn bước

    co_dong = created(world.admin_a, spec(fresh()))
    as_user(world.staff_a1, f"insert into sinh.{co_dong} {ROW}")
    assert ("duyet", "khong_sua_duoc") in codes(sua(world.admin_a, co_dong, dspec(co_dong), thu=True))

    as_user(world.admin_a, f"delete from sinh.{rong}")
    assert xoa(world.admin_a, rong, "Mượn phòng")["ok"] is True
    assert sql(f"select to_regtype('sinh.{rong}_trang_thai')") == [['NULL']]
    sql("select sinh_khung.kiem_tat_ca()")
