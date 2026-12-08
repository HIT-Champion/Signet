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
import {
  accountFingerprint,
  browserSessionSync,
  sessionReturnTo,
  type SessionNotice,
} from '~/utils/sessionSync'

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
let pending: Promise<void> = Promise.resolve()
let noticeVersion = 0
let latestNotice: SessionNotice | null = null
const SYNC_RETURN = 'signet-session-return'
const followFlag = (n: SessionNotice) => (n.kind === 'login' ? `login:${n.account}` : 'logout')

async function stable() {
  sync?.check()
  let observed: Promise<void>
  do {
    observed = pending
    await observed
  } while (observed !== pending)
  if (changing) throw new Error('session_changed')
}

async function followSession(n: SessionNotice, version: number) {
  if (changing) return
  const path = window.location.pathname
  const publicPage = path === '/trang-thai' || path === '/xac-thuc' || path.startsWith('/xac-thuc/')
  const m = await getManager()
  const current = user.value ?? (await m.getUser())
  const sameAccount =
    n.kind === 'login' &&
    current &&
    n.account === (await accountFingerprint(m.settings.authority, current.profile.sub))
  if (version !== noticeVersion || sameAccount) return
  if (changing) return
  if (publicPage) {
    // Giữ nguyên trang công khai, nhưng không để token cũ sống lại khi đi vào trang có đăng nhập.
    user.value = null
    dropDrafts()
    dropChatHistory()
    sessionStorage.setItem(SYNC_RETURN, followFlag(n))
    m.stopSilentRenew()
    await m.removeUser()
    return
  }
  changing = true
  epoch++
  user.value = null
  // Dừng tải tài nguyên. Che và vô hiệu hóa UI cũ trước khi chuyển sang document mới.
  window.stop()
  const app = document.getElementById('__nuxt')
  if (app) {
    app.inert = true
    app.style.visibility = 'hidden'
  }
  dropDrafts()
  dropChatHistory()
  try {
    sessionStorage.setItem(SYNC_RETURN, followFlag(n))
  } catch {
    /* oidc vẫn dùng userStore riêng */
  }
  try {
    m.stopSilentRenew()
    await m.removeUser()
  } finally {
    // Đăng xuất ở tab khác phải ở lại màn công khai, không SSO lại trước khi logout server hoàn tất.
    const returnTo =
      path !== '/dang-nhap' && path !== '/phien-dang-nhap'
        ? path + window.location.search + window.location.hash
        : '/'
    const kind = latestNotice?.kind ?? n.kind
    try {
      sessionStorage.setItem(SYNC_RETURN, followFlag(latestNotice ?? n))
    } catch {
      /* giữ đường đi an toàn */
    }
    window.location.replace(kind === 'logout' ? '/phien-dang-nhap' : sessionReturnTo(returnTo))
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
      m.events.addUserLoaded((u) => {
        if (!changing) user.value = u
      })
      m.events.addUserUnloaded(() => {
        user.value = null
      })
      m.events.addSilentRenewError(() => {
        user.value = null
      })
      sync = browserSessionSync(cfg.realm, cfg.clientId, (n) => {
        latestNotice = n
        pending = followSession(n, ++noticeVersion)
        void pending.catch(() => {
          /* giữ lỗi để stable() chặn phục hồi phiên cũ */
        })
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
    await stable()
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
        await stable()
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
    await stable()
    await m.signinRedirect({ state: { returnTo } })
  }

  async function finishLogin(): Promise<string> {
    const m = await getManager()
    const previous = await m.getUser()
    const u = await m.signinRedirectCallback()
    await stable()
    user.value = u
    const account = await accountFingerprint(m.settings.authority, u.profile.sub)
    await stable()
    const accountChanged =
      previous && (await accountFingerprint(m.settings.authority, previous.profile.sub)) !== account
    await stable()
    if (accountChanged) {
      dropDrafts()
      dropChatHistory()
    }
    // Callback do tab khác yêu cầu chỉ nhận phiên SSO, không phát lại gây vòng lặp mọi tab.
    let following = false
    try {
      following = sessionStorage.getItem(SYNC_RETURN) === `login:${account}`
      sessionStorage.removeItem(SYNC_RETURN)
    } catch {
      /* nếu storage bị chặn, oidc userStore cũng không hoạt động */
    }
    if (!following) {
      sync?.publish('login', account)
    }
    const state = u.state as { returnTo?: string } | undefined
    return sessionReturnTo(state?.returnTo)
  }

  async function logout(): Promise<void> {
    await stable()
    const m = await getManager()
    await stable()
    changing = true
    epoch++
    user.value = null
    sync?.publish('logout')
    dropDrafts()
    dropChatHistory() // lịch sử trò chuyện của trang Hỏi đáp (utils/chatHistory.ts) không ở lại máy dùng chung
    try {
      await m.signoutRedirect()
    } catch {
      try {
        await m.removeUser()
      } finally {
        try {
          sessionStorage.setItem(SYNC_RETURN, 'logout-failed')
        } catch {
          /* không chuyển nơi lưu token */
        }
        window.location.replace('/phien-dang-nhap')
      }
    }
  }

  async function accessToken(): Promise<string> {
    await stable()
    let u = user.value
    if (!u || u.expired) u = await restore()
    if (!u) {
      await login(window.location.pathname + window.location.search)
      throw new Error('session')
    }
    await stable()
    return u.access_token
  }

  async function retryLogout(): Promise<void> {
    const m = await getManager()
    await m.signoutRedirect({ client_id: m.settings.client_id })
  }

  return { user, claims, restore, login, finishLogin, logout, retryLogout, accessToken }
}
