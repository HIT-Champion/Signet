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

// #664: duyệt một, hai bước trên /sinh. Trigger sinh_khung.duyet (1792281605400_sinh_duyet) là nơi kiểm thật; trang
// hiện nút đúng người (vai của bước đang chờ, không phải người tạo dòng), gửi PATCH chỉ có trang_thai, y_kien_duyet,
// ẩn Sửa, Xóa ở dòng đã có kết quả như trigger, lọc "Chờ tôi duyệt", và báo nguyên câu của trigger khi bị từ chối.

import assert from 'node:assert/strict'
import { test } from 'node:test'

import {
  CHO, DA_DUYET, TU_CHOI, buocCuaToi, coTheDuyet, dongLichSu, suaDuoc, thanDuyet, trangThai,
} from '../public/duyet.js'
import { setLocale } from '../public/i18n.js'
import { docTraLoi, duong, toi, yeuCauDuyet } from '../public/rest.js'

const BUOC = [{ vai: 'manager', nhan: { vi: 'Trưởng phòng duyệt', en: 'Manager' } },
  { vai: 'director', nhan: { vi: 'Giám đốc duyệt', en: '' } }]
const params = (path) => [...new URLSearchParams(path.split('?')[1])]

test('quyền app riêng thay vai chung: nhân viên được giao bước, trưởng khoa không tự có quyền', () => {
  const row = { trang_thai: CHO, buoc_duyet: 1, created_by: 'creator' }
  assert.equal(coTheDuyet(BUOC,row,{ vai: 'staff', nguoi: 'warehouse', steps: [1] }),true)
  assert.equal(coTheDuyet(BUOC,row,{ vai: 'manager', nguoi: 'head', steps: [] }),false)
  assert.equal(coTheDuyet(BUOC,row,{ vai: 'staff', nguoi: 'creator', steps: [1] }),false)
})

test('giá trị trạng thái trùng kiểu enum của khung CSDL', () => {
  assert.deepEqual([CHO, DA_DUYET, TU_CHOI], ['Chờ duyệt', 'Đã duyệt', 'Từ chối'])
})

test('nút Duyệt, Từ chối: đúng vai của bước đang chờ, không phải người tạo dòng, dòng còn chờ', () => {
  const row = { id: 5, trang_thai: CHO, buoc_duyet: 1, created_by: 'u-1' }
  const truongPhong = { vai: 'manager', nguoi: 'u-2' }
  const giamDoc = { vai: 'director', nguoi: 'u-3' }
  assert.equal(coTheDuyet(BUOC, row, truongPhong), true)
  assert.equal(coTheDuyet(BUOC, row, giamDoc), false)                         // chưa tới bước của giám đốc
  assert.equal(coTheDuyet(BUOC, { ...row, buoc_duyet: 2 }, giamDoc), true)
  assert.equal(coTheDuyet(BUOC, { ...row, buoc_duyet: 2 }, truongPhong), false)
  assert.equal(coTheDuyet(BUOC, row, { vai: 'manager', nguoi: 'u-1' }), false)  // người tạo không tự duyệt
  assert.equal(coTheDuyet(BUOC, row, { vai: 'staff', nguoi: 'u-4' }), false)
  assert.equal(coTheDuyet(BUOC, row, { vai: 'manager', nguoi: '' }), false)   // token không có người
  assert.equal(coTheDuyet(BUOC, row, { vai: '', nguoi: 'u-2' }), false)
  for (const done of [DA_DUYET, TU_CHOI]) {
    assert.equal(coTheDuyet(BUOC, { ...row, trang_thai: done }, truongPhong), false)
  }
})

