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

// Ứng dụng sinh từ bảng (#560): trang chung cho mọi bảng người vận hành tạo trong Studio ở schema sinh. Nạp mô tả API
// PostgREST tự sinh (GET /rest/v1/), mỗi bảng có COMMENT ON TABLE thành một mục menu; biểu mẫu thêm, sửa dựng bằng
// schema-form.js từ JSON Schema do openapi.js đổi ra; danh sách mới nhất trước, từng trang PAGE dòng, tìm trong các
// cột chữ, lọc một cột theo giá trị, xóa từng dòng theo id (#659). Không có mã riêng cho bảng nào: thêm cột trong
// Studio thì lần quay lại tab này (visibilitychange) nạp lại mô tả và ô mới hiện ngay, giữ chữ đang gõ. Chữ gán bằng
// textContent, không bao giờ gán HTML. Mỗi dòng của bảng bao_cao (#587) có nút xem báo cáo: bảng số luôn có, biểu đồ
// chỉ để nhìn (aria-hidden), độ dài thanh và màu gán qua el.style vì CSP chặn style=.
// Bảng có mẫu in (bảng mau_in, #586) thì mỗi dòng có nút In: svc-files dựng PDF bằng token của người dùng, trang
// tải về. Luật cột (#663) vào form qua openapi.js; ô liên kết nạp dòng của bảng đích. Bảng có duyệt (#664): nhãn trạng
// thái, nút Duyệt, Từ chối cho đúng vai, lọc "Chờ tôi duyệt" (duyet.js); trigger của khung CSDL kiểm lại.

import { signIn, signOut } from './auth.js'
import { menuApps, officeSpec } from './menu.js'
import { BAO_CAO, banhTron, duongBaoCao, ketQua, kiemKhaiBao, loiBaoCao, so, thanh } from './bao-cao.js'
import { locale, localize, saveLocale, savedLocale, setLocale, t } from './i18n.js'
import { buocCuaToi, coTheDuyet, dongLichSu, suaDuoc, thanDuyet, trangThai } from './duyet.js'
import { apps, cotNhan, filterColumns, formSchema, ganLienKet, loiSau, textColumns } from './openapi.js'
import {
  LOI, PAGE, daSua, docThan, docTraLoi, duong, duongIn, loiIn, ngayGio, tenNguoi, toi, tongSo, trang, yeuCau,
  yeuCauDuyet, yeuCauSoDo,
} from './rest.js'
import { veSoDo } from './so-do.js'
import { fields, mountForm, summary } from './schema-form.js'

const el = (id) => document.getElementById(id)
const make = (tag, props = {}) => Object.assign(document.createElement(tag), props)

// Trạng thái trang. Tên người và hai dòng báo là hàm trả câu theo ngôn ngữ đang dùng, để đổi ngôn ngữ thì viết lại
const view = {
  nguoi: () => t('status.signingIn'),
  tin: () => t('status.loading'),
  loi: () => '',
  phu: false,      // tạm thu gọn các mục cấu hình và ứng dụng mẫu
  access: {},
  spec: null,       // mô tả API đã nạp
  bang: null,       // tên bảng đang mở
  form: null,       // {schema, key, deletable} của bảng đang mở
  rows: null,       // các dòng vừa tải; null khi chưa tải xong
  total: null,      // tổng số dòng khớp tìm, lọc theo Content-Range
  tu: 0,            // offset: dòng đầu của trang đang xem
  trang: null,      // {truoc, sau}: offset của trang trước, trang sau (rest.js trang())
  loc: { q: '', cot: '', giaTri: '', choToi: false },   // tìm, lọc đang áp dụng
  lan: 0,           // lần tải danh sách: trả lời của lần cũ (bấm trang liên tiếp, chuyển bảng) bị bỏ
  formMoi: null,    // form thêm mới đang hiện
  sua: null,        // {id, form} dòng đang sửa
  xem: null,        // {id, data, loi} báo cáo đang xem (bảng bao_cao): data là các dòng gộp, loi là hàm trả câu
  mau: [],          // [{id, ten}] mẫu in của bảng đang mở
  toi: { vai: '', nguoi: '' },   // vai, người trong token (#664)
  lienKet: new Map(),            // bảng đích của ô liên kết → [{id, nhan}] đã nạp (#663)
  yKien: new Map(),              // id dòng → ý kiến duyệt đang gõ, giữ khi vẽ lại danh sách
}

