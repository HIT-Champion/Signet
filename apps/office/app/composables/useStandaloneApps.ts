// Copyright 2026 Signet Team
// SPDX-License-Identifier: Apache-2.0
import { useI18n } from 'vue-i18n'

export interface StandaloneApp {
  code: string
  bang: string
  title: string
  description: string
  write: boolean
  steps: number[]
  definition: Record<string, unknown> | null
  spec: { duyet?: { buoc: { nhan: { vi: string } }[] } } | null
}
export interface AppRow extends Record<string, unknown> {
  id: number
  created_by: string
  created_at: string
  trang_thai?: string
  buoc_duyet?: number
}

export function useStandaloneApps() {
  const auth = useAuth()
  const { t } = useI18n()
  async function request<T>(path: string, method: string, data?: unknown): Promise<T> {
    const profile = method === 'GET' ? 'Accept-Profile' : 'Content-Profile'
    const response = await fetch('/rest/v1/' + path, {
      method, cache: 'no-store', signal: AbortSignal.timeout(20000),
      headers: { Authorization: `Bearer ${await auth.accessToken()}`, [profile]: 'sinh_tao',
        'Content-Type': 'application/json', Prefer: 'return=representation' },
      body: data === undefined ? undefined : JSON.stringify(data),
    })
    const value = await response.json().catch(() => null)
    if (!response.ok || !Array.isArray(value)) {
      throw new Error(value?.message || t('localApps.httpError', { status: response.status }))
    }
    return value as T
  }
  async function list(code?: string) {
    const apps = await request<StandaloneApp[]>('rpc/ung_dung_doc_lap', 'POST', { ma: code ?? null })
    return apps.filter(a => /^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(a.code) && a.bang === 'app__' + a.code)
  }
  function rows(app: StandaloneApp, page: number, limit: number, id?: number) {
    const filter = id ? '&id=eq.' + id : ''
    return request<AppRow[]>(`${app.bang}?order=id.desc&offset=${page * limit}&limit=${limit + 1}${filter}`, 'GET')
  }
  async function change(app: StandaloneApp, method: 'POST' | 'PATCH' | 'DELETE', id?: number, data?: unknown, step?: number) {
    if (method !== 'POST' && (!id || !Number.isSafeInteger(id))) throw new Error(t('localApps.rowMissing'))
    const stepFilter = step ? '&buoc_duyet=eq.' + step : ''
    const path = method === 'POST' ? app.bang : app.bang + '?id=eq.' + id + stepFilter
    const result = await request<AppRow[]>(path, method, data)
    if (result.length !== 1) throw new Error(t('localApps.rowMissing'))
  }
  return { list, rows, change }
}
