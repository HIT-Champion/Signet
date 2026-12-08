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

// #659: danh sách của trang /sinh — phân trang (limit, offset, tổng theo Content-Range), lọc một cột theo giá trị, tìm
// trong các cột chữ (or=(…ilike…) của PostgREST, chữ người gõ không đổi được cấu trúc bộ lọc), xóa một dòng (luôn
// kèm id=eq.<số>; DELETE thiếu bộ lọc không bao giờ được dựng). Cột tìm, cột lọc, bảng xóa được lấy từ mô tả API.

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

import { filterColumns, formSchema, textColumns } from '../public/openapi.js'
import { PAGE, daSua, duong, trang, yeuCau } from '../public/rest.js'

const read = (name) => JSON.parse(readFileSync(new URL(name, import.meta.url), 'utf8'))
// tham số của đường (đã giải mã, như PostgREST đọc)
const params = (path) => [...new URLSearchParams(path.split('?')[1])]

test('trang danh sách: limit, offset, khóa chính phá hòa, xin tổng số dòng; số dòng và trang trước, sau', () => {
  assert.equal(PAGE, 50)
  assert.equal(duong.rows('yeu_cau'), '/yeu_cau?order=created_at.desc&limit=50&offset=0')
  const path = duong.rows('yeu_cau', { key: 'id', offset: 50 })
  assert.equal(path, '/yeu_cau?order=created_at.desc,id.desc&limit=50&offset=50')
  assert.equal(yeuCau('tok', 'GET', path)[1].headers.Prefer, 'count=exact')
  assert.deepEqual(trang(0, 50, 120), { tu: 1, den: 50, truoc: null, sau: 50 })
  assert.deepEqual(trang(50, 50, 120), { tu: 51, den: 100, truoc: 0, sau: 100 })
  assert.deepEqual(trang(100, 20, 120), { tu: 101, den: 120, truoc: 50, sau: null })
  assert.deepEqual(trang(0, 0, 0), { tu: 0, den: 0, truoc: null, sau: null })
  assert.deepEqual(trang(0, 7, 7), { tu: 1, den: 7, truoc: null, sau: null })
  // offset lệch trang (dòng bị xóa giữa chừng): trang trước không âm
  assert.equal(trang(30, 5, 35).truoc, 0)
  // không có tổng (Content-Range "*"): còn trang sau khi trang này đầy
  assert.equal(trang(0, 50, null).sau, 50)
  assert.equal(trang(50, 10, null).sau, null)
})

test('lọc một cột theo giá trị: eq, giá trị mã hóa, bỏ khoảng trắng hai đầu; chưa chọn cột hay ô trống thì không lọc',
  () => {
    const path = duong.rows('yeu_cau', { key: 'id', cot: 'trang_thai', giaTri: ' đang xử lý ' })
    assert.ok(path.endsWith('&trang_thai=eq.%C4%91ang%20x%E1%BB%AD%20l%C3%BD'), path)
    // giá trị không chèn được tham số hay toán tử khác
    assert.deepEqual(params(duong.rows('yeu_cau', { cot: 'tieu_de', giaTri: 'a&id=gt.0' })).slice(3),
      [['tieu_de', 'eq.a&id=gt.0']])
    for (const loc of [{ cot: '', giaTri: 'xong' }, { cot: 'trang_thai', giaTri: '  ' }, {}]) {
      assert.equal(duong.rows('yeu_cau', loc), '/yeu_cau?order=created_at.desc&limit=50&offset=0', JSON.stringify(loc))
    }
  })

