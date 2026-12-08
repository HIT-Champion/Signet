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

// Đổi mô tả API mà PostgREST tự sinh (GET /rest/v1/, Swagger 2.0) ra JSON Schema cho schema-form.js (#560). Bảng
// tạo trong Studio ở schema sinh thành một ứng dụng: COMMENT ON TABLE là tên, COMMENT ON COLUMN là nhãn ô. Thêm cột
// thì ô nhập hiện ngay, không sửa mã. Hàm thuần, không đụng trình duyệt: test bằng node --test.

// Cột khung CSDL tự thêm vào mọi bảng; người gọi không ghi được nên không có ô
export const STANDARD = new Set(['tenant_id', 'created_by', 'created_at'])
// schema-form.js báo lỗi lúc nạp với định dạng khác hai cái này; PostgREST ghi tên kiểu PostgreSQL vào format
const FORMATS = new Set(['date', 'uuid'])
const TYPES = new Set(['string', 'integer', 'number', 'boolean'])
// json, jsonb: PostgREST không ghi type; giá trị là JSON bất kỳ
const ANY_JSON = ['object', 'array', 'string', 'number', 'boolean']
// ô theo kiểu cột (#303): schema-form.js chỉ vẽ các ô này khi x-moc-ui.widget ghi rõ
const WIDGET = {
  text: 'textarea',
  'timestamp with time zone': 'datetime',
  'timestamp without time zone': 'datetime',
  json: 'json',
  jsonb: 'json',
}

/**
 * Chú thích (COMMENT) của bảng hay cột, bỏ phần "Note: … <pk/> <fk …/>" PostgREST nối vào. Dòng đầu là nhãn tiếng
 * Việt, một dòng "en: …" là nhãn tiếng Anh (rỗng nếu không có), các dòng còn lại là gợi ý. Dòng "luat: {…}", "duyet:
 * {…}" (luật cột, bước duyệt do sinh_tao.tao ghi, #663, #664) là JSON cho máy, không vào gợi ý.
 */
export function note(description) {
  const text = String(description ?? '').replace(/(?:^|\n\n)Note:\n[\s\S]*$/, '').replace(/<(?:pk|fk)\b[^>]*\/>/g, '')
  const [first = '', ...rest] = text.trim().split('\n')
  const en = rest.find((line) => /^en:/.test(line.trim()))
  return {
    label: first.trim(),
    en: en === undefined ? '' : en.trim().slice(3).trim(),
    help: rest.filter((line) => line !== en && !/^(?:luat|duyet):/.test(line.trim())).join('\n').trim(),
  }
}

const isMap = (v) => v !== null && typeof v === 'object' && !Array.isArray(v)

/** JSON của dòng "<ten>: {…}" trong chú thích (ten: 'luat' của cột, 'duyet' của bảng, #663, #664); không có, không
 *  phải đối tượng JSON thì null. note() bỏ các dòng này khỏi gợi ý. */
export function dongMay(description, ten) {
  const line = String(description ?? '').split('\n').map((l) => l.trim()).find((l) => l.startsWith(`${ten}:`))
  if (!line) return null
  try {
    const v = JSON.parse(line.slice(ten.length + 1))
    return isMap(v) ? v : null
  } catch {
    return null
  }
}

// nhãn hai thứ tiếng cho schema-form.js ({vi, en}); không có dòng en thì chuỗi như cũ
const bilingual = ({ label, en }) => (en ? { vi: label, en } : label)
const chuoi = (v) => (Array.isArray(v) && v.length && v.every((x) => typeof x === 'string') ? [...v] : null)
// Cột khung thêm vào bảng có dòng "duyet:" (1792281605400_sinh_duyet): đổi bằng nút Duyệt, Từ chối, không có ô
export const DUYET = new Set(['trang_thai', 'buoc_duyet', 'y_kien_duyet', 'nguoi_duyet', 'luc_duyet'])

