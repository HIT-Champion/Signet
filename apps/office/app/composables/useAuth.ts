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

import { UserManager, WebStorageStateStore, type User } from 'oidc-client-ts'
import { browserSessionSync, type SessionNotice } from '~/utils/sessionSync'

// Đăng nhập một lần qua Keycloak (F2.1): luồng Authorization Code + PKCE, token giữ trong sessionStorage của
// tab, tự gia hạn bằng refresh token. Vai trò, đơn vị, phòng đọc từ claim của Hasura trong access token —
// chỉ để vẽ giao diện; quyền thật do Hasura và các dịch vụ kiểm lại ở phía máy chủ.

export type Role = 'clerk' | 'staff' | 'manager' | 'director' | 'tenant_admin'

export interface Claims {
  userId: string
  tenantId: string | null
  departmentId: string | null
  role: Role | null
  name: string
  // tên, không phải họ: firstName của Keycloak là họ và đệm, lastName là tên (scripts/tenants.py, seed/users.csv) — nên
  // tên nằm ở claim family_name
  givenName: string
  username: string
}

interface AppConfig {
  realm: string
  clientId: string
}

const HASURA = 'https://hasura.io/jwt/claims'
const user = ref<User | null>(null)
let manager: Promise<UserManager> | null = null
let sync: ReturnType<typeof browserSessionSync> | null = null
let changing = false
let epoch = 0
const SYNC_RETURN = 'signet-session-return'

function stable() {
  sync?.check()
  if (changing) throw new Error('session_changed')
}

async function followSession(n: SessionNotice) {
  if (changing) return
  changing = true
  epoch++
  user.value = null
  // Dừng tải tài nguyên. Che và vô hiệu hóa UI cũ trước khi chuyển sang document mới.
  window.stop()
  const app = document.getElementById('__nuxt')
  if (app) { app.inert = true; app.style.visibility = 'hidden' }
  dropDrafts()
  dropChatHistory()
  try { sessionStorage.setItem(SYNC_RETURN, n.kind) } catch { /* oidc vẫn dùng userStore riêng */ }
  try {
    const m = await getManager()
    m.stopSilentRenew()
    await m.removeUser()
  } finally {
    // Đăng xuất ở tab khác phải ở lại màn công khai, không SSO lại trước khi logout server hoàn tất.
    window.location.replace(n.kind === 'logout' ? '/phien-dang-nhap' : '/')
  }
}

async function loadConfig(): Promise<AppConfig> {
  try {
    const res = await fetch('/config.json', { cache: 'no-store' })
    if (res.ok) return (await res.json()) as AppConfig
  } catch {
    // dùng mặc định bên dưới
  }
  return { realm: 'moc', clientId: 'app-office' }
}

function decode(token: string): Record<string, unknown> {
  const part = token.split('.')[1] ?? ''
  const bin = atob(part.replace(/-/g, '+').replace(/_/g, '/'))
  const bytes = Uint8Array.from(bin, (c) => c.charCodeAt(0))
  return JSON.parse(new TextDecoder().decode(bytes))
}

export function getManager(): Promise<UserManager> {
  if (!manager) {
    manager = loadConfig().then((cfg) => {
      const origin = window.location.origin
      const m = new UserManager({
        authority: `${origin}/realms/${cfg.realm}`,
        client_id: cfg.clientId,
        redirect_uri: `${origin}/dang-nhap`,
        post_logout_redirect_uri: `${origin}/`,
        response_type: 'code',
        scope: 'openid profile email',
        userStore: new WebStorageStateStore({ store: window.sessionStorage }),
        automaticSilentRenew: true,
        loadUserInfo: false,
      })
      m.events.addUserLoaded((u) => { if (!changing) user.value = u })
      m.events.addUserUnloaded(() => { user.value = null })
      m.events.addSilentRenewError(() => { user.value = null })
      sync = browserSessionSync(cfg.realm, cfg.clientId, (n) => {
        void followSession(n).catch(() => { /* finally đã điều hướng, không phục hồi phiên cũ */ })
      })
      return m
    })
  }
  return manager
}

export function useAuth() {
  const claims = computed<Claims | null>(() => {
    if (!user.value) return null
    const payload = decode(user.value.access_token)
    const h = (payload[HASURA] ?? {}) as Record<string, string>
    const profile = user.value.profile
    return {
      userId: h['x-hasura-user-id'] ?? String(payload.sub),
      tenantId: h['x-hasura-tenant-id'] ?? null,
      departmentId: h['x-hasura-department-id'] ?? null,
      role: (h['x-hasura-default-role'] as Role) ?? null,
      name: profile.name ?? profile.preferred_username ?? '',
      givenName: profile.family_name ?? '',
      username: profile.preferred_username ?? '',
    }
  })

  async function restore(): Promise<User | null> {
    const m = await getManager()
    stable()
    // Nếu xóa userStore bị lỗi, tuyệt đối không phục hồi token cũ ở document tiếp theo.
    if (sessionStorage.getItem(SYNC_RETURN)) return null
    const current = epoch
    const u = await m.getUser()
    if (current !== epoch) throw new Error('session_changed')
    if (u && !u.expired) {
      user.value = u
      return u
    }
    if (u?.refresh_token) {
      try {
        const refreshed = await m.signinSilent()
        stable()
        if (current !== epoch) throw new Error('session_changed')
        user.value = refreshed
        return user.value
      } catch {
        // refresh token hết hạn: đăng nhập lại
      }
    }
    user.value = null
    return null
  }

  async function login(returnTo = '/'): Promise<void> {
    const m = await getManager()
    stable()
    await m.signinRedirect({ state: { returnTo } })
  }

  async function finishLogin(): Promise<string> {
    const u = await (await getManager()).signinRedirectCallback()
    stable()
    user.value = u
    // Callback do tab khác yêu cầu chỉ nhận phiên SSO, không phát lại gây vòng lặp mọi tab.
    let following = false
    try {
      following = sessionStorage.getItem(SYNC_RETURN) === 'login'
      sessionStorage.removeItem(SYNC_RETURN)
    } catch { /* nếu storage bị chặn, oidc userStore cũng không hoạt động */ }
    if (!following) sync?.publish('login')
    const state = u.state as { returnTo?: string } | undefined
    return state?.returnTo && state.returnTo.startsWith('/') ? state.returnTo : '/'
  }

  async function logout(): Promise<void> {
    stable()
    const m = await getManager()
    stable()
    changing = true
    epoch++
    user.value = null
    sync?.publish('logout')
    dropDrafts()
    dropChatHistory()       // lịch sử trò chuyện của trang Hỏi đáp (utils/chatHistory.ts) không ở lại máy dùng chung
    await m.signoutRedirect()
  }

  async function accessToken(): Promise<string> {
    stable()
    let u = user.value
    if (!u || u.expired) u = await restore()
    if (!u) {
      await login(window.location.pathname + window.location.search)
      throw new Error('session')
    }
    stable()
    return u.access_token
  }

  return { user, claims, restore, login, finishLogin, logout, accessToken }
}
