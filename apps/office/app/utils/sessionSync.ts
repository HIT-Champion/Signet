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

export interface SessionNotice {
  version: 1
  id: string
  sender: string
  kind: 'login' | 'logout'
  account: string | null
  at: number
}

export function sessionReturnTo(value: unknown): string {
  return typeof value === 'string' &&
    value.startsWith('/') &&
    !value.startsWith('//') &&
    !/[\\\u0000-\u0020]/.test(value)
    ? value
    : '/'
}

export function sessionNotice(value: unknown): SessionNotice | null {
  if (!value || typeof value !== 'object') return null
  const v = value as Record<string, unknown>
  if (
    v.version !== 1 ||
    !['login', 'logout'].includes(String(v.kind)) ||
    typeof v.id !== 'string' ||
    v.id.length > 100 ||
    !v.id ||
    typeof v.sender !== 'string' ||
    v.sender.length > 100 ||
    !v.sender ||
    typeof v.at !== 'number' ||
    !Number.isSafeInteger(v.at) ||
    v.at < 0 ||
    (v.kind === 'login'
      ? typeof v.account !== 'string' || !/^[a-f0-9]{64}$/.test(v.account)
      : v.account !== null)
  )
    return null
  // Chỉ lấy metadata cho điều hướng. Không dùng message làm bằng chứng danh tính/quyền.
  return {
    version: 1,
    id: v.id,
    sender: v.sender,
    kind: v.kind as SessionNotice['kind'],
    account: v.account as string | null,
    at: v.at,
  }
}

/** Dấu so sánh tài khoản, không phải thông tin xác thực hay token. */
export async function accountFingerprint(issuer: string, subject: string) {
  const bytes = new TextEncoder().encode(JSON.stringify([issuer, subject]))
  const digest = await crypto.subtle.digest('SHA-256', bytes)
  return Array.from(new Uint8Array(digest), (v) => v.toString(16).padStart(2, '0')).join('')
}

const newer = (a: SessionNotice, b: SessionNotice) => a.at > b.at || (a.at === b.at && a.id > b.id)

/** Transport tách khỏi luật chống trùng/thứ tự để kiểm mà không cần Vue hoặc browser. */
export function createSessionCoordinator(options: {
  sender: string
  read: () => SessionNotice | null
  write: (notice: SessionNotice) => void
  send: (notice: SessionNotice) => void
  changed: (notice: SessionNotice) => void
  initial: SessionNotice | null
}) {
  let seen = options.initial
  function accept(value: unknown) {
    const n = sessionNotice(value)
    if (!n || n.sender === options.sender || (seen && !newer(n, seen))) return
    const latest = options.read()
    if (latest && newer(latest, n)) return // storage/BC cũ tới sau một lần đổi phiên mới hơn
    seen = n
    options.changed(n)
  }
  return {
    accept,
    check: () => accept(options.read()),
    publish(kind: SessionNotice['kind'], account: string | null = null) {
      const latest = options.read()
      const at = Math.max(Date.now(), (latest?.at ?? 0) + 1, (seen?.at ?? 0) + 1)
      const n: SessionNotice = {
        version: 1,
        sender: options.sender,
        id: crypto.randomUUID(),
        kind,
        account,
        at,
      }
      seen = n
      options.write(n)
      options.send(n)
      return n
    },
  }
}

/** Một kênh cho origin/realm/client; token vẫn chỉ ở sessionStorage riêng từng tab. */
export function browserSessionSync(realm: string, client: string, changed: (n: SessionNotice) => void) {
  const key = `signet-session:${realm}:${client}`
  const seenKey = `${key}:seen`
  function read(store: Storage, name: string): SessionNotice | null {
    try {
      return sessionNotice(JSON.parse(store.getItem(name) ?? 'null'))
    } catch {
      return null
    }
  }
  const latest = () => {
    try {
      return read(localStorage, key)
    } catch {
      return null
    }
  }
  const seen = () => {
    try {
      return read(sessionStorage, seenKey)
    } catch {
      return null
    }
  }
  function remember(n: SessionNotice) {
    try {
      sessionStorage.setItem(seenKey, JSON.stringify(n))
    } catch {
      /* optional */
    }
  }
  let channel: BroadcastChannel | null = null
  try {
    channel = new BroadcastChannel(key)
  } catch {
    /* sự kiện storage thay thế */
  }
  const coordinator = createSessionCoordinator({
    sender: crypto.randomUUID(),
    initial: seen() ?? latest(),
    read: latest,
    write: (n) => {
      remember(n)
      try {
        localStorage.setItem(key, JSON.stringify(n))
      } catch {
        /* BC vẫn dùng được */
      }
    },
    send: (n) => {
      try {
        channel?.postMessage(n)
      } catch {
        /* storage vẫn dùng được */
      }
    },
    changed: (n) => {
      remember(n)
      changed(n)
    },
  })
  const storage = (e: StorageEvent) => {
    if (e.key === key && e.newValue) {
      try {
        coordinator.accept(JSON.parse(e.newValue))
      } catch {
        /* dữ liệu không hợp lệ */
      }
    }
  }
  const focus = () => coordinator.check()
  const visible = () => {
    if (document.visibilityState === 'visible') coordinator.check()
  }
  channel?.addEventListener('message', (e) => coordinator.accept(e.data))
  window.addEventListener('storage', storage)
  window.addEventListener('focus', focus)
  window.addEventListener('pageshow', focus)
  document.addEventListener('visibilitychange', visible)
  // Tab đã tải lại sau khi bị đóng băng phải kiểm revision trước khi phục hồi token cũ.
  coordinator.check()
  return {
    publish: coordinator.publish,
    check: coordinator.check,
    close() {
      channel?.close()
      window.removeEventListener('storage', storage)
      window.removeEventListener('focus', focus)
      window.removeEventListener('pageshow', focus)
      document.removeEventListener('visibilitychange', visible)
    },
  }
}
