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

import { expect, test, type Browser, type Page } from '@playwright/test'
import assert from 'node:assert/strict'
const jwt = (payload: Record<string, unknown>) =>
  Buffer.from('{}').toString('base64url') +
  '.' +
  Buffer.from(JSON.stringify(payload)).toString('base64url') +
  '.qa'
async function harness(browser: Browser, origin: string, fallback = false, logoutEndpoint = true) {
  const authority = origin + '/realms/moc'
  const c = await browser.newContext()
  if (fallback)
    await c.addInitScript(() => {
      Object.defineProperty(window, 'BroadcastChannel', { value: undefined })
    })
  let account = 'alice',
    callbacks = 0
  let nextAccount: { page: Page; account: string } | null = null
  const codes = new Map<string, { nonce: string | null; account: string }>()

  await c.route('**/config.json', (r) => r.fulfill({ json: { realm: 'moc', clientId: 'app-office' } }))
  await c.route('**/realms/moc/.well-known/openid-configuration', (r) =>
    r.fulfill({
      json: {
        issuer: authority,
        authorization_endpoint: authority + '/auth',
        token_endpoint: authority + '/token',
        ...(logoutEndpoint ? { end_session_endpoint: authority + '/logout' } : {}),
        jwks_uri: authority + '/certs',
        response_types_supported: ['code'],
        subject_types_supported: ['public'],
        id_token_signing_alg_values_supported: ['RS256'],
      },
    })
  )
  await c.route('**/realms/moc/auth?*', async (r) => {
    if (nextAccount?.page === r.request().frame().page()) {
      account = nextAccount.account
      nextAccount = null
    }
    const u = new URL(r.request().url())
    const code = crypto.randomUUID()
    codes.set(code, { nonce: u.searchParams.get('nonce'), account })
    const next = new URL(u.searchParams.get('redirect_uri')!)
    next.searchParams.set('state', u.searchParams.get('state')!)
    next.searchParams.set('code', code)
    await r.fulfill({ status: 302, headers: { location: next.href } })
  })
  await c.route('**/realms/moc/token', async (r) => {
    const q = new URLSearchParams(r.request().postData()!)
    const info = codes.get(q.get('code')!)
    assert.ok(info, 'authorization code must originate in this context')
    callbacks++
    const payload = {
      iss: authority,
      aud: 'app-office',
      sub: info.account,
      preferred_username: info.account,
      name: info.account,
      nonce: info.nonce,
      iat: Math.floor(Date.now() / 1000),
      exp: Math.floor(Date.now() / 1000) + 3600,
      'https://hasura.io/jwt/claims': {
        'x-hasura-user-id': info.account,
        'x-hasura-default-role': 'staff',
        'x-hasura-tenant-id': 'qa',
      },
    }
    await r.fulfill({
      json: {
        access_token: jwt(payload),
        id_token: jwt(payload),
        token_type: 'Bearer',
        expires_in: 3600,
        scope: 'openid profile email',
      },
    })
  })
  await c.route('**/realms/moc/logout?*', (r) =>
    r.fulfill({ contentType: 'text/html', body: '<h1>SSO logged out</h1>' })
  )
  await c.routeWebSocket('**/realtime', () => {})
  await c.route('**/v1/graphql', (r) =>
    r.fulfill({
      json: {
        data: {
          core_tenants: [{ name: 'Test school', short_name: 'Test' }],
          core_notifications: [],
          core_notifications_aggregate: { aggregate: { count: 0 } },
        },
      },
    })
  )
  await c.route('**/api/**', (r) => r.fulfill({ json: { tasks: [], items: [], ok: true } }))
  return {
    c,
    setAccount: (v: string) => (account = v),
    callbacks: () => callbacks,
    nextAccount: (page: Page, account: string) => {
      nextAccount = { page, account }
    },
  }
}

test('mock OIDC: an unexpected SSO account is propagated rather than suppressed as a following callback', async ({
  browser,
  baseURL,
}) => {
  const h = await harness(browser, baseURL!)
  try {
    const a = await h.c.newPage()
    await a.goto(baseURL! + '/')
    await waitIdentity(a, 'alice')
    h.setAccount('bob')
    h.nextAccount(a, 'charlie')
    const b = await h.c.newPage()
    await b.goto(baseURL! + '/')
    await waitIdentity(a, 'charlie')
    await waitIdentity(b, 'charlie')
    const count = h.callbacks()
    await a.waitForTimeout(500)
    assert.equal(h.callbacks(), count)
  } finally {
    await h.c.close()
  }
})

test('mock OIDC: logout discovery failure leaves a usable signed-out page', async ({ browser, baseURL }) => {
  const h = await harness(browser, baseURL!, false, false)
  try {
    const page = await h.c.newPage()
    await page.goto(baseURL! + '/')
    await waitIdentity(page, 'alice')
    await page.getByRole('button', { name: 'Đăng xuất', exact: true }).click()
    await page.waitForURL('**/phien-dang-nhap')
    const retry = page.getByRole('button', { name: 'Thử đăng xuất lại', exact: true })
    await retry.waitFor()
    await page.getByRole('heading', { name: 'Chưa đăng xuất được khỏi SSO' }).waitFor()
    const count = h.callbacks()
    await retry.click()
    await expect(retry).toBeEnabled()
    assert.equal(new URL(page.url()).pathname, '/phien-dang-nhap')
    assert.equal(h.callbacks(), count, 'retry must not silently log in again')
    assert.equal(await identity(page), null)
  } finally {
    await h.c.close()
  }
})
async function identity(p: Page) {
  return p.evaluate(() => {
    const k = Object.keys(sessionStorage).find((k) => k.startsWith('oidc.user:'))
    return k ? JSON.parse(sessionStorage.getItem(k)).profile.preferred_username : null
  })
}
async function waitIdentity(p: Page, name: string) {
  await p.waitForFunction((name) => {
    const k = Object.keys(sessionStorage).find((k) => k.startsWith('oidc.user:'))
    return k && JSON.parse(sessionStorage.getItem(k)).profile.preferred_username === name
  }, name)
  await p.getByRole('button', { name: 'Đăng xuất', exact: true }).waitFor()
}