// Giá trị enum của phần tử mảng. PostgREST chỉ ghi items.type cho cột mảng, không ghi enum (pg_enum tra theo kiểu
// mảng): lấy từ cột thường có cùng kiểu enum ở bảng bất kỳ. Không thấy thì null, cột thành ô chỉ đọc
function arrayEnum(spec, p) {
  if (Array.isArray(p.items?.enum) && p.items.enum.length) return [...p.items.enum]
  const type = typeof p.format === 'string' && p.format.endsWith('[]') ? p.format.slice(0, -2) : ''
  for (const def of Object.values(spec.definitions)) {
    for (const q of Object.values(def?.properties ?? {})) {
      if (type && q?.format === type && Array.isArray(q.enum) && q.enum.length) return [...q.enum]
    }
  }
  return null
}

const isKey = (prop) => /<pk\/>/.test(String(prop?.description ?? ''))

// PostgREST v14 ghi COMMENT ON TABLE ở definitions.<bảng>.description, và tách đôi ở paths./<bảng>.get: dòng đầu là
// summary, phần sau là description
function tableNote(spec, table) {
  const get = spec?.paths?.[`/${table}`]?.get
  return spec.definitions[table]?.description || [get?.summary, get?.description].filter(Boolean).join('\n')
}

/**
 * Các ứng dụng: bảng có COMMENT ON TABLE, xếp theo tên. Bảng không chú thích là bảng phụ, không lên menu. Tên theo
 * lang: tiếng Anh là dòng "en: …" của chú thích, không có thì tên tiếng Việt.
 */
export function apps(spec, lang = 'vi') {
  return Object.keys(spec?.definitions ?? {})
    .map((table) => ({ table, ...note(tableNote(spec, table)) }))
    .filter((a) => a.label)
    .map(({ table, label, en, help }) => ({ table, title: (lang === 'en' && en) || label, help }))
    .sort((a, b) => a.title.localeCompare(b.title, lang))
}

/**
 * Schema cho schema-form.js từ definitions.<bảng>: { schema, key, deletable, duyet, sau } (key: tên cột khóa chính để
 * sửa bằng PATCH, null nếu không có; deletable: trang xóa được dòng; duyet, sau: xem dưới). Không có bảng thì null.
 *  - Bỏ cột chuẩn, khóa chính một cột, cột kiểu lạ.
 *  - Ô theo kiểu cột: text nhiều dòng, timestamp/timestamptz chọn ngày giờ, json/jsonb nhiều dòng kiểm JSON, mảng
 *    enum nhiều ô đánh dấu, mảng khác chỉ đọc (không bắt buộc, không gửi).
 *  - Khóa chính nhiều cột: các cột đó là dữ liệu người dùng nhập nên vẫn có ô; key null, tức là không sửa được.
 *  - Bắt buộc: NOT NULL mà không có giá trị mặc định. Có mặc định thì để trống, CSDL tự điền.
 *  - Được để trống (gửi null): cột không bắt buộc, không có mặc định.
 *  - Nhãn, tên form hai thứ tiếng khi chú thích có dòng "en: …".
 *  - Luật cột (dòng "luat:", #663): chọn nhiều thành ô đánh dấu theo lua_chon, không trùng, bắt buộc thì ít nhất một;
 *    toi_thieu, toi_da thành minimum, maximum; mac_dinh điền sẵn ở dòng mới ("hom_nay" của ô ngày là homNay,
 *    "bay_gio" để trống: CSDL ghi giờ lưu); sau_cot giữa hai ô ngày thành x-moc-range, có ô ngày giờ thì vào sau
 *    (trang kiểm bằng loiSau); lien_ket ghi bảng đích ở x-moc-lien-ket (trang nạp dòng đích rồi gọi ganLienKet).
 *  - Bảng có dòng "duyet:" (#664) và cột duyệt: duyet là các bước [{vai, nhan}], cột duyệt không có ô; không thì null.
 */
