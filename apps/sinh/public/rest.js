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

// Gọi /rest/v1 (PostgREST sau APISIX, #560): dựng địa chỉ và tham số fetch, đọc trả lời. Phần thuần, không đụng
// trình duyệt: test bằng node --test. Token Keycloak của người dùng; PostgREST đặt vai trò, đơn vị từ claim, RLS của
// khung CSDL lọc dòng. Không có vai trò ẩn danh: thiếu token là 401.

import { CHO } from './duyet.js'
import { t } from './i18n.js'

export const API = '/rest/v1'
// số dòng một trang của danh sách (#659: phân trang bằng limit, offset; tổng số dòng theo Content-Range)
export const PAGE = 50
// shortcut: ô liên kết nạp tối đa chừng này dòng của bảng đích (#663); bảng lớn hơn thì cần ô tìm thay ô chọn
export const LIEN_KET = 1000

const tableUrl = (table) => `/${encodeURIComponent(table)}`
const soNguyen = (v) => Number.isSafeInteger(v) && v > 0

// Ký tự có nghĩa trong or=(…) của PostgREST (dấu phẩy, ngoặc tách điều kiện; nháy kép, \ trích dẫn, \ cũng là ký tự
// thoát của LIKE; {} mảng) đổi thành * (khớp chuỗi bất kỳ): chữ người gõ không đổi được cấu trúc bộ lọc, không thành
// lỗi cú pháp. shortcut: không bọc giá trị trong nháy kép (cách PostgREST cho phép) vì nháy kép trong tham số dễ bị
// luật SQLi của WAF chặn; kết quả có thể thừa dòng chỉ khác ở đúng các ký tự đó. Cần khớp đúng thì bọc nháy, kiểm
// qua WAF
const tuTim = (q) => q.replace(/[,()\x22\\{}]/g, '*')     // \x22 là nháy kép

export const duong = {
  spec: () => '/',
  /** Một trang danh sách (#659): mới nhất trước theo created_at (cột chuẩn khung CSDL thêm vào mọi bảng), khóa chính
   *  phá hòa để dòng cùng created_at không nhảy trang; offset là dòng đầu. cot, giaTri: lọc cột bằng giá trị; q, tim:
   *  chữ nằm trong một cột bất kỳ của tim (ilike, không phân biệt hoa thường). cho: {buoc, nguoi} lọc "Chờ tôi
   *  duyệt" (#664): dòng Chờ duyệt đang ở bước của vai mình, không do mình tạo (người tạo không tự duyệt). */
  rows: (table, { key = null, offset = 0, cot = '', giaTri = '', q = '', tim = [], cho = null } = {}) => {
    const order = key ? `created_at.desc,${encodeURIComponent(key)}.desc` : 'created_at.desc'
    let path = `${tableUrl(table)}?order=${order}&limit=${PAGE}&offset=${offset}`
    if (cot && giaTri.trim()) path += `&${encodeURIComponent(cot)}=eq.${encodeURIComponent(giaTri.trim())}`
    if (cho) {
      path += `&trang_thai=eq.${encodeURIComponent(CHO)}&buoc_duyet=eq.${Number(cho.buoc)}`
        + `&created_by=neq.${encodeURIComponent(cho.nguoi)}`
    }
    const chu = tuTim(q.trim())
    if (chu && tim.length) path += `&or=${encodeURIComponent(`(${tim.map((c) => `${c}.ilike.*${chu}*`).join(',')})`)}`
    return path
  },
  create: (table) => tableUrl(table),
  row: (table, key, value) => `${tableUrl(table)}?${encodeURIComponent(key)}=eq.${encodeURIComponent(String(value))}`,
  // xóa đúng một dòng (#659) theo id số nguyên dương; khóa khác thì null, trang không có nút Xóa
  xoa: (table, id) => (soNguyen(id) ? `${tableUrl(table)}?id=eq.${id}` : null),
  // mẫu in của bảng (#586, hợp đồng K4); bản cài chưa có bảng mau_in thì PostgREST trả 404
  mau: (table) => `/mau_in?bang=eq.${encodeURIComponent(table)}&select=id,ten`,
  // dòng của bảng đích một ô liên kết (#663): id và cột nhãn (cotNhan, tên cột đã kiểm), theo nhãn
  lienKet: (table, nhan) => `${tableUrl(table)}?select=id${nhan ? `,${nhan}` : ''}&order=${nhan || 'id'}.asc`
    + `&limit=${LIEN_KET}`,
}