test('tìm trong các cột chữ: or=(cột.ilike.*chữ*); ký tự của cú pháp PostgREST thành *, không chèn được điều kiện',
  () => {
    const tim = ['tieu_de', 'noi_dung']
    const path = duong.rows('yeu_cau', { key: 'id', q: '  Máy in ', tim })
    assert.ok(path.endsWith(`&or=${encodeURIComponent('(tieu_de.ilike.*Máy in*,noi_dung.ilike.*Máy in*)')}`), path)
    // dấu phẩy, ngoặc, nháy kép, \, {} của người gõ không tách được điều kiện mới: vẫn đúng hai điều kiện ilike
    const q = 'x*,created_by.eq.y),"a"\\{b}'
    const or = params(duong.rows('yeu_cau', { q, tim })).find(([k]) => k === 'or')[1]
    assert.equal(or, '(tieu_de.ilike.*x**created_by.eq.y***a***b**,noi_dung.ilike.*x**created_by.eq.y***a***b**)')
    assert.equal(or.split(',').length, 2)
    assert.doesNotMatch(or, /["\\{}]/)
    // tìm cùng lọc: hai bộ lọc AND với nhau
    assert.deepEqual(params(duong.rows('yeu_cau', { q: 'in', tim, cot: 'trang_thai', giaTri: 'xong' })).map(([k]) => k),
      ['order', 'limit', 'offset', 'trang_thai', 'or'])
    // ô trống hay bảng không có cột chữ: không tìm
    assert.ok(!duong.rows('yeu_cau', { q: '   ', tim }).includes('or='))
    assert.ok(!duong.rows('yeu_cau', { q: 'in', tim: [] }).includes('or='))
  })

test('xóa một dòng: DELETE ?id=eq.<số> xin lại dòng đã xóa; DELETE thiếu đúng bộ lọc đó thì không gửi', () => {
  assert.equal(duong.xoa('yeu_cau', 12), '/yeu_cau?id=eq.12')
  assert.equal(duong.xoa('a&b', 3), '/a%26b?id=eq.3')
  for (const id of ['12', 0, -1, 1.5, 2 ** 60, null, undefined, '6f1c2d3e-0000-4000-8000-000000000000']) {
    assert.equal(duong.xoa('yeu_cau', id), null, String(id))
  }
  const [url, init] = yeuCau('tok', 'DELETE', duong.xoa('yeu_cau', 12))
  assert.equal(url, '/rest/v1/yeu_cau?id=eq.12')
  assert.deepEqual(init, { method: 'DELETE', cache: 'no-store',
    headers: { Authorization: 'Bearer tok', Accept: 'application/json', Prefer: 'return=representation' } })
  // lệnh xóa không bộ lọc (WAF chặn ở cổng, nhưng trang không bao giờ dựng): ném lỗi trước fetch
  for (const path of ['/yeu_cau', '/yeu_cau?', '/yeu_cau?select=id', '/yeu_cau?order=id&limit=1', '/yeu_cau?id=eq.0',
    '/yeu_cau?id=gte.1', '/yeu_cau?id=eq.1&id=not.is.null', '/yeu_cau?tieu_de=eq.x', '/yeu_cau?id=eq.1,2',
    '/yeu_cau?items.id=eq.1', '/a/b?id=eq.1', null]) {
    assert.throws(() => yeuCau('tok', 'DELETE', path), /DELETE/, String(path))
  }
  // RLS: dòng của đơn vị khác hay đã xóa thì PostgREST trả mảng rỗng, báo như 404
  assert.equal(daSua({ ok: true, data: [] }).status, 404)
  assert.deepEqual(daSua({ ok: true, data: [{ id: 12 }] }), { ok: true, data: [{ id: 12 }] })
})

test('theo mô tả API: cột tìm, cột lọc; chỉ bảng có khóa chính id số nguyên mới xóa được', () => {
  // mô tả thật của PostgREST v14 (bảng mẫu sinh.yeu_cau của make seed, id bigint identity)
  const real = formSchema(read('postgrest-v14-openapi.json'), 'yeu_cau')
  assert.equal(real.deletable, true)
  assert.deepEqual(textColumns(real.schema), ['tieu_de', 'noi_dung', 'muc_uu_tien'])
  assert.deepEqual(filterColumns(real.schema), ['tieu_de', 'noi_dung', 'muc_uu_tien', 'trang_thai', 'han'])
  // viết tay: id uuid, khóa ngoại uuid, json, mảng, số; cột ngày giờ và tên cột lạ thêm vào
  const spec = read('postgrest-openapi.json')
  Object.assign(spec.definitions.yeu_cau.properties, {
    hen_luc: { format: 'timestamp with time zone', type: 'string' },
    'Ghi chú': { format: 'text', type: 'string' },
    'a.b': { format: 'integer', type: 'integer' },
  })
  const hand = formSchema(spec, 'yeu_cau')
  assert.equal(hand.deletable, false)               // khóa chính uuid: không có nút Xóa, trang nói lý do
  assert.deepEqual(textColumns(hand.schema), ['tieu_de', 'noi_dung'])
  assert.deepEqual(filterColumns(hand.schema), ['tieu_de', 'noi_dung', 'han', 'trang_thai', 'so_luong', 'phong_id'])
  assert.equal(formSchema(spec, 'bang_phu').deletable, true)
  assert.equal(formSchema(spec, 'phong').deletable, false)
  // khóa ghép có cột id: không sửa, không xóa
  spec.definitions.phong.properties.ten.description = 'Tên phòng\n\nNote:\nThis is a Primary Key.<pk/>'
  spec.definitions.phong.properties.id = { description: 'Note:\nThis is a Primary Key.<pk/>', format: 'bigint',
    type: 'integer' }
  assert.deepEqual([formSchema(spec, 'phong').key, formSchema(spec, 'phong').deletable], [null, false])
})