test('dòng đã có kết quả: chỉ quản trị đơn vị sửa, xóa; dòng còn chờ, bảng không duyệt thì như cũ', () => {
  const cho = { trang_thai: CHO, buoc_duyet: 2 }
  for (const vai of ['staff', 'manager', 'director', 'tenant_admin']) assert.equal(suaDuoc(BUOC, cho, vai), true)
  for (const done of [DA_DUYET, TU_CHOI]) {
    for (const vai of ['staff', 'clerk', 'manager', 'director', '']) {
      assert.equal(suaDuoc(BUOC, { trang_thai: done }, vai), false, `${done} ${vai}`)
    }
    assert.equal(suaDuoc(BUOC, { trang_thai: done }, 'tenant_admin'), true)
    assert.equal(suaDuoc(null, { trang_thai: done }, 'staff'), true)
  }
})

test('duyệt là POST tới svc-workflow (động cơ quy trình): kết quả, kèm ý kiến khi có chữ; GET là lịch sử', () => {
  assert.deepEqual(thanDuyet(true), { ket_qua: 'duyet' })
  assert.deepEqual(thanDuyet(false, '  \n '), { ket_qua: 'tu_choi' })
  assert.deepEqual(thanDuyet(false, '  Thiếu\r\nchữ ký  '), { ket_qua: 'tu_choi', y_kien: 'Thiếu\nchữ ký' })
  const [url, init] = yeuCauDuyet('tk', 'dat_phong', 5, thanDuyet(true, 'Đồng ý'))
  assert.equal(url, '/api/workflow/sinh/duyet/dat_phong/5')
  assert.equal(init.method, 'POST')
  assert.deepEqual(JSON.parse(init.body), { ket_qua: 'duyet', y_kien: 'Đồng ý' })
  assert.equal(init.headers.Authorization, 'Bearer tk')
  const [read, get] = yeuCauDuyet('tk', 'dat_phong', 5)
  assert.equal(read, url)
  assert.equal(get.method, 'GET')
  assert.equal(get.body, undefined)
  // lỗi của svc-workflow {detail: {code, message}}: câu của trigger vẫn hiện nguyên văn
  const loi = docTraLoi(403, { detail: { code: 'forbidden', message: 'duyệt: người tạo dòng không tự duyệt' } })
  assert.deepEqual([loi.ok, loi.message], [false, 'duyệt: người tạo dòng không tự duyệt'])
})

test('lịch sử duyệt: mỗi bước một dòng, nhãn theo ngôn ngữ, đang chờ hay kết quả kèm người, ý kiến', () => {
  const gio = (iso) => `[${iso}]`
  setLocale('vi')
  assert.equal(dongLichSu(BUOC, { buoc: 1, vai: 'manager', nguoi: 'Trần B', ket_qua: 'duyet', y_kien: 'Được',
    bat_dau: 'a', xong: 'b' }, gio), 'Bước 1: Trưởng phòng duyệt — Đã duyệt bởi Trần B lúc [b] — Ý kiến: Được')
  assert.equal(dongLichSu(BUOC, { buoc: 2, vai: 'director', nguoi: null, ket_qua: null, y_kien: null,
    bat_dau: 'c', xong: null }, gio), 'Bước 2: Giám đốc duyệt — đang chờ từ [c]')
  setLocale('en')
  assert.equal(dongLichSu(BUOC, { buoc: 2, vai: 'director', nguoi: null, ket_qua: 'tu_choi', bat_dau: 'c',
    xong: 'd' }, gio, 'en'), 'Step 2: Giám đốc duyệt — Rejected by an approver at [d]')
  setLocale('vi')
})

