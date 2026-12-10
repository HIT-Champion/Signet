// Copyright 2026 Signet Team
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.
//
// SPDX-License-Identifier: Apache-2.0

// Duyệt một, hai bước của bảng sinh (#664). Trigger sinh_khung.duyet (migration 1792281605400_sinh_duyet) là nơi kiểm
// thật; trang chỉ hiện nút cho đúng người, dựng thân yêu cầu duyệt và chép luật "dòng đã có kết quả" để ẩn nút Sửa,
// Xóa. Duyệt đi qua động cơ quy trình (svc-workflow, quy trình Flowable sinh-duyet): svc-workflow ghi bằng token của
// người duyệt rồi hoàn thành việc; lịch sử duyệt đọc từ Flowable. Hàm thuần, chữ lấy từ i18n.js: test bằng node --test.

import { t } from './i18n.js'
import { multiLine } from './schema-form.js'

// giá trị kiểu sinh.<bảng>_trang_thai, viết bằng \u vì chuỗi trong mã không có chữ có dấu (tests/i18n.test.js)
export const CHO = 'Ch\u1edd duy\u1ec7t'
export const DA_DUYET = '\u0110\u00e3 duy\u1ec7t'
export const TU_CHOI = 'T\u1eeb ch\u1ed1i'

/** Bước (đếm từ 1) do vai này duyệt; vai không duyệt bước nào thì 0. Hai bước không cùng vai (vai_trung). */
export const buocCuaToi = (duyet, vai) => (vai ? duyet.findIndex((b) => b.vai === vai) + 1 : 0)

/** Hiện nút Duyệt, Từ chối: dòng còn chờ, bước đang chờ là của vai mình, mình không phải người tạo dòng. */
export function coTheDuyet(duyet, row, toi) {
  return row.trang_thai === CHO && (toi.steps ? toi.steps.includes(row.buoc_duyet) : Boolean(toi.vai) && duyet[row.buoc_duyet - 1]?.vai === toi.vai)
    && Boolean(toi.nguoi) && row.created_by !== toi.nguoi
}

/** Hiện nút Sửa, Xóa (như trigger): bảng không có duyệt, dòng còn chờ, hoặc quản trị đơn vị. */
export const suaDuoc = (duyet, row, vai) => !duyet || row.trang_thai === CHO || vai === 'tenant_admin'

/** Thân POST /api/workflow/sinh/duyet/<bảng>/<id> của một lần duyệt: kết quả, kèm ý kiến khi có chữ. */
export function thanDuyet(dongY, yKien = '') {
  const y = multiLine(yKien)
  return { ket_qua: dongY ? 'duyet' : 'tu_choi', ...(y ? { y_kien: y } : {}) }
}

/** Một bước trong lịch sử duyệt (GET cùng đường, từ Flowable) → dòng chữ: bước, nhãn bước, người, kết quả hay đang
 *  chờ, ý kiến. ngayGio: hàm định dạng giờ của trang. */
export function dongLichSu(duyet, b, ngayGio, lang = 'vi') {
  const nhan = duyet[b.buoc - 1]?.nhan
  const label = nhan?.[lang] || nhan?.vi || b.vai || ''
  const ketQua = { duyet: 'approval.approved', tu_choi: 'approval.rejected' }[b.ket_qua]
  const parts = [t('approval.stepOf', { step: b.buoc, label })]
  parts.push(ketQua ? t('approval.by', { result: t(ketQua), name: b.nguoi || t('approval.someone'),
    time: b.xong ? ngayGio(b.xong) : '' }) : t('approval.waiting', { time: b.bat_dau ? ngayGio(b.bat_dau) : '' }))
  if (b.y_kien) parts.push(t('approval.note', { text: b.y_kien }))
  return parts.join(' — ')
}

/** Nhãn trạng thái của dòng → {lop (lớp CSS), chu}. Còn chờ thì kèm bước N/M và nhãn bước theo lang. */
export function trangThai(duyet, row, lang = 'vi') {
  if (row.trang_thai === DA_DUYET) return { lop: 'nhan-dong-y', chu: t('approval.approved') }
  if (row.trang_thai === TU_CHOI) return { lop: 'nhan-tu-choi', chu: t('approval.rejected') }
  const b = duyet[row.buoc_duyet - 1]
  const label = b?.nhan?.[lang] || b?.nhan?.vi || b?.vai || ''
  return { lop: 'nhan-cho', chu: t('approval.pending', { step: row.buoc_duyet, total: duyet.length, label }) }
}