/** Gọi /rest/v1 bằng token hiện tại → kết quả của docTraLoi, kèm tổng số dòng nếu có. */
async function goi(method, path, data) {
  return gui((token) => yeuCau(token, method, path, data))
}

/** Gửi một yêu cầu dựng từ token (dung: token → [địa chỉ, tham số của fetch]) → kết quả như docTraLoi. */
async function gui(dung) {
  const user = await signIn()
  if (!user) return { ok: false, message: t('status.redirecting') }
  const [url, init] = dung(user.access_token)
  try {
    const res = await fetch(url, init)
    return { ...docTraLoi(res.status, docThan(await res.text())), total: tongSo(res.headers.get('Content-Range')) }
  } catch {
    return { ok: false, message: t(LOI.mang) }
  }
}

// --- thông báo: tin thường đọc lịch sự (role=status), lỗi đọc ngay (role=alert) ---
function thongBao() {
  el('tin').textContent = view.tin()
  el('loi').textContent = view.loi()
  el('loi').hidden = !el('loi').textContent
}
function baoTin(text) {
  view.tin = text
  view.loi = () => ''
  thongBao()
}
function baoLoi(text) {
  view.tin = () => ''
  view.loi = text
  thongBao()
}

const bangHash = () => decodeURIComponent(window.location.hash.replace(/^#\/?/, ''))

function veMenu() {
  const all = apps(view.spec, locale())
  const list = menuApps(view.spec, locale(), view.phu)
  el('khong-co-bang').hidden = list.length > 0 || view.bang !== null
  el('khong-co-bang').textContent = all.length ? t('apps.onlyAuxiliary') : t('apps.empty')
  el('menu-phu').hidden = menuApps(view.spec, locale()).length === all.length
  el('menu-phu').textContent = view.phu ? t('nav.hideAuxiliary') : t('nav.showAuxiliary')
  el('menu-phu').setAttribute('aria-expanded', String(view.phu))
  el('menu').replaceChildren(...list.map((a) => {
    const link = make('a', { className: 'tab', href: `#/${encodeURIComponent(a.table)}`, textContent: a.title })
    if (a.table === view.bang) link.setAttribute('aria-current', 'page')
    return link
  }))
  return list
}

/** Dựng phần đầu và form thêm mới của bảng đang mở. draft: chữ đang gõ dở, giữ khi vẽ lại. */
function veBang(draft) {
  const a = apps(view.spec, locale()).find((x) => x.table === view.bang)
  el('tieu-de-bang').textContent = a.title
  el('ten-trang').textContent = a.title
  el('mo-ta-bang').textContent = a.help
  el('mo-ta-bang').hidden = !a.help
  view.form = formSchema(view.spec, view.bang)
  view.toi.steps = view.access[view.bang]?.steps
  apLuat()
  try {
    view.formMoi = mountForm(el('form-moi'), view.form.schema, {
      lang: locale(), draft, idPrefix: 'moi-', submitLabel: t('create.submit'),
      onSubmit: kiemSau(() => view.formMoi, them),
    })
  } catch (err) {
    // mountForm ném lỗi khi schema không dùng được (vd kiểu cột lạ): báo, không vẽ form hỏng
    el('form-moi').replaceChildren()
    view.formMoi = null
    baoLoi(() => t('error.badForm', { error: err.message }))
  }
  veLoc()
  el('form-moi').closest('section').hidden = view.access[view.bang]?.write === false
}

/** Luật cột trang phải tự làm (#663): ô liên kết thành ô chọn theo dòng đích đã nạp; câu báo cho cặp sau_cot có ô
 *  ngày giờ (schema-form.js chỉ kiểm cặp hai ô ngày, x-moc-range). */
function apLuat() {
  const { schema, sau } = view.form
  ganLienKet(schema, view.lienKet, view.rows ?? [], t('form.empty'))
  const nhan = Object.fromEntries(fields(schema, locale()).map((f) => [f.name, f.label]))
  for (const [a, b] of sau) {
    const p = schema.properties[b]
    p['x-moc-ui'] = { ...p['x-moc-ui'], errors: { 'x-moc-sau': t('form.range', { other: nhan[a] }) } }
  }
}

/** onSubmit của form: kiểm các cặp sau_cot có ô ngày giờ rồi mới gửi; CSDL vẫn kiểm lại. */
const kiemSau = (form, gui) => async (data) => {
  const loi = loiSau(view.form.sau, data)
  if (Object.keys(loi).length) form().setErrors(loi)
  else await gui(data)
}

/** Nạp dòng (id, cột nhãn) của các bảng đích của ô liên kết (#663) rồi vẽ lại để ô chọn, danh sách hiện nhãn. RLS
 *  chỉ trả dòng của đơn vị mình. Không nạp được thì ô vẫn là ô số id. */
async function taiLienKet() {
  const bang = view.bang
  const dich = [...new Set(Object.values(view.form.schema.properties).map((p) => p['x-moc-lien-ket']))]
    .filter((b) => b && Object.hasOwn(view.spec.definitions, b) && !view.lienKet.has(b))
  for (const b of dich) {
    const nhan = cotNhan(view.spec, b)
    const kq = await goi('GET', duong.lienKet(b, nhan))
    if (bang !== view.bang) return
    if (kq.ok && Array.isArray(kq.data)) {
      view.lienKet.set(b, kq.data.map((r) => ({ id: r.id, nhan: (nhan && r[nhan]) || `#${r.id}` })))
    }
  }
  if (!dich.length) return
  veBang(view.formMoi?.values())
  veDong()
}

/** Bước của bảng đang mở mà vai mình duyệt (0: không có, không hiện lọc "Chờ tôi duyệt"). */
const buocToi = () => (view.form.duyet && view.toi.nguoi ? view.toi.steps ? view.toi.steps[0] || 0 : buocCuaToi(view.form.duyet, view.toi.vai) : 0)

/** Ô tìm, lọc của bảng đang mở: ẩn ô nào bảng không có cột dùng được; giữ cột đang chọn nếu bảng vẫn có. */
function veLoc() {
  const { schema } = view.form
  const coTim = textColumns(schema).length > 0
  const cot = new Set(filterColumns(schema))
  const list = fields(schema, locale()).filter((f) => cot.has(f.name))
  const chon = el('loc-cot')
  const dang = chon.value
  chon.replaceChildren(chon.options[0], ...list.map((f) => make('option', { value: f.name, textContent: f.label })))
  chon.value = cot.has(dang) ? dang : ''
  el('o-tim').hidden = !coTim
  el('o-cot').hidden = el('o-gia-tri').hidden = !list.length
  el('o-cho-toi').hidden = !buocToi()
  if (!buocToi()) el('cho-toi').checked = false
  el('loc').hidden = !coTim && !list.length && !buocToi()
  goiY()
}

/** Gợi ý giá trị cho cột lọc đang chọn: các giá trị enum, Có/Không của cột đúng sai; chưa chọn cột thì khóa ô. */
function goiY() {
  const f = fields(view.form.schema, locale()).find((x) => x.name === el('loc-cot').value)
  const values = f?.widget === 'checkbox' ? [['true', t('form.yes')], ['false', t('form.no')]]
    : (f?.options ?? []).map((o) => [String(o.value), o.label])
  el('goi-y-loc').replaceChildren(...values.map(([value, label]) => make('option', { value, label })))
  el('loc-gia-tri').disabled = !f
}

/** Áp dụng tìm, lọc đang gõ: về trang đầu. */
function apLoc() {
  view.loc = { q: el('tim').value, cot: el('loc-cot').value, giaTri: el('loc-gia-tri').value,
    choToi: el('cho-toi').checked }
  view.tu = 0
  taiDong()
}

const dangLoc = () => Boolean(view.loc.q.trim() || (view.loc.cot && view.loc.giaTri.trim()) || view.loc.choToi)

function veDong() {
  const { schema, key, duyet } = view.form
  const rows = view.rows ?? []
  el('danh-sach').replaceChildren(...rows.map((row) => {
    const li = make('li', { className: 'the' })
    const dl = make('dl', { className: 'chi-tiet' })
    for (const r of summary(schema, row, locale())) {
      dl.append(make('dt', { textContent: r.label }), make('dd', { textContent: r.value }))
    }
    const dau = make('div', { className: 'the-dau' })
    const nutDong = make('div', { className: 'nut-dong' })   // các nút của dòng đứng cạnh nhau ở bên phải
    dau.append(make('span', { className: 'gio', textContent: t('list.createdAt', { time: ngayGio(row.created_at) }) }),
      nutDong)
    const dangSua = key !== null && view.sua !== null && view.sua.id === row[key]
    // dòng đã có kết quả duyệt: chỉ quản trị đơn vị sửa, xóa (như trigger moc_duyet)
    const sua = view.access[view.bang]?.write !== false && suaDuoc(duyet, row, view.toi.vai)
    if (key !== null && !dangSua && sua) {
      const nut = make('button', { type: 'button', className: 'btn ghost', textContent: t('list.edit') })
      nut.addEventListener('click', () => moSua(row))
      nutDong.append(nut)
    }
    const dangXem = key !== null && view.xem !== null && view.xem.id === row[key]
    if (view.bang === BAO_CAO && key !== null) {
      const nut = make('button', { type: 'button', className: 'btn ghost',
        textContent: dangXem ? t('report.close') : t('report.view') })
      nut.setAttribute('aria-expanded', String(dangXem))
      nut.addEventListener('click', () => (dangXem ? dongBaoCao() : xemBaoCao(row)))
      nutDong.append(nut)
    }
    // svc-files lấy dòng bằng id=eq.<id>: chỉ bảng có khóa chính là cột id (mặc định của Studio) mới in được
    if (key === 'id' && view.mau.length && duongIn(view.bang, row.id, view.mau[0].id)) nutDong.append(nutIn(row))
    if (view.form.deletable && sua && duong.xoa(view.bang, row.id)) {
      const nut = make('button', { type: 'button', className: 'btn ghost', textContent: t('list.delete') })
      nut.addEventListener('click', () => xoaDong(row, nut))
      nutDong.append(nut)
    }
    li.append(dau, dl)
    if (duyet) li.append(veDuyet(row))
    if (dangXem) li.append(veBaoCao(row))
    if (dangSua) li.append(formSua(row))
    return li
  }))
  el('khong-xoa').hidden = view.form.deletable
  el('khong-co-dong').textContent = dangLoc() ? t('list.noMatch') : t('list.empty')
  el('khong-co-dong').hidden = view.rows === null || rows.length > 0
  const p = trang(view.tu, rows.length, view.total)
  const dem = rows.length > 0 && view.total !== null
  el('dem-dong').hidden = !dem
  el('dem-dong').textContent = dem ? t('list.range', { from: p.tu, to: p.den, total: view.total }) : ''
  el('trang').hidden = p.truoc === null && p.sau === null
  el('trang-truoc').disabled = p.truoc === null
  el('trang-sau').disabled = p.sau === null
  view.trang = p
}

/** Trạng thái duyệt của một dòng (#664): nhãn, lần duyệt gần nhất, ý kiến; người duyệt được dòng này thì thêm ô ý
 *  kiến và hai nút. */
function veDuyet(row) {
  const { duyet, key } = view.form
  const box = make('div', { className: 'duyet' })
  const tt = trangThai(duyet, row, locale())
  box.append(make('p', { className: `nhan ${tt.lop}`, textContent: tt.chu }))
  if (row.luc_duyet) {
    box.append(make('p', { className: 'gio', textContent: t('approval.at', { time: ngayGio(row.luc_duyet) }) }))
  }
  if (row.y_kien_duyet) box.append(make('p', { textContent: t('approval.note', { text: row.y_kien_duyet }) }))
  if (key !== null) box.append(veLichSu(row[key]))
  if (key === null || !coTheDuyet(duyet, row, view.toi)) return box
  const id = row[key]
  const o = make('div', { className: 'o-duyet' })
  const yKien = make('textarea', { id: `y-kien-${id}`, rows: 2, maxLength: 1000, value: view.yKien.get(id) ?? '' })
  yKien.addEventListener('input', () => view.yKien.set(id, yKien.value))
  o.append(make('label', { htmlFor: yKien.id, textContent: t('approval.comment') }), yKien)
  const nut = (dongY, chu) => {
    const b = make('button', { type: 'button', className: dongY ? 'sf-submit' : 'btn ghost', textContent: chu })
    b.addEventListener('click', () => duyetDong(row, dongY, yKien.value, b))
    return b
  }
  const nutDuyet = make('div', { className: 'nut-dong' })
  nutDuyet.append(nut(true, t('approval.approve')), nut(false, t('approval.reject')))
  box.append(o, nutDuyet)
  return box
}

/** Lịch sử duyệt của một dòng, tải khi mở (GET của svc-workflow, từ lịch sử Flowable): sơ đồ quy trình của dòng
 *  (bước đã qua, nhánh đã đi, bước đang chờ) rồi mỗi bước một dòng. */
function veLichSu(id) {
  const box = make('details', { className: 'lich-su' })
  const soDo = make('div')
  const list = make('ul')
  box.append(make('summary', { textContent: t('approval.history') }), soDo, list)
  box.addEventListener('toggle', async () => {
    if (!box.open) return
    const [hinh, kq] = await Promise.all([gui((token) => yeuCauSoDo(token, view.bang, id)),
      gui((token) => yeuCauDuyet(token, view.bang, id))])
    soDo.replaceChildren(hinh.ok && hinh.data?.diagram ? veSoDo(hinh.data.diagram, t)
      : make('p', { className: 'ghi-chu', textContent: hinh.ok ? t('diagram.none')
        : t('diagram.failed', { error: hinh.message }) }))
    const buoc = kq.ok && Array.isArray(kq.data) ? kq.data : []
    const chu = !kq.ok ? [t('approval.historyFailed', { error: kq.message })]
      : buoc.length ? buoc.map((b) => dongLichSu(view.form.duyet, b, ngayGio, locale()))
        : [t('approval.historyEmpty')]
    list.replaceChildren(...chu.map((textContent) => make('li', { textContent })))
  })
  return box
}

/** Duyệt hay từ chối qua động cơ quy trình: POST /api/workflow/sinh/duyet/<bảng>/<id> (thanDuyet); svc-workflow ghi
 *  bằng token này qua PostgREST rồi hoàn thành việc trong Flowable. Trigger từ chối (sai vai, người tạo dòng, dòng đã
 *  có kết quả) thì báo nguyên câu của nó (docTraLoi). Xong thì tiêu điểm về tiêu đề danh sách vì hai nút không còn. */
async function duyetDong(row, dongY, yKien, nut) {
  if (nut.getAttribute('aria-disabled') === 'true') return
  const { key } = view.form
  nut.setAttribute('aria-disabled', 'true')
  const kq = await gui((token) => yeuCauDuyet(token, view.bang, row[key], thanDuyet(dongY, yKien)))
  nut.removeAttribute('aria-disabled')
  if (!kq.ok) {
    baoLoi(() => t('approval.failed', { error: kq.message }))
    return
  }
  view.yKien.delete(row[key])
  baoTin(() => (dongY ? t('notice.approved') : t('notice.rejected')))
  el('tieu-de-ds').focus()
  await taiDong()
}

/** Xóa một dòng sau khi người dùng xác nhận: DELETE /rest/v1/<bảng>?id=eq.<id> (duong.xoa); RLS chỉ cho xóa dòng của
 *  đơn vị mình, mảng rỗng (dòng đã mất hay thuộc đơn vị khác) báo như 404. Xong thì tiêu điểm về tiêu đề danh sách. */
async function xoaDong(row, nut) {
  if (nut.getAttribute('aria-disabled') === 'true') return      // đang xóa: bấm thêm không gửi lần nữa
  if (!window.confirm(t('delete.confirm', { id: row.id }))) return
  nut.setAttribute('aria-disabled', 'true')
  const kq = daSua(await goi('DELETE', duong.xoa(view.bang, row.id)))
  nut.removeAttribute('aria-disabled')
  if (!kq.ok) {
    baoLoi(() => t('error.deleteFailed', { error: kq.message }))
    return
  }
  if (view.sua?.id === row.id) view.sua = null
  if (view.xem?.id === row.id) view.xem = null
  baoTin(() => t('notice.deleted'))
  el('tieu-de-ds').focus()
  await taiDong()
}

/** Sang trang khác; xong thì tiêu điểm về tiêu đề danh sách (nút vừa bấm có thể đã bị khóa ở trang cuối). */
async function sangTrang(offset) {
  if (offset === null) return
  view.tu = offset
  await taiDong()
  el('tieu-de-ds').focus()
}

/** Nút In của một dòng; bảng có nhiều mẫu thì kèm ô chọn mẫu theo tên. */
function nutIn(row) {
  const box = make('span', { className: 'in' })
  let chon = null
  if (view.mau.length > 1) {
    chon = make('select', { className: 'chon-mau' })
    chon.setAttribute('aria-label', t('print.template'))
    chon.append(...view.mau.map((m) => make('option', { value: String(m.id), textContent: m.ten || `#${m.id}` })))
    box.append(chon)
  }
  const nut = make('button', { type: 'button', className: 'btn ghost', textContent: t('print.button') })
  nut.addEventListener('click', () => inDong(row, chon ? Number(chon.value) : view.mau[0].id, nut))
  box.append(nut)
  return box
}

/** Xin svc-files PDF của dòng theo mẫu, kèm token; được thì tải về tên <bảng>-<id>.pdf. */
async function inDong(row, mau, nut) {
  if (nut.getAttribute('aria-disabled') === 'true') return      // đang in: bấm thêm không gửi lần nữa
  const user = await signIn()
  if (!user) return
  const bang = view.bang
  const id = row.id
  nut.setAttribute('aria-disabled', 'true')
  try {
    const res = await fetch(duongIn(bang, id, mau), {
      headers: { Authorization: `Bearer ${user.access_token}` }, cache: 'no-store',
    })
    if (!res.ok || !/^application\/pdf\b/.test(res.headers.get('Content-Type') ?? '')) {
      const body = docThan(await res.text())
      baoLoi(() => t('print.failed', { error: loiIn(res.status, body) }))
      return
    }
    const url = URL.createObjectURL(await res.blob())
    const a = make('a', { href: url, download: `${bang}-${id}.pdf` })
    document.body.append(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 60_000)
    baoTin(() => t('print.done'))
  } catch {
    baoLoi(() => t('print.failed', { error: t(LOI.mang) }))
  } finally {
    nut.removeAttribute('aria-disabled')
  }
}

/** Mẫu in của bảng đang mở (K4). Bản cài chưa có bảng mau_in (404) hay lỗi khác: không có nút In, không báo lỗi. */
async function taiMau() {
  const bang = view.bang
  const kq = await goi('GET', duong.mau(bang))
  if (bang !== view.bang) return
  view.mau = kq.ok && Array.isArray(kq.data) ? kq.data.filter((m) => duongIn(bang, 1, m?.id)) : []
  if (view.mau.length) veDong()
}

function formSua(row) {
  const box = make('div', { className: 'khung-form' })
  box.append(make('h2', { textContent: t('edit.heading') }))
  const holder = make('div')
  const huy = make('button', { type: 'button', className: 'btn ghost', textContent: t('edit.cancel') })
  huy.addEventListener('click', () => {
    view.sua = null
    veDong()
  })
  box.append(holder, huy)
  const draft = view.sua.form?.values()
  view.sua.form = mountForm(holder, view.form.schema, {
    lang: locale(), values: row, draft, idPrefix: 'sua-', submitLabel: t('edit.submit'),
    onSubmit: kiemSau(() => view.sua.form, luuSua),
  })
  return box
}

function moSua(row) {
  view.sua = { id: row[view.form.key], form: null }
  veDong()
  document.getElementById(`sua-${view.form.schema['x-moc-order'][0]}`)?.focus()
}

// --- báo cáo động (#587) ---

/** Khung báo cáo của một khai báo: câu báo lỗi, "đang tính", hoặc bảng số kèm biểu đồ theo kiểu hiện. */
function veBaoCao(row) {
  const box = make('div', { className: 'bao-cao' })
  const kb = kiemKhaiBao(view.spec, row)
  const loi = !kb.ok ? kb.message : view.xem.loi?.()
  if (loi) {
    box.append(make('p', { className: 'loi', textContent: loi }))
    return box
  }
  if (view.xem.data === null) {
    box.append(make('p', { className: 'status', textContent: t('report.loading') }))
    return box
  }
  const items = ketQua(kb, view.xem.data)
  if (!items.length) {
    box.append(make('p', { className: 'empty', textContent: t('report.empty') }))
    return box
  }
  box.append(bangSo(row.ten, kb, items))
  const ve = { bar: veCot, pie: veTron }[kb.kieu]
  const hinh = ve?.(items)
  if (hinh) {
    hinh.setAttribute('aria-hidden', 'true')   // bảng số ở trên đã có đủ số liệu cho máy đọc màn hình
    box.append(hinh)
  }
  return box
}

function bangSo(tieuDe, kb, items) {
  const table = make('table', { className: 'bang-so' })
  table.append(make('caption', { textContent: tieuDe ?? '' }))
  const giaTri = {
    count: () => t('report.count'),
    sum: () => t('report.sum', { column: kb.tenCot }),
    avg: () => t('report.avg', { column: kb.tenCot }),
  }[kb.phep]()
  const nhom = kb.giaTri ? kb.tenNhom : t('report.byMonth', { column: kb.tenNhom })
  const dau = make('tr')
  dau.append(make('th', { scope: 'col', textContent: nhom }), make('th', { scope: 'col', textContent: giaTri }))
  const than = make('tbody')
  than.append(...items.map((x) => {
    const tr = make('tr')
    tr.append(make('th', { scope: 'row', textContent: x.nhan }), make('td', { textContent: so(x.giaTri, locale()) }))
    return tr
  }))
  table.append(make('thead'), than)
  table.tHead.append(dau)
  return table
}

function veCot(items) {
  const rong = thanh(items)
  const box = make('div', { className: 'bd-cot' })
  items.forEach((x, i) => {
    const ray = make('div', { className: 'ray' })
    const bar = make('div', { className: 'thanh' })
    bar.style.width = `${rong[i]}%`
    ray.append(bar)
    box.append(make('span', { textContent: x.nhan }), ray, make('span', { textContent: so(x.giaTri, locale()) }))
  })
  return box
}

function veTron(items) {
  const banh = banhTron(items)
  if (!banh) return null
  const box = make('div', { className: 'bd-tron' })
  const dia = make('div', { className: 'dia' })
  dia.style.background = banh.nen
  const chu = make('ul', { className: 'chu-giai' })
  chu.append(...banh.lat.map((x) => {
    const o = make('span', { className: 'o' })
    o.style.background = x.mau
    const li = make('li')
    li.append(o, make('span', { textContent: `${x.nhan}: ${so(x.giaTri, locale())}` }))
    return li
  }))
  box.append(dia, chu)
  return box
}

async function xemBaoCao(row) {
  const id = row[view.form.key]
  view.xem = { id, data: null, loi: null }
  veDong()
  const kb = kiemKhaiBao(view.spec, row)
  if (!kb.ok) return                      // veBaoCao đã hiện câu báo, không gửi truy vấn sai
  const kq = await goi('GET', duongBaoCao(kb))
  if (view.xem?.id !== id) return         // đã đóng hay chuyển bảng lúc đang tính
  if (kq.ok) view.xem.data = Array.isArray(kq.data) ? kq.data : []
  else view.xem.loi = () => loiBaoCao(kq)
  veDong()
}

function dongBaoCao() {
  view.xem = null
  veDong()
}

async function taiDong() {
  const lan = ++view.lan
  const { key, schema } = view.form
  const cho = view.loc.choToi && buocToi() ? { buoc: buocToi(), nguoi: view.toi.nguoi } : null
  const tim = textColumns(schema)
  const kq = await goi('GET', duong.rows(view.bang, { ...view.loc, key, offset: view.tu, tim, cho }))
  if (lan !== view.lan) return            // đã chuyển bảng, trang hay tìm khác lúc đang tải
  if (!kq.ok) {
    baoLoi(() => t('error.loadRows', { error: kq.message }))
    return
  }
  view.rows = Array.isArray(kq.data) ? kq.data : []
  view.total = kq.total
  // id liên kết của các dòng vừa tải có trong ô chọn của form sửa, kể cả khi danh sách đích nạp về thiếu
  ganLienKet(view.form.schema, view.lienKet, view.rows, t('form.empty'))
  if (!view.rows.length && view.tu > 0) {   // trang vừa hết dòng (xóa dòng cuối của trang): lùi một trang
    view.tu = Math.max(0, view.tu - PAGE)
    await taiDong()
    return
  }
  veDong()
}

async function them(data) {
  const kq = await goi('POST', duong.create(view.bang), data)
  if (!kq.ok) {
    baoLoi(() => t('error.sendFailed', { error: kq.message }))
    return
  }
  view.formMoi.reset()
  baoTin(() => t('notice.created'))
  view.tu = 0                             // dòng mới nằm ở trang đầu
  await taiDong()
}

async function luuSua(data) {
  const kq = daSua(await goi('PATCH', duong.row(view.bang, view.form.key, view.sua.id), data))
  if (!kq.ok) {
    baoLoi(() => t('error.sendFailed', { error: kq.message }))
    return
  }
  if (view.xem?.id === view.sua.id) view.xem = null   // khai báo vừa đổi: số đang hiện đã cũ
  view.sua = null
  baoTin(() => t('notice.saved'))
  await taiDong()
}

/** Mở bảng theo tên (bảng không có trong menu thì mở bảng đầu tiên). */
function moBang(table, { focus = true } = {}) {
  const list = apps(view.spec)
  view.bang = list.some((a) => a.table === table) ? table : (menuApps(view.spec)[0]?.table ?? null)
  view.rows = null
  view.total = null
  view.tu = 0
  view.loc = { q: '', cot: '', giaTri: '', choToi: false }
  el('tim').value = el('loc-gia-tri').value = el('loc-cot').value = ''
  el('cho-toi').checked = false
  view.sua = null
  view.xem = null
  view.mau = []
  view.lienKet = new Map()
  view.yKien = new Map()
  veMenu()
  el('bang').hidden = view.bang === null
  if (view.bang === null) {
    el('ten-trang').textContent = t('page.brand')
    return
  }
  veBang()
  veDong()
  if (focus) el('tieu-de-bang').focus()
  taiDong()
  taiMau()
  taiLienKet()
}

/** Quay lại tab: nạp lại mô tả API; bảng đổi (thêm cột trong Studio) thì vẽ lại, giữ chữ đang gõ ở form thêm mới. */
async function napLaiMoTa() {
  if (document.visibilityState !== 'visible' || !view.spec) return
  const previousAccess = JSON.stringify(view.access)
  const kq = await goi('GET', duong.spec())
  if (!kq.ok || !kq.data?.definitions) return
  if (!await loadAccess(kq.data)) return
  if (JSON.stringify(kq.data.definitions) === JSON.stringify(view.spec.definitions) && previousAccess === JSON.stringify(view.access)) return
  const draft = view.formMoi?.values()
  view.spec = kq.data
  if (!apps(view.spec).some((a) => a.table === view.bang)) {
    moBang(view.bang, { focus: false })
    return
  }
  veMenu()
  view.sua = null
  veBang(draft)
  veDong()
  taiDong()
  taiLienKet()
}

/** Nút đổi ngôn ngữ: lưu lựa chọn, gán lại phần tĩnh rồi vẽ lại phần đang hiện, giữ chữ đang gõ. */
function switchLocale() {
  saveLocale(setLocale(locale() === 'vi' ? 'en' : 'vi'))
  localize(document)
  el('nguoi').textContent = view.nguoi()
  thongBao()
  // tên bảng theo ngôn ngữ (dòng "en: …" của COMMENT ON TABLE); chưa nạp mô tả thì chưa có menu
  if (view.spec) veMenu()
  if (!view.bang) return
  veBang(view.formMoi?.values())
  veDong()
}

async function loadAccess(spec) {
  const user = await signIn()
  if (!user) return false
  try {
    const response = await fetch('/rest/v1/rpc/quyen_cua_toi', {
      method: 'POST', headers: { Authorization: `Bearer ${user.access_token}`, 'Content-Type': 'application/json', 'Content-Profile': 'sinh_tao' },
      body: '{}', cache: 'no-store',
    })
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    view.access = await response.json()
    spec.definitions = officeSpec(spec, view.access).definitions
    for (const [table, right] of Object.entries(view.access)) if (!right.read) delete spec.definitions[table]
    return true
  } catch {
    baoLoi(() => t('error.unavailable'))
    return false
  }
}

async function main() {
  setLocale(savedLocale())
  localize(document)
  el('doi-ngon-ngu').addEventListener('click', switchLocale)
  el('menu-phu').addEventListener('click', () => {
    view.phu = !view.phu
    veMenu()
    if (!view.bang && view.phu) moBang(apps(view.spec)[0]?.table)
  })
  const user = await signIn()
  if (!user) return
  view.nguoi = () => tenNguoi(user.access_token) || t('status.signedIn')
  view.toi = toi(user.access_token)
  el('nguoi').textContent = view.nguoi()
  el('thoat').hidden = false
  el('thoat').addEventListener('click', () => signOut())

  const kq = await goi('GET', duong.spec())
  if (!kq.ok || !kq.data?.definitions) {
    baoLoi(() => t('error.loadSpec', { error: kq.message || t('error.unavailable') }))
    return
  }
  if (!await loadAccess(kq.data)) return
  view.spec = kq.data
  baoTin(() => '')
  el('ung-dung').hidden = false
  moBang(bangHash(), { focus: false })
  window.addEventListener('hashchange', () => moBang(bangHash()))
  el('loc').addEventListener('submit', (e) => {
    e.preventDefault()
    apLoc()
  })
  el('bo-loc').addEventListener('click', () => {
    el('tim').value = el('loc-gia-tri').value = el('loc-cot').value = ''
    el('cho-toi').checked = false
    goiY()
    apLoc()
  })
  el('loc-cot').addEventListener('change', goiY)
  el('trang-truoc').addEventListener('click', () => sangTrang(view.trang?.truoc ?? null))
  el('trang-sau').addEventListener('click', () => sangTrang(view.trang?.sau ?? null))
  document.addEventListener('visibilitychange', napLaiMoTa)
}

main()