test('lọc "Chờ tôi duyệt": dòng Chờ duyệt ở bước của vai mình, không do mình tạo', () => {
  assert.deepEqual([buocCuaToi(BUOC, 'manager'), buocCuaToi(BUOC, 'director'), buocCuaToi(BUOC, 'staff'),
    buocCuaToi(BUOC, '')], [1, 2, 0, 0])
  const path = duong.rows('dat_phong', { key: 'id', cho: { buoc: 2, nguoi: 'u-3' } })
  assert.deepEqual(params(path).filter(([k]) => ['trang_thai', 'buoc_duyet', 'created_by'].includes(k)),
    [['trang_thai', 'eq.Chờ duyệt'], ['buoc_duyet', 'eq.2'], ['created_by', 'neq.u-3']])
  // cùng tìm, lọc, trang như cũ
  const cho = { buoc: 1, nguoi: 'a&b' }
  const all = duong.rows('dat_phong', { key: 'id', offset: 50, cot: 'phong', giaTri: '3', cho })
  assert.deepEqual(params(all).map(([k]) => k),
    ['order', 'limit', 'offset', 'phong', 'trang_thai', 'buoc_duyet', 'created_by'])
  assert.equal(new URLSearchParams(all.split('?')[1]).get('created_by'), 'neq.a&b')
  assert.ok(!duong.rows('dat_phong', { key: 'id' }).includes('trang_thai'))
})

test('vai, người đọc từ claim Hasura của token; token hỏng thì rỗng', () => {
  const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url')
  const token = (claims) => `${b64({ alg: 'none' })}.${b64(claims)}.x`
  const h = { 'x-hasura-default-role': 'manager', 'x-hasura-user-id': 'u-2', 'x-hasura-tenant-id': 't' }
  assert.deepEqual(toi(token({ sub: 's', 'https://hasura.io/jwt/claims': h })), { vai: 'manager', nguoi: 'u-2' })
  assert.deepEqual(toi(token({ sub: 's' })), { vai: '', nguoi: '' })
  assert.deepEqual(toi('khong.phai.jwt'), { vai: '', nguoi: '' })
  const sai = { 'https://hasura.io/jwt/claims': { 'x-hasura-default-role': 5 } }
  assert.deepEqual(toi(token(sai)), { vai: '', nguoi: '' })
})

test('trigger từ chối: hiện nguyên câu "duyệt: …"; lỗi khác vẫn câu chung', () => {
  const tu = docTraLoi(403, { code: '42501', message: 'duyệt: người tạo dòng không tự duyệt' })
  assert.deepEqual([tu.ok, tu.status, tu.code, tu.message],
    [false, 403, '42501', 'duyệt: người tạo dòng không tự duyệt'])
  assert.equal(docTraLoi(400, { code: 'P0001', message: 'duyệt: dòng đã có kết quả' }).message,
    'duyệt: dòng đã có kết quả')
  assert.equal(docTraLoi(400, { code: '23514', message: 'new row violates check constraint "x"' }).message,
    'Dữ liệu bị cơ sở dữ liệu từ chối: kiểm tra lại các ô.')
  assert.equal(docTraLoi(403, { code: '42501', message: 'permission denied for table x' }).message,
    'Tài khoản này không được làm việc đó với bảng này.')
})

test('nhãn trạng thái: bước N/M và nhãn bước theo ngôn ngữ; thiếu nhãn tiếng Anh thì dùng tiếng Việt', () => {
  const row = { trang_thai: CHO, buoc_duyet: 1 }
  assert.deepEqual(trangThai(BUOC, row, 'vi'), { lop: 'nhan-cho', chu: 'Chờ duyệt — bước 1/2: Trưởng phòng duyệt' })
  assert.deepEqual(trangThai(BUOC, { trang_thai: DA_DUYET, buoc_duyet: 2 }), { lop: 'nhan-dong-y', chu: 'Đã duyệt' })
  assert.deepEqual(trangThai(BUOC, { trang_thai: TU_CHOI, buoc_duyet: 1 }), { lop: 'nhan-tu-choi', chu: 'Từ chối' })
  try {
    setLocale('en')
    assert.equal(trangThai(BUOC, row, 'en').chu, 'Pending — step 1 of 2: Manager')
    assert.equal(trangThai(BUOC, { ...row, buoc_duyet: 2 }, 'en').chu, 'Pending — step 2 of 2: Giám đốc duyệt')
  } finally {
    setLocale('vi')
  }
})
