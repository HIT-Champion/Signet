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

// #663: luật cột của bảng tạo bằng sinh_tao.tao vào form /sinh. Chú thích cột có dòng "luat: {json}"
// (1792281605200_sinh_luat_cot), chú thích bảng có dòng "duyet: {json}" (1792281605400_sinh_duyet); mô tả API dưới
// đây dựng tay theo đúng dạng PostgREST ghi các cột đó.

import assert from 'node:assert/strict'
import { test } from 'node:test'

import { DUYET, cotNhan, dongMay, formSchema, ganLienKet, loiSau, note } from '../public/openapi.js'
import { checkSchema, fields, formErrors, mountForm, summary } from '../public/schema-form.js'

const PK = { description: 'Note:\nThis is a Primary Key.<pk/>', format: 'int64', type: 'integer' }
const STD = {
  tenant_id: { format: 'uuid', type: 'string' },
  created_by: { format: 'text', type: 'string' },
  created_at: { default: 'now()', format: 'timestamp with time zone', type: 'string' },
}
const TS = 'timestamp with time zone'
const BUOC = [{ vai: 'manager', nhan: { vi: 'Trưởng phòng duyệt', en: 'Manager' } },
  { vai: 'director', nhan: { vi: 'Giám đốc duyệt', en: '' } }]

function spec() {
  return {
    definitions: {
      phong_hop: {
        description: 'Phòng họp\nen: Meeting rooms',
        properties: {
          id: PK,
          ten: { description: 'Tên phòng\nen: Room', format: 'character varying', maxLength: 100, type: 'string' },
          ...STD,
        },
        required: ['id', 'ten', 'tenant_id', 'created_by', 'created_at'],
      },
      dat_phong: {
        description: `Đặt phòng\nen: Bookings\nduyet: ${JSON.stringify({ buoc: BUOC })}\nĐặt phòng họp của đơn vị.`,
        properties: {
          id: PK,
          phong: { description: 'Phòng\nen: Room\nluat: {"kieu": "lien_ket", "bang_lien_ket": "phong_hop"}',
            format: 'int64', type: 'integer' },
          phong_phu: { description: 'Phòng dự phòng\nluat: {"kieu": "lien_ket", "bang_lien_ket": "phong_hop"}',
            format: 'int64', type: 'integer' },
          thiet_bi: {
            description: 'Thiết bị\nluat: {"kieu": "nhieu_lua_chon", "lua_chon": ["Máy chiếu", "Loa", "Bảng"]}',
            format: 'text[]', items: { type: 'string' }, type: 'array' },
          do_an: { description: 'Đồ ăn\nluat: {"kieu": "nhieu_lua_chon", "lua_chon": ["Trà", "Bánh"]}',
            format: 'text[]', items: { type: 'string' }, type: 'array' },
          so_nguoi: { default: 10, description: 'Số người\nluat: {"mac_dinh": 10, "toi_da": 50, "toi_thieu": 1}',
            format: 'int64', type: 'integer' },
          ngay: { default: "((now() AT TIME ZONE 'Asia/Ho_Chi_Minh'::text))::date",
            description: 'Ngày họp\nluat: {"mac_dinh": "hom_nay"}', format: 'date', type: 'string' },
          den_ngay: { description: 'Đến ngày\nluat: {"sau_cot": "ngay"}', format: 'date', type: 'string' },
          bat_dau: { default: 'now()', description: 'Bắt đầu\nluat: {"mac_dinh": "bay_gio"}', format: TS,
            type: 'string' },
          ket_thuc: { description: 'Kết thúc\nluat: {"sau_cot": "bat_dau"}', format: TS, type: 'string' },
          ghi_chu: { default: 'hom_nay', description: 'Ghi chú\nluat: {"mac_dinh": "hom_nay"}',
            format: 'character varying', maxLength: 200, type: 'string' },
          trang_thai: { default: 'Chờ duyệt', description: 'Trạng thái\nen: Status',
            enum: ['Chờ duyệt', 'Đã duyệt', 'Từ chối'], format: 'sinh.dat_phong_trang_thai', type: 'string' },
          buoc_duyet: { default: 1, description: 'Bước duyệt\nen: Approval step', format: 'smallint', type: 'integer' },
          y_kien_duyet: { description: 'Ý kiến duyệt\nen: Approval note', format: 'character varying',
            maxLength: 1000, type: 'string' },
          nguoi_duyet: { description: 'Người duyệt\nen: Approver', format: 'text', type: 'string' },
          luc_duyet: { description: 'Lúc duyệt\nen: Approved at', format: TS, type: 'string' },
          ...STD,
        },
        required: ['id', 'phong', 'thiet_bi', 'trang_thai', 'buoc_duyet', 'tenant_id', 'created_by', 'created_at'],
      },
    },
  }
}

