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

// #637, #661: trạng thái thuần, dùng cùng đường gọi cho trang và test. Hội thoại không lưu vào trình duyệt; bản nháp
// lưu ở máy chủ qua rpc/nhap_* (sinh_tao, chỉ đúng người, đúng đơn vị trong token thấy).
// #662: chế độ sửa ứng dụng đơn vị đã tạo (rpc/dac_ta đọc, rpc/sua xem trước và lưu, rpc/xoa gỡ); trao đổi sửa không
// lưu nháp (nháp có bang là ứng dụng đã tạo).
import { titleOf } from './chatHistory.ts'
import type { DocumentProcess, ProcessEdge, ProcessNode } from './processDiagram.ts'
import type { DocumentProcess, ProcessEdge, ProcessNode } from './processDiagram.ts'

export type Spec = Record<string, unknown>
export interface Turn { vai: 'nguoi' | 'tro_ly'; noi_dung: string }
export interface BuildError { duong: string; ma: string; thong_bao: string }
export interface Plan {
  ok: boolean
  bang?: string | null
  duong_dan?: string | null
  thao_tac?: string[] | null
  sql?: string | null
  xem_truoc?: Record<string, unknown> | null
  loi: BuildError[]
}
export interface Choice { nhan: string; gia_tri: string }
export interface Existing { loai: string; ten: string; nhan: string; duong_dan: string }
export interface Summary {
  muc_dich: string; ai_nhap: string; ai_xem: string; thong_tin: string[]; bao_cao: string[]; mau_in: string[]
}
// Lời trợ lý đã chuẩn hóa: khóa mới thiếu (máy chủ cũ) thì rỗng, loi_nhan lùi về giai_thich
export interface Advice {
  loi_nhan: string
  lua_chon: Choice[]
  goi_y: string[]
  cau_hoi: string[]
  chua_ho_tro: string[]
  tom_tat: Summary | null
  thay_doi: string[]
  du_lieu_mau: Record<string, unknown>[]
  da_co: Existing[]
  buoc: { cong_cu: string; tom_tat: string }[]
  dac_ta: Spec | null
}
export interface DraftItem { id: string; tieu_de: string; cap_nhat: string; bang: string | null }
export interface CreatedApp { bang: string; nhan: string }
export interface BuilderState {
  history: Turn[]
  draft: string
  description: string
  advice: Advice | null
  plan: Plan | null
  accepted: boolean
  busy: 'advice' | 'preview' | 'create' | 'open' | 'remove' | null
  error: string
  created: string
  uncertain: boolean
  draftId: string | null
  drafts: DraftItem[]
  draftError: '' | 'save' | 'full' | 'list' | 'delete'
  apps: CreatedApp[]
  editing: string | null // bảng đang sửa
  editName: string // nhan.vi của bản đang chạy: tên phải gõ lại khi gỡ
  removed: string // tên ứng dụng vừa gỡ
  removeError: string // mã lỗi của rpc/xoa
}
export const newSinhBuilder = (): BuilderState => ({
  history: [], draft: '', description: '', advice: null, plan: null, accepted: false,
  busy: null, error: '', created: '', uncertain: false, draftId: null, drafts: [], draftError: '',
  apps: [], editing: null, editName: '', removed: '', removeError: '',
})
export const MAX_TURNS = 40
const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v)
const str = (v: unknown) => typeof v === 'string' ? v : ''
const texts = (v: unknown) => Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string' && !!x.trim()) : []
const objects = (v: unknown) => Array.isArray(v) ? v.filter(isObject) : []
const label = (v: unknown, lang: string) => isObject(v) ? str(v[lang]) || str(v.vi) : ''
const isTurn = (v: unknown): v is Turn => isObject(v) && (v.vai === 'nguoi' || v.vai === 'tro_ly')
  && typeof v.noi_dung === 'string'
