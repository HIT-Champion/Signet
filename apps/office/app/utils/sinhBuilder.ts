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

// #637: trạng thái thuần, dùng cùng đường gọi cho trang và test; không lưu hội thoại vào trình duyệt.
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
export interface Advice extends Plan {
  giai_thich: string
  goi_y: string[]
  cau_hoi: string[]
  chua_ho_tro: string[]
  dac_ta: Spec
}
export interface BuilderState {
  history: Turn[]
  draft: string
  description: string
  advice: Advice | null
  plan: Plan | null
  accepted: boolean
  busy: 'advice' | 'preview' | 'create' | null
  error: string
  created: string
  uncertain: boolean
}
export const newSinhBuilder = (): BuilderState => ({
  history: [], draft: '', description: '', advice: null, plan: null, accepted: false,
  busy: null, error: '', created: '', uncertain: false,
})
export function canCreateSinh(role: string | null | undefined) { return role === 'tenant_admin' }
export function sinhPath(value: unknown, table: unknown): string {
  return typeof table === 'string' && /^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(table)
    && value === `/sinh/#/${table}` ? value : ''
}
export function parseSpec(text: string): Spec {
  if (text.length > 80_000) throw new Error('spec_too_large')
  let value: unknown
  try { value = JSON.parse(text) } catch { throw new Error('invalid_json') }
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('invalid_json')
  return value as Spec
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
export const SINH_ERRORS = [
  'invalid_json', 'spec_too_large', 'history_limit', 'message_limit', 'invalid_response', 'network',
  'session', 'forbidden', 'blocked', 'rate_limited', 'unavailable', 'ai_unavailable', 'ai_timeout',
  'rest_unavailable', 'cancelled', 'timeout', 'create_unknown', 'invalid_request',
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
  const identity = () => `${state.draft}\n${state.description}`
  function invalidate() { checked = ''; state.accepted = false; state.plan = null; state.error = '' }
  function edit(text: string) {
    if (state.busy || state.created || state.uncertain) return
    state.draft = text
    invalidate()
  }
  function cancel(dispose = false) {
    if (state.busy === 'create' && !dispose) return // không khẳng định hủy được giao dịch đã gửi tới máy chủ
    generation++
    controller?.abort()
    controller = null
    state.busy = null
    if (!dispose) state.error = 'cancelled'
  }
  async function run(kind: NonNullable<BuilderState['busy']>, task: (signal: AbortSignal) => Promise<void>) {
    if (state.busy || state.created || state.uncertain) return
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
      if (kind === 'create' && (timeout || !definitive.includes(e instanceof Error ? e.message : ''))) {
        state.error = 'create_unknown'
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
  async function consult(message: string) {
    const text = message.trim()
    if (!text || text.length > 4000) { state.error = 'message_limit'; return }
    if (state.history.length + 2 > 20) { state.error = 'history_limit'; return }
    let spec: Spec | null = null
    try { if (state.draft) spec = parseSpec(state.draft) }
    catch (e) { state.error = (e as Error).message; return }
    await run('advice', async (signal) => {
      const history: Turn[] = [...state.history, { vai: 'nguoi', noi_dung: text }]
      invalidate()
      const data = await request('/api/sinh/tu-van', { lich_su: history, dac_ta: spec }, signal) as Advice
      if (!alive(signal)) return
      const plan = readPlan(data)
      if (typeof data.giai_thich !== 'string' || !data.giai_thich.trim()
        || !data.dac_ta || typeof data.dac_ta !== 'object' || Array.isArray(data.dac_ta)
        || !(['goi_y', 'cau_hoi', 'chua_ho_tro'] as const).every((k) => Array.isArray(data[k])
          && data[k].every((x: unknown) => typeof x === 'string'))) throw new Error('invalid_response')
      parseSpec(JSON.stringify(data.dac_ta, null, 2))
      state.description = text
      state.history = [...history, { vai: 'tro_ly', noi_dung: data.giai_thich.slice(0, 4000) }]
      state.advice = data
      state.draft = JSON.stringify(data.dac_ta, null, 2)
      state.plan = plan
      checked = plan.ok ? identity() : ''
    })
  }
  async function preview() {
    let spec: Spec
    try { spec = parseSpec(state.draft) } catch (e) { state.error = (e as Error).message; return }
    await run('preview', async (signal) => {
      invalidate()
      const data = await request('/rest/v1/rpc/tao',
        { dac_ta: spec, mo_ta: state.description, thu: true }, signal)
      if (!alive(signal)) return
      state.plan = readPlan(data)
      checked = state.plan.ok ? identity() : ''
    })
  }
  async function create() {
    if (!state.accepted || !state.plan?.ok || checked !== identity()) return
    const spec = parseSpec(state.draft)
    await run('create', async (signal) => {
      const data = await request('/rest/v1/rpc/tao',
        { dac_ta: spec, mo_ta: state.description, thu: false }, signal)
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
  }
  return { consult, preview, create, accept, edit, cancel }
}