test('dòng luat:, duyet: đọc ra JSON; không có, hỏng, không phải đối tượng thì null; note() vẫn bỏ khỏi gợi ý', () => {
  const s = spec().definitions.dat_phong
  assert.deepEqual(dongMay(s.properties.so_nguoi.description, 'luat'), { mac_dinh: 10, toi_da: 50, toi_thieu: 1 })
  assert.deepEqual(dongMay(s.description, 'duyet'), { buoc: BUOC })
  assert.equal(dongMay(s.description, 'luat'), null)
  assert.deepEqual(note(s.description), { label: 'Đặt phòng', en: 'Bookings', help: 'Đặt phòng họp của đơn vị.' })
  for (const bad of ['Số\nluat: {"toi_da": 5', 'Số\nluat: [1, 2]', 'Số\nluat: 5', 'Số\nluat:', 'Số', null, undefined]) {
    assert.equal(dongMay(bad, 'luat'), null, String(bad))
  }
  // "luat:" giữa câu của người viết không phải dòng luật
  assert.equal(dongMay('Ghi chú\nXem luat: {"a": 1}', 'luat'), null)
})

test('ô theo luật: chọn nhiều, giới hạn số, mặc định, cặp ngày, ô liên kết; cột duyệt không có ô', () => {
  const form = formSchema(spec(), 'dat_phong', '2026-12-08')
  const { schema } = form
  const p = schema.properties
  assert.doesNotThrow(() => checkSchema(schema))
  assert.deepEqual(schema['x-moc-order'],
    ['phong', 'phong_phu', 'thiet_bi', 'do_an', 'so_nguoi', 'ngay', 'den_ngay', 'bat_dau', 'ket_thuc', 'ghi_chu'])
  for (const name of DUYET) assert.ok(!Object.hasOwn(p, name), name)
  assert.deepEqual(form.duyet, BUOC)
  // chọn nhiều: ô đánh dấu theo lua_chon, không trùng; bắt buộc thì ít nhất một, không bắt buộc thì để trống được
  assert.deepEqual(p.thiet_bi, { type: 'array', items: { type: 'string', enum: ['Máy chiếu', 'Loa', 'Bảng'] },
    uniqueItems: true, minItems: 1, 'x-moc-ui': { label: 'Thiết bị' } })
  assert.deepEqual(p.do_an.type, ['array', 'null'])
  assert.ok(!Object.hasOwn(p.do_an, 'minItems'))
  // số: minimum, maximum, mặc định điền sẵn
  assert.deepEqual([p.so_nguoi.minimum, p.so_nguoi.maximum, p.so_nguoi.default], [1, 50, 10])
  // "hom_nay" của ô ngày là hôm nay; "bay_gio" để trống (CSDL ghi giờ lưu); "hom_nay" của ô chữ là chữ
  assert.equal(p.ngay.default, '2026-12-08')
  assert.ok(!Object.hasOwn(p.bat_dau, 'default'))
  assert.equal(p.ghi_chu.default, 'hom_nay')
  // sau_cot: hai ô ngày thành x-moc-range của schema-form.js; có ô ngày giờ thì trang tự kiểm (sau)
  assert.deepEqual(schema['x-moc-range'], [['ngay', 'den_ngay']])
  assert.deepEqual(form.sau, [['bat_dau', 'ket_thuc']])
  // liên kết: ô số chờ trang nạp dòng đích
  assert.equal(p.phong['x-moc-lien-ket'], 'phong_hop')
  assert.equal(p.phong.type, 'integer')
  assert.deepEqual(p.phong_phu.type, ['integer', 'null'])
  assert.deepEqual(schema.required, ['phong', 'thiet_bi'])

  const by = Object.fromEntries(fields(schema).map((f) => [f.name, f]))
  assert.equal(by.thiet_bi.widget, 'checkboxes')
  assert.equal(by.so_nguoi.widget, 'number')
  assert.equal(by.bat_dau.widget, 'datetime')
  // bộ kiểm của form: ít nhất một, không trùng, ngoài giới hạn, ngày đến trước ngày đi
  const ok = { phong: 1, thiet_bi: ['Loa'], so_nguoi: 10, ngay: '2026-12-08', den_ngay: '2026-12-09' }
  assert.deepEqual(formErrors(schema, ok), {})
  assert.deepEqual(formErrors(schema, { ...ok, thiet_bi: [] }), { thiet_bi: 'minItems' })
  assert.deepEqual(formErrors(schema, { ...ok, thiet_bi: ['Loa', 'Loa'] }), { thiet_bi: 'uniqueItems' })
  assert.deepEqual(formErrors(schema, { ...ok, thiet_bi: ['Ghế'] }), { thiet_bi: 'enum' })
  assert.deepEqual(formErrors(schema, { ...ok, so_nguoi: 51 }), { so_nguoi: 'maximum' })
  assert.deepEqual(formErrors(schema, { ...ok, so_nguoi: 0 }), { so_nguoi: 'minimum' })
  assert.deepEqual(formErrors(schema, { ...ok, den_ngay: '2026-12-07' }), { den_ngay: 'x-moc-range' })

  // bảng không có dòng duyet: thì cột trang_thai là cột thường, duyet null, sau rỗng
  const plain = spec()
  plain.definitions.dat_phong.description = 'Đặt phòng'
  const f2 = formSchema(plain, 'dat_phong', '2026-12-08')
  assert.equal(f2.duyet, null)
  assert.ok(Object.hasOwn(f2.schema.properties, 'trang_thai'))
  // dòng duyet: hỏng thì như không có
  plain.definitions.dat_phong.description = 'Đặt phòng\nduyet: {"buoc": "manager"}'
  assert.equal(formSchema(plain, 'dat_phong').duyet, null)
  assert.deepEqual(formSchema(spec(), 'phong_hop').sau, [])
})