export function formSchema(spec, table, homNay = new Date(Date.now() + 7 * 3600_000).toISOString().slice(0, 10)) {
  const def = spec?.definitions?.[table]
  if (!def) return null
  const props = def.properties ?? {}
  const listed = new Set(def.required ?? [])
  const keys = Object.keys(props).filter((name) => isKey(props[name]))
  // shortcut: PATCH lọc theo một cột, nên khóa ghép thì không sửa; cần thì lọc theo đủ các cột của khóa
  const key = keys.length === 1 ? keys[0] : null
  const buoc = dongMay(tableNote(spec, table), 'duyet')?.buoc
  const duyet = Array.isArray(buoc) && buoc.length && buoc.every((b) => isMap(b) && typeof b.vai === 'string')
    && props.trang_thai && props.buoc_duyet ? buoc : null
  const properties = {}
  const required = []
  const sauCot = []
  for (const [name, p] of Object.entries(props)) {
    if (STANDARD.has(name) || name === key || (duyet && DUYET.has(name))) continue
    const json = p?.format === 'json' || p?.format === 'jsonb'
    const array = p?.type === 'array'
    if (!json && !array && !TYPES.has(p?.type)) continue
    const luat = dongMay(p.description, 'luat') ?? {}
    const nhieu = luat.kieu === 'nhieu_lua_chon' && chuoi(luat.lua_chon)
    const choices = array ? nhieu || arrayEnum(spec, p) : null
    const readonly = array && !choices
    const hasDefault = Object.hasOwn(p, 'default')
    // shortcut: ô chọn không bắt buộc không có null trong enum (sẽ thành một lựa chọn "null"), nên sửa không xóa về
    // trống được; cần thì thêm x-moc-ui.options cho null
    const nullable = !listed.has(name) && !hasDefault && !Array.isArray(p.enum)
    const type = json ? ANY_JSON : p.type
    const out = { type: nullable ? [type, 'null'].flat() : type }
    if (choices) out.items = { type: 'string', enum: choices }
    if (array && nhieu) out.uniqueItems = true
    if (array && nhieu && listed.has(name)) out.minItems = 1
    if (Array.isArray(p.enum) && p.enum.length) out.enum = [...p.enum]
    if (FORMATS.has(p.format)) out.format = p.format
    if (Number.isInteger(p.maxLength) && p.maxLength >= 0) out.maxLength = p.maxLength
    const so = p.type === 'integer' || p.type === 'number'
    if (so && Number.isFinite(luat.toi_thieu)) out.minimum = luat.toi_thieu
    if (so && Number.isFinite(luat.toi_da)) out.maximum = luat.toi_da
    const md = luat.mac_dinh
    if (md !== undefined && !(md === 'bay_gio' && WIDGET[p.format] === 'datetime')) {
      out.default = md === 'hom_nay' && p.format === 'date' ? homNay : md
    }
    if (typeof luat.sau_cot === 'string') sauCot.push([luat.sau_cot, name])
    if (luat.kieu === 'lien_ket' && typeof luat.bang_lien_ket === 'string') out['x-moc-lien-ket'] = luat.bang_lien_ket
    const text = note(p.description)
    const ui = {}
    const widget = readonly ? 'readonly' : out.enum ? undefined : WIDGET[p.format]
    if (widget) ui.widget = widget
    if (text.label) ui.label = bilingual(text)
    if (text.help) ui.help = text.help
    if (Object.keys(ui).length) out['x-moc-ui'] = ui
    properties[name] = out
    if (listed.has(name) && !hasDefault && !readonly) required.push(name)
  }
  const title = note(def.description)
  const schema = { type: 'object', title: title.label || table, properties, 'x-moc-order': Object.keys(properties) }
  if (title.en) schema['x-moc-title'] = bilingual(title)
  if (required.length) schema.required = required
  const cap = sauCot.filter((c) => c.every((n) => Object.hasOwn(properties, n)))
  const ngay = cap.filter((c) => c.every((n) => properties[n].format === 'date'))
  if (ngay.length) schema['x-moc-range'] = ngay
  // #659: trang chỉ xóa bằng id=eq.<số> (duong.xoa), nên cần khóa chính là cột id kiểu số nguyên (mặc định của Studio)
  return { schema, key, deletable: key === 'id' && props.id.type === 'integer', duyet,
    sau: cap.filter((c) => !ngay.includes(c)) }
}