/** Dòng đầu (offset), số dòng đang hiện, tổng (null: không biết) → số thứ tự dòng đầu, dòng cuối đang hiện và offset
 *  của trang trước, trang sau (null: không có). Không biết tổng thì có trang sau khi trang này đầy. */
export function trang(offset, shown, total) {
  const more = total === null ? shown === PAGE : offset + shown < total
  return {
    tu: shown ? offset + 1 : 0,
    den: offset + shown,
    truoc: offset > 0 ? Math.max(0, offset - PAGE) : null,
    sau: more ? offset + PAGE : null,
  }
}

/** Đường in PDF một dòng theo mẫu (svc-files, #586): /api/sinh/<bảng>/<id>/pdf?mau=<id mẫu>. svc-files chỉ nhận id
 *  là số nguyên dương: khóa khác (uuid) thì null, trang không hiện nút In. */
export function duongIn(table, id, mau) {
  if (!soNguyen(id) || !soNguyen(mau)) return null
  return `/api/sinh/${encodeURIComponent(table)}/${id}/pdf?mau=${mau}`
}

/** Một lời gọi → [địa chỉ, tham số của fetch]. Ghi, xóa thì xin PostgREST trả lại dòng đã đổi (xóa: mảng rỗng là không
 *  dòng nào mất, daSua báo); đọc danh sách (đường có limit=, duong.rows) thì xin tổng số dòng (Content-Range). Truy vấn
 *  gộp của báo cáo không xin: đếm thêm chỉ tốn thời gian trong statement_timeout. DELETE chỉ đi theo đúng dạng của
 *  duong.xoa (#659): lệnh xóa không bộ lọc xóa mọi dòng của đơn vị, nên ném lỗi chứ không bao giờ gửi. */
export function yeuCau(token, method, path, data) {
  if (method === 'DELETE' && !/^\/[^/?]+\?id=eq\.[1-9]\d*$/.test(path)) throw new Error(`DELETE ${path}: no id=eq.`)
  const headers = { Authorization: `Bearer ${token}`, Accept: 'application/json' }
  const init = { method, headers, cache: 'no-store' }
  if (data !== undefined) {
    headers['Content-Type'] = 'application/json'
    headers.Prefer = 'return=representation'
    init.body = JSON.stringify(data)
  } else if (method === 'DELETE') {
    headers.Prefer = 'return=representation'
  } else if (method === 'GET' && /[?&]limit=/.test(path)) {
    headers.Prefer = 'count=exact'
  }
  return [`${API}${path}`, init]
}

/** Thân trả lời dạng chữ → JSON; rỗng hay không phải JSON (trang lỗi của cổng) → null. */
export function docThan(text) {
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return null
  }
}

/** "0-49/120" → 120; "*" hay thiếu → null. */
export function tongSo(contentRange) {
  const m = /\/(\d+)$/.exec(String(contentRange ?? ''))
  return m ? Number(m[1]) : null
}

/** Mã trả lời (mang: không gọi được) → khóa câu báo; tests/i18n.test.js kiểm khóa có thật. 400 là CSDL từ chối
 *  (NOT NULL, CHECK, khung chặn): không đưa câu lỗi thô của PostgreSQL ra trang. */
export const LOI = Object.freeze({
  mang: 'error.network',
  400: 'error.invalid',
  401: 'error.session',
  403: 'error.forbidden',
  404: 'error.gone',
  409: 'error.conflict',
  429: 'error.rateLimited',
  500: 'error.unavailable',
})

/** Duyệt qua động cơ quy trình (#664): POST thân thanDuyet, không có thân thì GET lịch sử duyệt của dòng. Đường của
 *  svc-workflow qua cổng, không qua /rest/v1: svc-workflow ghi bằng chính token này rồi hoàn thành việc trong
 *  Flowable. */
export function yeuCauDuyet(token, table, id, data) {
  const headers = { Authorization: `Bearer ${token}`, Accept: 'application/json' }
  const init = { method: data === undefined ? 'GET' : 'POST', headers, cache: 'no-store' }
  if (data !== undefined) {
    headers['Content-Type'] = 'application/json'
    init.body = JSON.stringify(data)
  }
  return [`/api/workflow/sinh/duyet/${encodeURIComponent(table)}/${encodeURIComponent(String(id))}`, init]
}