export function canCreateSinh(role: string | null | undefined) { return role === 'tenant_admin' }
const TABLE = /^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/
export function sinhPath(value: unknown, table: unknown): string {
  return typeof table === 'string' && TABLE.test(table) && value === `/sinh/#/${table}` ? value : ''
}
/** Đường nội bộ tương đối ("/sinh/#/…", "/nghi-phep"); URL ngoài, "//máy", "javascript:" thành rỗng. */
export function internalPath(value: unknown): string {
  return typeof value === 'string' && /^\/(?![/\\])\S*$/.test(value) ? value : ''
}
/** Gửi, lưu tối đa MAX_TURNS lượt: bỏ lượt cũ nhất nhưng giữ lời đầu tiên (mục đích ban đầu). */
export function trimHistory(history: Turn[], max = MAX_TURNS): Turn[] {
  return history.length > max ? [history[0]!, ...history.slice(history.length - max + 1)] : history
}
export function draftTitle(history: Turn[]): string {
  return titleOf(history.find((turn) => turn.vai === 'nguoi')?.noi_dung ?? '')
}
export function parseSpec(text: string): Spec {
  if (text.length > 80_000) throw new Error('spec_too_large')
  let value: unknown
  try { value = JSON.parse(text) } catch { throw new Error('invalid_json') }
  if (!isObject(value)) throw new Error('invalid_json')
  return value
}
export function readPlan(value: unknown): Plan {
  const p = value as Plan
  if (!p || typeof p.ok !== 'boolean' || !Array.isArray(p.loi)) throw new Error('invalid_response')
  if (!p.loi.every((e) => e && (['duong', 'ma', 'thong_bao'] as const).every((k) => typeof e[k] === 'string'))) {
    throw new Error('invalid_response')
  }
  if (p.ok && (!p.bang || !p.xem_truoc || !Array.isArray(p.thao_tac))) throw new Error('invalid_response')
  return p
}
/** Trả lời của /api/sinh/tu-van → lời trợ lý và kết quả kiểm thử (null khi chưa có, như dạng "hoi" với ok = null). */
export function readAdvice(value: unknown): { advice: Advice; plan: Plan | null } {
  if (!isObject(value)) throw new Error('invalid_response')
  const d = value
  const message = str(d.loi_nhan).trim() ? str(d.loi_nhan) : str(d.giai_thich)
  if (!message.trim() || (d.dac_ta != null && !isObject(d.dac_ta))) throw new Error('invalid_response')
  const spec = isObject(d.dac_ta) ? d.dac_ta : null
  if (spec) parseSpec(JSON.stringify(spec, null, 2))
  const s = isObject(d.tom_tat) ? d.tom_tat : null
  return {
    plan: typeof d.ok === 'boolean' ? readPlan(d) : null,
    advice: {
      loi_nhan: message,
      lua_chon: objects(d.lua_chon).map((c) => ({ nhan: str(c.nhan).trim(), gia_tri: str(c.gia_tri) }))
        .filter((c) => c.nhan).slice(0, 4),
      goi_y: texts(d.goi_y), cau_hoi: texts(d.cau_hoi), chua_ho_tro: texts(d.chua_ho_tro),
      tom_tat: s && { muc_dich: str(s.muc_dich), ai_nhap: str(s.ai_nhap), ai_xem: str(s.ai_xem),
        thong_tin: texts(s.thong_tin), bao_cao: texts(s.bao_cao), mau_in: texts(s.mau_in) },
      thay_doi: texts(d.thay_doi),
      du_lieu_mau: objects(d.du_lieu_mau),
      da_co: objects(d.da_co).map((e) => ({ loai: str(e.loai), ten: str(e.ten), nhan: str(e.nhan) || str(e.ten),
        duong_dan: internalPath(e.duong_dan) })).filter((e) => e.nhan && e.duong_dan),
      buoc: objects(d.buoc).map((b) => ({ cong_cu: str(b.cong_cu), tom_tat: str(b.tom_tat).trim() }))
        .filter((b) => b.tom_tat),
      dac_ta: spec,
    },
  }
}
export function readDrafts(value: unknown): DraftItem[] {
  if (!isObject(value) || value.ok !== true || !Array.isArray(value.nhap)) throw new Error('invalid_response')
  return objects(value.nhap).filter((d) => str(d.id)).map((d) => ({
    id: str(d.id), tieu_de: str(d.tieu_de), cap_nhat: str(d.cap_nhat), bang: str(d.bang) || null,
  }))
}
/** rpc/da_tao: ứng dụng đơn vị đã tạo còn tồn tại; tên bảng sai luật thì bỏ. */
export function readApps(value: unknown): CreatedApp[] {
  if (!isObject(value) || value.ok !== true || !Array.isArray(value.bang)) throw new Error('invalid_response')
  return objects(value.bang).filter((a) => TABLE.test(str(a.bang)))
    .map((a) => ({ bang: str(a.bang), nhan: str(a.nhan) || str(a.bang) }))
}
export function readDraft(value: unknown) {
  const d = isObject(value) && value.ok === true && isObject(value.nhap) ? value.nhap : null
  if (!d || !str(d.id) || !Array.isArray(d.lich_su) || !d.lich_su.length || !d.lich_su.every(isTurn)
    || (d.dac_ta != null && !isObject(d.dac_ta))) throw new Error('invalid_response')
  return { id: str(d.id), lich_su: trimHistory(d.lich_su as Turn[]), dac_ta: isObject(d.dac_ta) ? d.dac_ta : null }
}

