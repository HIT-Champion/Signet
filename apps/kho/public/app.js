// Copyright 2026 Signet Team
// SPDX-License-Identifier: Apache-2.0
import { signIn, signOut } from './auth.js'
const el = id => document.getElementById(id)
const td = text => Object.assign(document.createElement('td'), { textContent: String(text ?? '—') })
let products = [], busy = false, canWrite = false
async function gql(query, variables = {}) {
  const user = await signIn()
  if (!user) throw new Error('Cần đăng nhập lại.')
  const res = await fetch('/v1/graphql', { method: 'POST', headers: { Authorization: `Bearer ${user.access_token}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ query, variables }) })
  const result = await res.json()
  if (!res.ok || result.errors) throw new Error(result.errors?.[0]?.message || 'Chưa kết nối được dữ liệu kho.')
  return result.data
}
function error(e) { el('error').hidden = !e; el('error').textContent = e?.message || '' }
function lock() { document.querySelectorAll('form input,form select,form button').forEach(e => { e.disabled = busy || !canWrite }) }
async function load() {
  const data = await gql(`query { kho_members { can_write } kho_products(order_by:{sku:asc}) { id sku name unit stock } kho_movements(order_by:{id:desc},limit:200) { id product_id kind quantity note created_at } kho_movements_aggregate { aggregate { count } } }`)
  products = data.kho_products
  canWrite = data.kho_members.some(m => m.can_write)
  el('status').textContent = data.kho_members.length ? 'Dữ liệu riêng của ứng dụng kho.' : 'Tài khoản chưa được cấp quyền vào kho này. Liên hệ quản trị.'
  el('access').textContent = canWrite ? 'Đọc & ghi' : data.kho_members.length ? 'Chỉ đọc' : 'Chưa được cấp'
  el('sku-count').textContent = products.length
  el('tx-count').textContent = data.kho_movements_aggregate.aggregate.count
  el('products').replaceChildren(...products.map(p => { const tr = document.createElement('tr'); tr.append(...[p.sku,p.name,p.unit,p.stock].map(td));return tr }))
  const selected = el('product-select').value
  el('product-select').replaceChildren(...products.map(p => Object.assign(document.createElement('option'), { value:String(p.id),textContent:`${p.sku} — ${p.name} (tồn ${p.stock} ${p.unit})` })))
  if (products.some(p => String(p.id) === selected)) el('product-select').value = selected
  const byId = new Map(products.map(p => [String(p.id),p]))
  el('movements').replaceChildren(...data.kho_movements.map(m => { const tr = document.createElement('tr'); const p = byId.get(String(m.product_id));tr.append(...[m.id,new Date(m.created_at).toLocaleString('vi-VN'),p?.sku || m.product_id,m.kind === 'nhap' ? 'Nhập kho' : 'Xuất kho',m.quantity,m.note].map(td));return tr }))
  lock()
}
async function submit(event, kind) {
  event.preventDefault()
  if (busy || !canWrite) return
  const form = event.currentTarget, data = Object.fromEntries(new FormData(form))
  busy = true; lock(); error(null)
  try {
    if (kind !== 'product' && data.kind === 'xuat' && Number(data.quantity) > Number(products.find(p => String(p.id) === data.product_id)?.stock ?? 0)) {
      throw new Error('Không đủ tồn kho để xuất số lượng này. Hãy làm mới nếu vừa có giao dịch khác.')
    }
    if (kind === 'product') await gql('mutation($o:kho_products_insert_input!){insert_kho_products_one(object:$o){id}}', { o:{sku:data.sku.trim(),name:data.name.trim(),unit:data.unit.trim()} })
    else await gql('mutation($o:kho_movements_insert_input!){insert_kho_movements_one(object:$o){id}}', { o:{product_id:data.product_id,kind:data.kind,quantity:Number(data.quantity),note:data.note.trim() || null} })
    form.reset(); await load(); el('status').textContent = 'Đã ghi nhận thành công.'
  } catch(e) { error(new Error(`${e.message} Nếu mất kết nối, kiểm tra sổ giao dịch trước khi gửi lại.`)) }
  finally { busy=false;lock() }
}
el('product-form').addEventListener('submit', e => submit(e,'product'))
el('movement-form').addEventListener('submit', e => submit(e,'movement'))
el('refresh').addEventListener('click', () => load().catch(error))
el('logout').addEventListener('click', signOut)
lock()
try { if (await signIn()) await load() } catch(e) { error(e) }