// DOM giả vừa đủ cho mountForm (như tests/openapi.test.js)
function fakeDocument() {
  const doc = {
    createElement: (tag) => ({
      tag, children: [], attrs: {}, on: {}, textContent: '', ownerDocument: doc,
      append(...nodes) { this.children.push(...nodes) },
      prepend(...nodes) { this.children.unshift(...nodes) },
      replaceChildren(...nodes) { this.children = nodes },
      setAttribute(name, value) { this.attrs[name] = String(value) },
      removeAttribute(name) { delete this.attrs[name] },
      addEventListener(type, fn) { this.on[type] = fn },
      focus() {},
    }),
  }
  return doc
}
const nodes = (node) => (typeof node === 'string' ? [] : [node, ...node.children.flatMap(nodes)])
const text = (node) => (typeof node === 'string' ? node : node.textContent + node.children.map(text).join(''))

test('ô liên kết thành ô chọn theo dòng đích đã nạp; id đang dùng mà danh sách thiếu vẫn giữ; hiện nhãn', () => {
  const s = spec()
  assert.equal(cotNhan(s, 'phong_hop'), 'ten')
  assert.equal(cotNhan(s, 'khong_co'), null)
  const { schema } = formSchema(s, 'dat_phong', '2026-12-08')
  // chưa nạp: giữ ô số
  ganLienKet(schema, new Map(), [], '—')
  assert.ok(!Object.hasOwn(schema.properties.phong, 'enum'))
  // bảng đích chưa có dòng nào, danh sách cũng không có: vẫn ô số (enum rỗng làm hỏng schema)
  ganLienKet(schema, new Map([['phong_hop', []]]), [], '—')
  assert.ok(!Object.hasOwn(schema.properties.phong, 'enum'))

  const dich = new Map([['phong_hop', [{ id: 1, nhan: 'P.101' }, { id: 2, nhan: 'P.202' }]]])
  ganLienKet(schema, dich, [{ phong: 7, phong_phu: null }, { phong: 1 }], '—')
  assert.deepEqual(schema.properties.phong.enum, [1, 2, 7])
  assert.deepEqual(schema.properties.phong['x-moc-ui'].options, { 1: 'P.101', 2: 'P.202', 7: '#7' })
  assert.equal(schema.properties.phong['x-moc-ui'].label.en, 'Room')
  // không bắt buộc: thêm null để giá trị trống qua bộ kiểm enum
  assert.deepEqual(schema.properties.phong_phu.enum, [1, 2, null])
  assert.doesNotThrow(() => checkSchema(schema))
  const by = Object.fromEntries(fields(schema).map((f) => [f.name, f]))
  assert.equal(by.phong.widget, 'select')
  assert.deepEqual(by.phong.options.map((o) => o.label), ['P.101', 'P.202', '#7'])
  const ok = { phong: 2, thiet_bi: ['Loa'], phong_phu: null }
  assert.deepEqual(formErrors(schema, ok), {})
  assert.deepEqual(formErrors(schema, { ...ok, phong: 9 }), { phong: 'enum' })

  // dòng mới: mặc định điền sẵn; ô ngày giờ "bay_gio" trống nên không gửi, CSDL ghi giờ lưu
  const moi = mountForm(fakeDocument().createElement('div'), schema, { idPrefix: 'moi-' }).values()
  assert.deepEqual([moi.so_nguoi, moi.ngay, moi.ghi_chu, Object.hasOwn(moi, 'bat_dau')], [10, '2026-12-08', 'hom_nay',
    false])
  // form sửa của dòng đang trỏ tới phòng 7: giữ đúng giá trị, không thành trống
  const box = fakeDocument().createElement('div')
  const row = { id: 5, phong: 7, thiet_bi: ['Máy chiếu', 'Bảng'], so_nguoi: 12, phong_phu: null }
  const handle = mountForm(box, schema, { values: row, idPrefix: 'sua-' })
  assert.equal(handle.values().phong, 7)
  assert.deepEqual(handle.values().thiet_bi, ['Máy chiếu', 'Bảng'])
  // ô chọn nhiều là ba ô đánh dấu trong một fieldset
  const set = nodes(box).find((n) => n.tag === 'fieldset' && text(n).startsWith('Thiết bị'))
  assert.equal(nodes(set).filter((n) => n.type === 'checkbox').length, 3)
  // danh sách: chọn nhiều nối bằng dấu phẩy, liên kết hiện nhãn của dòng đích
  const shown = Object.fromEntries(summary(schema, row).map((r) => [r.name, r.value]))
  assert.equal(shown.thiet_bi, 'Máy chiếu, Bảng')
  assert.equal(shown.phong, '#7')
  assert.equal(Object.fromEntries(summary(schema, { phong: 1 }).map((r) => [r.name, r.value])).phong, 'P.101')
})