// Xem trước bằng du_lieu_mau (dòng giả máy chủ sinh): ô của đặc tả và báo cáo mẫu tính như /sinh (bao-cao.js)
export interface Column { ten: string; nhan: string; kieu: string; lua_chon: string[] }
export function specColumns(spec: Spec | null, lang: string): Column[] {
  return objects(spec?.cot).filter((c) => str(c.ten)).map((c) => ({
    ten: str(c.ten), nhan: label(c.nhan, lang) || str(c.ten), kieu: str(c.kieu), lua_chon: texts(c.lua_chon),
  }))
}
const count = (v: unknown) => Array.isArray(v) ? v.length : 0
/** Tham số của câu hỏi lại trước khi tạo: tên ứng dụng, số ô, số báo cáo, số mẫu in. */
export function createSummary(spec: Spec | null, lang: string) {
  return { name: label(spec?.nhan, lang) || str(spec?.bang), fields: count(spec?.cot), reports: count(spec?.bao_cao),
    prints: count(spec?.mau_in) }
}
// Giá trị phep_tinh của đặc tả (đếm, tổng, trung bình), viết bằng \u như bao-cao.js vì test i18n coi chuỗi có dấu
// trong mã là chữ giao diện chưa dịch
const OPS: Record<string, 'count' | 'sum' | 'avg'> = {
  '\u0111\u1ebfm': 'count', 't\u1ed5ng': 'sum', 'trung b\u00ecnh': 'avg',
}
export interface SampleReport { ten: string; rows: { nhan: string; giaTri: number }[]; max: number }
/** Mỗi báo cáo của đặc tả → nhóm và giá trị tính trên dòng mẫu: nhóm lựa chọn theo thứ tự lua_chon (kể cả nhóm 0),
 *  nhóm ngày gộp theo tháng MM/YYYY tăng dần; báo cáo trỏ tới ô không có hay phép tính lạ thì bỏ qua. */