test('mock OIDC: the login publisher also clears the previous account draft', async ({
  browser,
  baseURL,
}) => {
  const h = await harness(browser, baseURL!)
  try {
    const page = await h.c.newPage()
    await page.goto(baseURL! + '/')
    await waitIdentity(page, 'alice')
    await page.evaluate(() => sessionStorage.setItem('moc-draft:publisher-old', 'private alice'))
    // Reauthenticate from the callback retry screen without an earlier logout/removeUser.
    await page.goto(baseURL! + '/dang-nhap?error=access_denied')
    await page.getByRole('button', { name: 'Thử lại', exact: true }).waitFor()
    assert.equal(
      await page.evaluate(() => sessionStorage.getItem('moc-draft:publisher-old')),
      'private alice'
    )
    await page.getByRole('button', { name: 'Thử lại', exact: true }).click()
    await waitIdentity(page, 'alice')
    assert.equal(
      await page.evaluate(() => sessionStorage.getItem('moc-draft:publisher-old')),
      'private alice'
    )
    await page.goto(baseURL! + '/dang-nhap?error=access_denied')
    await page.getByRole('button', { name: 'Thử lại', exact: true }).waitFor()
    assert.equal(
      await page.evaluate(() => sessionStorage.getItem('moc-draft:publisher-old')),
      'private alice'
    )
    h.setAccount('bob')
    await page.getByRole('button', { name: 'Thử lại', exact: true }).click()
    await waitIdentity(page, 'bob')
    assert.equal(await page.evaluate(() => sessionStorage.getItem('moc-draft:publisher-old')), null)
  } finally {
    await h.c.close()
  }
})

for (const fallback of [false, true]) {
  test(`mock OIDC: cross-tab ${fallback ? 'storage fallback' : 'BroadcastChannel'}`, async ({
    browser,
    baseURL,
  }) => {
    const h = await harness(browser, baseURL!, fallback),
      a = await h.c.newPage()
    await a.goto(baseURL! + '/')
    await waitIdentity(a, 'alice')
    const isolated = await harness(browser, baseURL!, fallback),
      d = await isolated.c.newPage()
    isolated.setAccount('diana')
    await d.goto(baseURL! + '/')
    await waitIdentity(d, 'diana')
    await a.evaluate(() => sessionStorage.setItem('moc-draft:test', 'private alice'))
    const firstDocument = await a.evaluate(() => performance.timeOrigin)
    const b = await h.c.newPage()
    await b.goto(baseURL! + '/')
    await waitIdentity(b, 'alice')
    await a.waitForTimeout(300)
    assert.equal(await a.evaluate(() => sessionStorage.getItem('moc-draft:test')), 'private alice')
    assert.equal(await a.evaluate(() => performance.timeOrigin), firstDocument)
    const publicPage = await h.c.newPage()
    await publicPage.goto(baseURL! + '/')
    await waitIdentity(publicPage, 'alice')
    await publicPage.goto(baseURL! + '/trang-thai')
    await publicPage.waitForLoadState('networkidle')
    h.setAccount('bob')
    await b.evaluate(() => {
      for (const k of Object.keys(sessionStorage))
        if (k.startsWith('oidc.user:')) sessionStorage.removeItem(k)
    })
    await b.goto(baseURL! + '/')
    await waitIdentity(b, 'bob')
    await waitIdentity(a, 'bob')
    assert.equal(await a.evaluate(() => sessionStorage.getItem('moc-draft:test')), null)
    assert.equal(await identity(d), 'diana')
    assert.equal(new URL(publicPage.url()).pathname, '/trang-thai')
    await publicPage.goto(baseURL! + '/van-ban-di/soan')
    await waitIdentity(publicPage, 'bob')
    const count = h.callbacks()
    await a.waitForTimeout(800)
    assert.equal(h.callbacks(), count, 'callbacks settle without a loop')
    await a.evaluate(() => sessionStorage.setItem('moc-draft:test', 'private bob'))
    await b.getByRole('button', { name: 'Đăng xuất', exact: true }).click()
    await a.waitForURL('**/phien-dang-nhap')
    await a.getByRole('heading', { name: 'Phiên đăng nhập đã thay đổi' }).waitFor()
    assert.equal(await identity(a), null)
    assert.equal(await a.evaluate(() => sessionStorage.getItem('moc-draft:test')), null)

    h.setAccount('charlie')
    await b.goto(baseURL! + '/')
    await waitIdentity(b, 'charlie')
    await waitIdentity(a, 'charlie')
    const notices = await a.evaluate(() =>
      Object.keys(localStorage)
        .filter((k) => k.startsWith('signet-session:'))
        .map((k) => JSON.parse(localStorage[k]))
    )
    for (const n of notices)
      assert.deepEqual(Object.keys(n).sort(), ['account', 'at', 'id', 'kind', 'sender', 'version'])
    assert.equal(await identity(d), 'diana')
    await h.c.close()
    await isolated.c.close()
  })
}
