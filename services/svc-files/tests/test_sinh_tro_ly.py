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

"""Phần máy chủ tự làm cho trợ lý tạo ứng dụng (#661): thư viện mẫu hợp schema đặc tả, tìm mẫu và ứng dụng đã có
theo từ khóa bỏ dấu, thẻ tóm tắt, thay đổi, dữ liệu mẫu. Mẫu qua được sinh_tao.tao: db/tests/test_sinh_tao.py."""

from __future__ import annotations

from datetime import date

import pytest

from svc_files.sinh_tro_ly import MAU, du_lieu_mau, gan_voi, thay_doi, tim_mau, tom_tat
from svc_files.sinh_tu_van import DAC_TA

TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def check(schema: dict, x, path: str = "$") -> None:
    """Đủ cho DAC_TA: type (một hay nhiều), enum, đối tượng strict (đủ khóa, không khóa lạ), items."""
    types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    if isinstance(x, bool):
        ok = "boolean" in types
    else:
        ok = any(isinstance(x, TYPES[t]) for t in types if t in TYPES) or ("integer" in types and isinstance(x, int))
    assert ok, f"{path}: {x!r} không phải {types}"
    if "enum" in schema:
        assert x in schema["enum"], f"{path}: {x!r}"
    if isinstance(x, dict):
        assert list(x) == schema["required"], f"{path}: khóa {list(x)}"
        for k, v in x.items():
            check(schema["properties"][k], v, f"{path}.{k}")
    if isinstance(x, list) and "items" in schema:
        for i, v in enumerate(x):
            check(schema["items"], v, f"{path}[{i}]")


def test_library_has_8_to_10_valid_templates():
    assert 8 <= len(MAU) <= 10 and len({m["ma"] for m in MAU}) == len(MAU)
    for m in MAU:
        assert set(m) == {"ma", "ten", "tu_khoa", "mo_ta", "dac_ta"} and m["ten"] and m["mo_ta"] and m["tu_khoa"]
        check(DAC_TA, m["dac_ta"], m["ma"])
        assert m["dac_ta"]["bang"] == m["ma"]


@pytest.mark.parametrize(("ask", "ma"), [
    ("Khoa muốn theo dõi giảng viên đi công tác, trưởng khoa duyệt, cuối tháng biết tổng tiền", "cong_tac"),
    ("Phòng CTSV cần quản lý mượn hội trường", "muon_phong"),
    ("báo hỏng máy chiếu, điện nước", "bao_hong"),
    ("DANG KY DE TAI NCKH sinh vien", "de_tai_nckh"),          # không dấu, chữ hoa
    ("thiết bị", "thiet_bi"),
    ("minh chứng cho kiểm định", "minh_chung"),
])
def test_find_template_by_folded_keywords(ask, ma):
    found = tim_mau(ask)
    assert found and found[0]["ma"] == ma and len(found) <= 3
    assert set(found[0]) == {"ma", "ten", "mo_ta", "dac_ta"}


def test_every_template_found_by_its_own_keywords():
    for m in MAU:
        assert m["ma"] in [f["ma"] for f in tim_mau(m["tu_khoa"][0])], m["ma"]


@pytest.mark.parametrize("ask", ["", "   ", "xin chào", "quản lý"])
def test_no_template_for_unrelated_words(ask):
    assert tim_mau(ask) == []


APPS = [{"loai": "sinh", "ten": "muon_phong", "nhan": "Mượn phòng", "gioi_thieu": ""},
        {"loai": "ung_dung", "ten": "nghi-phep", "nhan": "Đơn nghỉ phép", "gioi_thieu": "Xin nghỉ phép, duyệt"},
        {"loai": "sinh", "ten": "de_tai", "nhan": "Đăng ký đề tài", "gioi_thieu": ""}]


@pytest.mark.parametrize(("ask", "found"), [
    ("Phòng CTSV cần quản lý mượn phòng", ["muon_phong"]),     # nhãn ứng dụng nằm trọn trong lời người dùng
    ("nghỉ phép", ["nghi-phep"]),                               # từ khóa nằm trọn trong ứng dụng
    ("NGHI PHEP", ["nghi-phep"]),
    ("đăng ký mượn xe", []),                                    # "đăng ký" không đủ để giống "Đăng ký đề tài"
    ("theo dõi tài sản", []),
    (None, ["muon_phong", "nghi-phep", "de_tai"]),             # không từ khóa: tất cả
])
def test_apps_close_to_the_request(ask, found):
    assert [a["ten"] for a in gan_voi(ask, APPS)] == found