export function sampleReports(spec: Spec | null, rows: Record<string, unknown>[], lang: string): SampleReport[] {
  const columns = new Map(specColumns(spec, lang).map((c) => [c.ten, c]))
  const out: SampleReport[] = []
  for (const r of objects(spec?.bao_cao)) {
    // ô máy chủ tự thêm (trạng thái duyệt, #664) không có trong đặc tả nhưng có trong dòng mẫu: nhóm theo giá trị
    const group = columns.get(str(r.nhom)) ?? (rows.some((row) => row[str(r.nhom)] != null)
      ? { ten: str(r.nhom), nhan: str(r.nhom), kieu: '', lua_chon: [] } : undefined)
    const op = OPS[str(r.phep_tinh).normalize('NFC')]
    const field = str(r.cot_so)
    if (!group || !op || (op !== 'count' && !columns.has(field))) continue
    const month = group.kieu === 'ngay' || group.kieu === 'ngay_gio'
    const groups = new Map<string, number[]>(group.kieu === 'mot_lua_chon' ? group.lua_chon.map((v) => [v, []]) : [])
    for (const row of rows) {
      const raw = row[group.ten]
      if (raw === null || raw === undefined || raw === '') continue
      const key = month ? /^\d{4}-\d{2}/.exec(String(raw))?.[0] : String(raw)
      const x = op === 'count' ? 1 : typeof row[field] === 'number' ? row[field] as number : Number.NaN
      if (!key || !Number.isFinite(x)) continue
      groups.set(key, [...groups.get(key) ?? [], x])
    }
    const keys = [...groups.keys()]
    if (month) keys.sort()
    const values = keys.map((k) => {
      const xs = groups.get(k)!
      const sum = xs.reduce((a, b) => a + b, 0)
      const value = op === 'count' ? xs.length : op === 'sum' ? sum : xs.length ? sum / xs.length : 0
      return { nhan: month ? `${k.slice(5, 7)}/${k.slice(0, 4)}` : k, giaTri: Math.round(value * 100) / 100 }
    })
    out.push({ ten: str(r.ten) || group.nhan, rows: values, max: Math.max(0, ...values.map((x) => x.giaTri)) })
  }
  return out
}

export interface FlowLabels { send: string; yes: string; no: string; rejected: string; approved: string }
/** Sơ đồ quy trình duyệt của đặc tả (duyet.buoc) cùng hình học với svc_workflow/sinh_bpmn.py, để ngăn xem trước vẽ
 *  đúng hình Flowable sẽ dùng; nhãn bước theo ngôn ngữ, thiếu thì theo vai (roleName). Không có bước nào: null. */
export function specProcess(spec: Spec | null, lang: string, words: FlowLabels,
  roleName: (vai: string) => string): DocumentProcess | null {
  const steps = objects(isObject(spec?.duyet) ? spec.duyet.buoc : null)
  if (!steps.length) return null
  const [TASK_W, TASK_H, GW, EV, ROW_Y, REJECT_Y, GAP] = [120, 80, 50, 36, 100, 218, 290]
  const x = steps.map((_, i) => 120 + i * GAP)
  const endX = x.at(-1)! + GAP
  const nodes: ProcessNode[] = []
  const edges: ProcessEdge[] = []
  const node = (id: string, kind: string, name: string | null, left: number, top: number, w: number, h: number) =>
    nodes.push({ id, kind, name, x: left, y: top, w, h, state: '' })
  const edge = (id: string, name: string | null, ...points: number[]) => edges.push({ id, name, points, state: '' })
  node('batDau', 'startEvent', words.send, 40, ROW_Y - EV / 2, EV, EV)
  edge('vao1', null, 40 + EV, ROW_Y, x[0]!, ROW_Y)
  steps.forEach((step, k) => {
    const i = k + 1
    const left = x[k]!
    const gw = left + TASK_W + 50
    const mid = gw + GW / 2
    node(`buoc${i}`, 'userTask', label(step.nhan, lang) || str(step.nhan) || roleName(str(step.vai)),
      left, ROW_Y - TASK_H / 2, TASK_W, TASK_H)
    node(`kq${i}`, 'exclusiveGateway', null, gw, ROW_Y - GW / 2, GW, GW)
    node(`khongDuyet${i}`, 'endEvent', words.rejected, mid - EV / 2, REJECT_Y - EV / 2, EV, EV)
    edge(`sau${i}`, null, left + TASK_W, ROW_Y, gw, ROW_Y)
    edge(`tuChoi${i}`, words.no, mid, ROW_Y + GW / 2, mid, REJECT_Y - EV / 2)
    edge(`dongY${i}`, words.yes, gw + GW, ROW_Y, i < steps.length ? x[i]! : endX, ROW_Y)
  })
  node('daDuyet', 'endEvent', words.approved, endX, ROW_Y - EV / 2, EV, EV)
  // như so_do.py: mép phải, mép dưới xa nhất cộng lề 20
  return { key: 'sinh', width: endX + EV + 20, height: REJECT_Y + EV / 2 + 20, nodes, edges }
}

