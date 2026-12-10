// Copyright 2026 Signet Team
// SPDX-License-Identifier: Apache-2.0
import { useI18n } from 'vue-i18n'
export function useSinhAdmin() {
  const { t } = useI18n()
  const auth = useAuth()
  const allowed = computed(() => auth.claims.value?.role === 'tenant_admin')
  async function rpc<T>(name: string, body: unknown = {}): Promise<T> {
    if (!allowed.value) throw new Error(t('localApps.onlyaunitadministratorcanperformthis'))
    const response = await fetch(`/rest/v1/rpc/${name}`, {
      method: 'POST', headers: { Authorization: `Bearer ${await auth.accessToken()}`,
        'Content-Type': 'application/json', 'Content-Profile': 'sinh_tao' },
      body: JSON.stringify(body), signal: AbortSignal.timeout(30_000),
    })
    const data = await response.json()
    if (!response.ok) throw new Error(data.message || t('localApps.httpError',{status:response.status}))
    return data as T
  }
  return { allowed, rpc }
}