test('cặp sau_cot có ô ngày giờ: trang báo khi ô sau trước ô kia, so như CSDL; thiếu một ô thì không báo', () => {
  const sau = [['bat_dau', 'ket_thuc']]
  assert.deepEqual(loiSau(sau, { bat_dau: '2026-12-08T09:00:00+07:00', ket_thuc: '2026-12-08T08:59:00+07:00' }),
    { ket_thuc: 'x-moc-sau' })
  assert.deepEqual(loiSau(sau, { bat_dau: '2026-12-08T09:00:00+07:00', ket_thuc: '2026-12-08T09:00:00+07:00' }), {})
  // khác múi giờ: so thời điểm, không so chữ
  assert.deepEqual(loiSau(sau, { bat_dau: '2026-12-08T09:00:00+07:00', ket_thuc: '2026-12-08T02:30:00+00:00' }), {})
  for (const data of [{}, { bat_dau: '2026-12-08T09:00:00+07:00' }, { ket_thuc: null, bat_dau: 'x' }]) {
    assert.deepEqual(loiSau(sau, data), {})
  }
  // ô ngày so với ô ngày giờ: ngày là 0 giờ UTC (múi giờ phiên của CSDL)
  assert.deepEqual(loiSau([['ngay', 'luc']], { ngay: '2026-12-08', luc: '2026-12-08T06:59:00+07:00' }),
    { luc: 'x-moc-sau' })
  assert.deepEqual(loiSau([['ngay', 'luc']], { ngay: '2026-12-08', luc: '2026-12-08T07:00:00+07:00' }), {})
})