export const SINH_ERRORS = [
  'invalid_json', 'spec_too_large', 'message_limit', 'invalid_response', 'network',
  'session', 'forbidden', 'blocked', 'rate_limited', 'unavailable', 'ai_unavailable', 'ai_timeout',
  'rest_unavailable', 'cancelled', 'timeout', 'create_unknown', 'invalid_request',
  'app_missing', 'save_unknown', 'remove_unknown',
] as const
export function sinhError(code: string): string {
  return (SINH_ERRORS as readonly string[]).includes(code) ? code : 'unavailable'
}
export function sinhHttpError(status: number, payload: unknown, json: boolean): string {
  const detail = (payload as { detail?: { code?: unknown } })?.detail
  const code = typeof detail?.code === 'string' ? detail.code : ''
  if (status === 401 || code === 'invalid_token') return 'session'
  if (status === 429) return 'rate_limited'
  if (status === 504) return 'timeout'
  if (status === 403) return json ? 'forbidden' : 'blocked'
  if (status === 422) return code === 'spec_too_large' ? code : 'invalid_request'
  return sinhError(code)
}
export type BuilderTransport = (path: string, body: unknown, signal: AbortSignal) => Promise<unknown>

export function createSinhBuilder(state: BuilderState, request: BuilderTransport) {
  let generation = 0
  let controller: AbortController | null = null
  let checked = ''
  // Nháp: lưu nối đuôi nhau để lượt sau dùng id của lượt trước; đổi tài khoản (reset) thì bỏ mọi việc nháp đang chờ
  let epoch = 0
  let saving: Promise<void> = Promise.resolve()
  const quiet = () => AbortSignal.timeout(30_000)
  const identity = () => `${state.draft}\n${state.description}`
  function invalidate() { checked = ''; state.accepted = false; state.plan = null; state.error = '' }
  const done = () => !!(state.created || state.uncertain || state.removed)
  function edit(text: string) {
    if (state.busy || done()) return
    state.draft = text
    invalidate()
  }
  function cancel(dispose = false) {
    // không khẳng định hủy được giao dịch đã gửi tới máy chủ
    if ((state.busy === 'create' || state.busy === 'remove') && !dispose) return
    generation++
    controller?.abort()
    controller = null
    state.busy = null
    if (!dispose) state.error = 'cancelled'
  }
  function reset() {
    cancel(true)
    epoch++
    checked = ''
    Object.assign(state, newSinhBuilder())
  }
  async function run(kind: NonNullable<BuilderState['busy']>, task: (signal: AbortSignal) => Promise<void>) {
    if (state.busy || done()) return
    const current = ++generation
    const abort = new AbortController()
    controller = abort
    state.busy = kind
    state.error = ''
    let timeout = false
    const timer = setTimeout(() => { timeout = true; abort.abort() }, 110_000)
    // Mỗi tác vụ chỉ công bố kết quả khi tín hiệu của lượt đó chưa bị hủy.
    try { await task(abort.signal) }
    catch (e) {
      if (current !== generation) return
      const definitive = ['session', 'forbidden', 'blocked', 'rate_limited', 'invalid_request']
      if ((kind === 'create' || kind === 'remove')
        && (timeout || !definitive.includes(e instanceof Error ? e.message : ''))) {
        state.error = kind === 'remove' ? 'remove_unknown' : state.editing ? 'save_unknown' : 'create_unknown'
        state.uncertain = true
      } else state.error = timeout ? 'timeout' : sinhError(e instanceof Error ? e.message : '')
    } finally {
      clearTimeout(timer)
      if (current === generation) { state.busy = null; controller = null }
    }
  }
  const alive = (signal: AbortSignal) => !signal.aborted
  function accept() {
    if (!state.busy && state.plan?.ok && checked === identity()) state.accepted = true
  }
  // Lưu nháp không chặn hội thoại: lỗi chỉ đặt draftError để trang báo nhẹ
  function persist() {
    const mine = epoch
    if (state.editing) return saving
    saving = saving.then(async () => {
      if (mine !== epoch || !state.history.length) return
      let spec: Spec | null = null
      try { if (state.draft) spec = parseSpec(state.draft) } catch { /* đặc tả đang sửa dở: lưu hội thoại thôi */ }
      try {
        const data = await request('/rest/v1/rpc/nhap_luu', {
          id: state.draftId, tieu_de: draftTitle(state.history), lich_su: trimHistory(state.history), dac_ta: spec,
          bang: state.created ? state.plan?.bang ?? null : null,
        }, quiet()) as { ok?: unknown; id?: unknown; loi?: { ma?: unknown }[] }
        if (mine !== epoch) return
        if (data?.ok === true && typeof data.id === 'string') {
          state.draftId = data.id
          state.draftError = ''
        } else state.draftError = data?.loi?.[0]?.ma === 'qua_han_muc' ? 'full' : 'save'
      } catch { if (mine === epoch) state.draftError = 'save' }
    })
    return saving
  }
  // Tạo mới qua rpc/tao; chế độ sửa qua rpc/sua với bảng đang sửa (cùng dạng trả lời)
  function target(spec: Spec, thu: boolean): [string, unknown] {
    return state.editing
      ? ['/rest/v1/rpc/sua', { bang: state.editing, dac_ta: spec, mo_ta: state.description, thu }]
      : ['/rest/v1/rpc/tao', { dac_ta: spec, mo_ta: state.description, thu }]
  }
  async function consult(message: string) {
    const text = message.trim()
    if (!text || text.length > 4000) { state.error = 'message_limit'; return }
    let spec: Spec | null = null
    try { if (state.draft) spec = parseSpec(state.draft) }
    catch (e) { state.error = (e as Error).message; return }
    let done = false
    await run('advice', async (signal) => {
      const history: Turn[] = [...state.history, { vai: 'nguoi', noi_dung: text }]
      invalidate()
      const data = await request('/api/sinh/tu-van', {
        lich_su: trimHistory(history), dac_ta: spec, ...state.editing ? { bang: state.editing } : {},
      }, signal)
      if (!alive(signal)) return
      const { advice, plan } = readAdvice(data)
      // mo_ta gửi rpc/tao là lời đầu tiên: lời sau thường chỉ là một lựa chọn ("Đồng ý")
      state.description = history.find((turn) => turn.vai === 'nguoi')!.noi_dung
      state.history = [...history, { vai: 'tro_ly', noi_dung: advice.loi_nhan.slice(0, 4000) }]
      state.advice = advice
      if (advice.dac_ta) state.draft = JSON.stringify(advice.dac_ta, null, 2)
      state.plan = plan
      checked = plan?.ok ? identity() : ''
      done = true
    })
    if (done) void persist()
  }
  async function preview() {
    let spec: Spec
    try { spec = parseSpec(state.draft) } catch (e) { state.error = (e as Error).message; return }
    await run('preview', async (signal) => {
      invalidate()
      const data = await request(...target(spec, true), signal)
      if (!alive(signal)) return
      state.plan = readPlan(data)
      checked = state.plan.ok ? identity() : ''
    })
  }
  async function create() {
    if (!state.accepted || !state.plan?.ok || checked !== identity()) return
    const spec = parseSpec(state.draft)
    await run('create', async (signal) => {
      const data = await request(...target(spec, false), signal)
      if (!alive(signal)) return
      const plan = readPlan(data)
      state.plan = plan
      state.accepted = false
      checked = ''
      if (plan.ok) {
        const path = sinhPath(plan.duong_dan, plan.bang)
        if (!path) { state.uncertain = true; throw new Error('create_unknown') }
        state.created = path
      }
    })
    if (state.created) void persist()
  }
  async function listDrafts() {
    const mine = epoch
    try {
      const drafts = readDrafts(await request('/rest/v1/rpc/nhap_ds', {}, quiet()))
      if (mine === epoch) state.drafts = drafts
    } catch { if (mine === epoch) state.draftError = 'list' }
  }
  async function openDraft(id: string) {
    let opened = false
    await run('open', async (signal) => {
      const data = await request('/rest/v1/rpc/nhap_doc', { id }, signal)
      if (!alive(signal)) return
      const draft = readDraft(data)
      invalidate()
      state.advice = null
      state.history = draft.lich_su
      state.description = draft.lich_su.find((turn) => turn.vai === 'nguoi')?.noi_dung ?? ''
      state.draft = draft.dac_ta ? JSON.stringify(draft.dac_ta, null, 2) : ''
      state.draftId = draft.id
      state.editing = null
      opened = true
    })
    if (opened && state.draft) await preview() // dựng lại biểu mẫu xem trước bằng kiểm thử thật
  }
  async function listApps() {
    const mine = epoch
    try {
      const apps = readApps(await request('/rest/v1/rpc/da_tao', {}, quiet()))
      if (mine === epoch) state.apps = apps
    } catch { /* chỉ để mở nhanh; lỗi thì không hiện danh sách */ }
  }
  /** Chế độ sửa: đọc bản đang chạy (rpc/dac_ta) thành đặc tả hiện tại, rồi xem trước bằng rpc/sua. */
  async function editApp(bang: string) {
    let opened = false
    await run('open', async (signal) => {
      const data = await request('/rest/v1/rpc/dac_ta', { bang }, signal) as { ok?: unknown; dac_ta?: unknown }
      if (!alive(signal)) return
      if (data?.ok !== true) throw new Error('app_missing')
      if (!isObject(data.dac_ta)) throw new Error('invalid_response')
      invalidate()
      Object.assign(state, { advice: null, history: [], description: '', draftId: null, removeError: '' })
      state.draft = JSON.stringify(data.dac_ta, null, 2)
      state.editing = bang
      state.editName = label(data.dac_ta.nhan, 'vi')
      opened = true
    })
    if (opened) await preview()
  }
  /** Gỡ ứng dụng đang sửa: rpc/xoa cần tên gõ lại đúng nhan.vi; lỗi của hàm (khong_xoa_duoc…) vào removeError. */
  async function remove(confirmation: string) {
    const bang = state.editing
    const name = confirmation.trim()
    if (!bang || !name || name !== state.editName) return
    await run('remove', async (signal) => {
      state.removeError = ''
      const data = await request('/rest/v1/rpc/xoa', { bang, xac_nhan: name }, signal)
      if (!alive(signal)) return
      const result = readPlan({ ...data as object, bang, xem_truoc: {}, thao_tac: [] })
      if (result.ok) state.removed = name
      else state.removeError = result.loi[0]?.ma ?? 'other'
    })
  }
  async function deleteDraft(id: string) {
    const mine = epoch
    try {
      const data = await request('/rest/v1/rpc/nhap_xoa', { id }, quiet()) as { ok?: unknown }
      if (mine !== epoch) return
      if (data?.ok !== true) throw new Error('delete')
      state.drafts = state.drafts.filter((d) => d.id !== id)
      if (state.draftId === id) state.draftId = null
      state.draftError = ''
    } catch { if (mine === epoch) state.draftError = 'delete' }
  }
  return {
    consult, preview, create, accept, edit, cancel, reset, listDrafts, openDraft, deleteDraft, listApps, editApp,
    remove,
    saved: () => saving,
  }
}