// Tên cột đi thẳng vào tham số của PostgREST (#659): chữ thường không dấu, số, "_"; dấu phẩy, chấm, ngoặc trong tên
// làm đổi cấu trúc bộ lọc
const TEN_COT = /^[a-z_][a-z0-9_]*$/
const kieu = (p) => [p.type].flat().filter((x) => x !== 'null')

/** Cột ô Tìm so bằng ilike (#659): cột chữ của form (string, không enum, không date, uuid, không ô ngày giờ). */
export function textColumns(schema) {
  return Object.entries(schema.properties).filter(([name, p]) => TEN_COT.test(name) && kieu(p).join() === 'string'
    && !p.enum && !p.format && p['x-moc-ui']?.widget !== 'datetime').map(([name]) => name)
}

/** Cột lọc được bằng eq (#659): bỏ json, mảng, ngày giờ (khớp tới từng phần giây nên lọc theo giá trị vô ích). */
export function filterColumns(schema) {
  return Object.entries(schema.properties).filter(([name, p]) => TEN_COT.test(name)
    && !kieu(p).some((x) => x === 'object' || x === 'array') && p['x-moc-ui']?.widget !== 'datetime')
    .map(([name]) => name)
}

/** Cột nhãn của bảng đích một ô liên kết (#663): cột chữ đầu tiên của form; không có thì null (ô chọn hiện #id). */
export function cotNhan(spec, table) {
  const form = formSchema(spec, table)
  return form ? (textColumns(form.schema)[0] ?? null) : null
}

/**
 * Ô liên kết (x-moc-lien-ket) thành ô chọn khi trang đã nạp dòng của bảng đích (dich: Map bảng → [{id, nhan}]): enum
 * là các id, nhãn theo id. id đang có ở rows (dòng trong danh sách) mà danh sách nạp về thiếu thì vẫn thêm, nhãn
 * "#id", để lưu dòng đang sửa không làm mất liên kết. Cột để trống được thì thêm null (nhãn rong) cho bộ kiểm enum.
 * Chưa nạp hay không có id nào thì giữ ô số. Sửa schema tại chỗ.
 */
export function ganLienKet(schema, dich, rows = [], rong = '') {
  for (const [name, p] of Object.entries(schema.properties)) {
    const list = dich.get(p['x-moc-lien-ket'])
    if (!list) continue
    const nhan = new Map(list.map((r) => [r.id, r.nhan]))
    for (const r of rows) if (Number.isSafeInteger(r?.[name]) && !nhan.has(r[name])) nhan.set(r[name], `#${r[name]}`)
    if (!nhan.size) continue
    const trong = [p.type].flat().includes('null') ? [[null, rong]] : []
    p.enum = [...nhan.keys(), ...trong.map(([v]) => v)]
    p['x-moc-ui'] = { ...p['x-moc-ui'], options: Object.fromEntries([...nhan, ...trong]) }
  }
  return schema
}

/** Cặp sau_cot có ô ngày giờ (sau của formSchema; cặp hai ô ngày đã là x-moc-range): {cột sau: 'x-moc-sau'} khi nó
 *  trước cột kia. Ngày đọc là 0 giờ UTC, như CSDL đổi date sang timestamptz (múi giờ của phiên là UTC). */
export function loiSau(sau, data) {
  const sai = sau.filter(([a, b]) => Date.parse(data[b]) < Date.parse(data[a]))
  return Object.fromEntries(sai.map(([, b]) => [b, 'x-moc-sau']))
}