/** Sơ đồ quy trình duyệt của một dòng (#664): GET của svc-workflow → {diagram} (null khi phiên chưa chạy). */
export function yeuCauSoDo(token, table, id) {
  const headers = { Authorization: `Bearer ${token}`, Accept: 'application/json' }
  return [`/api/workflow/sinh/so-do/${encodeURIComponent(table)}/${encodeURIComponent(String(id))}`,
    { method: 'GET', headers, cache: 'no-store' }]
}

/** Trả lời → {ok: true, data} hoặc {ok: false, status, code, message} (code: mã lỗi trong JSON của PostgREST, vd
 *  57014). 403 không kèm JSON của PostgREST là WAF ở cổng chặn nội dung gửi lên, không phải thiếu quyền. */
export function docTraLoi(status, body) {
  if (status >= 200 && status < 300) return { ok: true, data: body }
  // lỗi của svc-workflow (duyệt qua động cơ quy trình, #664): {detail: {code, message}}
  if (isMap(body?.detail)) body = body.detail
  const code = typeof body?.code === 'string' ? body.code : null
  // câu của trigger duyệt (sinh_khung.duyet, #664) viết cho người dùng: hiện nguyên văn
  if (typeof body?.message === 'string' && /^duy\u1ec7t: /.test(body.message)) {
    return { ok: false, status, code, message: body.message }
  }
  if (status === 403 && body === null) return { ok: false, status, code, message: t('error.blocked') }
  const key = LOI[status] || (status >= 500 ? LOI[500] : '')
  return { ok: false, status, code, message: key ? t(key) : t('error.rejected', { status }) }
}

/** In không được → câu báo (K4): 404 là không có dòng hay mẫu, hoặc chúng thuộc đơn vị khác (RLS trả như nhau); 503
 *  là PostgREST chưa trả lời hoặc dựng PDF quá giờ. 2xx mà không phải PDF, hay 400 (trang tự dựng đường nên không
 *  gặp) thì báo kèm mã. */
export function loiIn(status, body) {
  if (status === 404) return t('print.notFound')
  if (status === 503) return t('print.busy')
  if (status < 300 || status === 400) return t('error.rejected', { status })
  return docTraLoi(status, body).message
}

/** Sửa, xóa một dòng: PostgREST trả mảng dòng đã đổi. Mảng rỗng là không có dòng nào khớp mà người dùng được ghi
 *  (đã xóa, hay RLS không cho), báo như 404. */
export function daSua(kq) {
  if (kq.ok && Array.isArray(kq.data) && !kq.data.length) return { ok: false, status: 404, message: t(LOI[404]) }
  return kq
}

const isMap = (v) => v !== null && typeof v === 'object' && !Array.isArray(v)

function claims(token) {
  try {
    const part = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    const c = JSON.parse(decodeURIComponent(Array.from(atob(part), (ch) =>
      '%' + ch.charCodeAt(0).toString(16).padStart(2, '0')).join('')))
    return isMap(c) ? c : null
  } catch {
    return null
  }
}

/** Tên người dùng trong access token (claim name, không thì preferred_username) — chỉ để chào, không để phân quyền. */
export function tenNguoi(token) {
  const c = claims(token)
  return c?.name || c?.preferred_username || ''
}

const CLAIMS = 'https://hasura.io/jwt/claims'

/** Vai và người trong token (claim của Hasura, như sinh_khung.claim đọc) → {vai, nguoi}, thiếu thì chuỗi rỗng. Chỉ để
 *  hiện nút Duyệt, lọc "Chờ tôi duyệt" (#664); trigger duyệt kiểm lại bằng chính token. */
export function toi(token) {
  const h = claims(token)?.[CLAIMS]
  const chu = (v) => (typeof v === 'string' ? v : '')
  return { vai: chu(h?.['x-hasura-default-role']), nguoi: chu(h?.['x-hasura-user-id']) }
}

/** Thời điểm theo giờ Việt Nam, dạng 26/10/2026 14:05; sai thì rỗng. */
export function ngayGio(iso) {
  const d = new Date(iso)
  if (typeof iso !== 'string' || Number.isNaN(d.getTime())) return ''
  const p = new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', day: '2-digit', month: '2-digit',
    year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false }).formatToParts(d)
  const v = Object.fromEntries(p.map((x) => [x.type, x.value]))
  return `${v.day}/${v.month}/${v.year} ${v.hour}:${v.minute}`
}