SPEC = {"phien_ban": 1, "bang": "muon_phong", "nhan": {"vi": "Mượn phòng", "en": ""}, "gioi_thieu": "",
        "cot": [{"ten": "loai_phong", "nhan": {"vi": "Loại phòng", "en": ""}, "kieu": "mot_lua_chon",
                 "lua_chon": ["Hội trường", "Phòng học"], "bat_buoc": False},
                {"ten": "ngay_muon", "nhan": {"vi": "Ngày mượn", "en": ""}, "kieu": "ngay", "bat_buoc": True},
                {"ten": "ma_phieu", "nhan": {"vi": "Mã phiếu", "en": ""}, "kieu": "chu_ngan", "do_dai_toi_da": 4,
                 "khong_trung": True},
                {"ten": "so_nguoi", "nhan": {"vi": "Số người", "en": ""}, "kieu": "so_nguyen"},
                {"ten": "kinh_phi", "nhan": {"vi": "Kinh phí", "en": ""}, "kieu": "so_thuc"},
                {"ten": "can_loa", "nhan": {"vi": "Cần loa", "en": ""}, "kieu": "dung_sai"},
                {"ten": "bat_dau", "nhan": {"vi": "Bắt đầu", "en": ""}, "kieu": "ngay_gio"}],
        "bao_cao": [{"ten": "Lượt theo loại", "nhom": "loai_phong", "phep_tinh": "đếm", "kieu_hien": "cột"},
                    {"ten": "Kinh phí theo tháng", "nhom": "ngay_muon", "phep_tinh": "tổng", "cot_so": "kinh_phi",
                     "kieu_hien": "bảng"},
                    {"ten": "Số người trung bình", "nhom": "loai_phong", "phep_tinh": "trung bình",
                     "cot_so": "so_nguoi", "kieu_hien": "tròn"}],
        "mau_in": [{"ten": "Phiếu mượn", "noi_dung": "{{ma_phieu}}"}]}


def test_summary_card_in_plain_words():
    card = tom_tat(SPEC, {"muc_dich": "Quản lý mượn phòng", "ai_nhap": "Thư ký", "ai_xem": "Cả khoa", "dang": "x"})
    assert card == {
        "muc_dich": "Quản lý mượn phòng", "ai_nhap": "Thư ký", "ai_xem": "Cả khoa",
        "thong_tin": ["Loại phòng — chọn một: Hội trường, Phòng học", "Ngày mượn — ngày, bắt buộc",
                      "Mã phiếu — chữ ngắn, không trùng", "Số người — số nguyên", "Kinh phí — số có phần lẻ",
                      "Cần loa — có/không", "Bắt đầu — ngày và giờ"],
        "bao_cao": ["Đếm số lượt theo Loại phòng, biểu đồ cột", "Tổng Kinh phí theo tháng của Ngày mượn, dạng bảng",
                    "Trung bình Số người theo Loại phòng, biểu đồ tròn"],
        "mau_in": ["Phiếu mượn"]}
    assert tom_tat(None, {}) is None
    assert tom_tat({"cot": "hỏng", "bao_cao": [1], "mau_in": None}, {}) == {      # đặc tả sửa tay sai dạng: không vỡ
        "muc_dich": None, "ai_nhap": None, "ai_xem": None, "thong_tin": [], "bao_cao": [], "mau_in": []}


def test_changes_by_column_name():
    cot = [dict(c) for c in SPEC["cot"]]
    cot[0]["lua_chon"] = ["Hội trường", "Phòng họp"]                          # thêm một, bỏ một lựa chọn
    cot[1]["nhan"] = {"vi": "Ngày dùng", "en": ""}
    cot[2]["bat_buoc"] = True
    cot[3]["kieu"] = "so_thuc"
    new = {**SPEC, "cot": [*cot[:5], {"ten": "sdt", "nhan": {"vi": "Số điện thoại"}, "kieu": "chu_ngan",
                                      "bat_buoc": True}],
           "bao_cao": SPEC["bao_cao"][1:], "mau_in": [{"ten": "Giấy mời", "noi_dung": "x"}]}
    assert thay_doi(SPEC, new) == [
        "Đã đổi lựa chọn của ô «Loại phòng»: thêm Phòng họp; bỏ Phòng học",
        "Đã đổi tên ô «Ngày mượn» thành «Ngày dùng»",
        "Ô «Mã phiếu» nay bắt buộc",
        "Ô «Số người» nay là số có phần lẻ",
        "Đã thêm ô «Số điện thoại» (bắt buộc)",
        "Đã bỏ ô «Cần loa»", "Đã bỏ ô «Bắt đầu»",
        "Đã bỏ báo cáo «Lượt theo loại»",
        "Đã thêm mẫu in «Giấy mời»", "Đã bỏ mẫu in «Phiếu mượn»"]
    assert thay_doi(None, new) == [] and thay_doi(SPEC, SPEC) == []


def test_sample_rows_fit_each_kind():
    rows = du_lieu_mau(SPEC, date(2026, 12, 8))
    assert len(rows) == 5 and all(list(r) == [c["ten"] for c in SPEC["cot"]] for r in rows)
    assert [r["loai_phong"] for r in rows] == ["Hội trường", "Phòng học", "Hội trường", "Phòng học", "Hội trường"]
    assert [r["ngay_muon"] for r in rows] == ["2026-12-06", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10"]
    assert rows[0]["ma_phieu"] == "Ví d"                                       # cắt theo độ dài tối đa (4)
    assert rows[0]["bat_dau"] == "2026-12-06T08:00:00+07:00"
    assert all(isinstance(r["so_nguoi"], int) and 0 < r["so_nguoi"] < 10 for r in rows)
    assert all(isinstance(r["kinh_phi"], float) for r in rows) and [r["can_loa"] for r in rows][:2] == [True, False]
    assert du_lieu_mau(None) == [] and du_lieu_mau({"cot": None}) == [{}] * 5
