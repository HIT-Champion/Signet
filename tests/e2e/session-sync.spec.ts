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

import { expect, test } from '@playwright/test'
import { PASSWORD, signIn } from './helpers'

test('session: same-profile tabs follow logout and a different account without sharing tokens', async ({
  browser,
}) => {
  test.skip(!PASSWORD, 'requires seeded demo credentials')
  const a = await signIn(browser, 'chuyenviendt')
  try {
    await expect(a.getByRole('link', { name: 'Ứng dụng', exact: true })).toBeVisible()
    const b = await a.context().newPage()
    await a.evaluate(() => sessionStorage.setItem('moc-draft:same-account', 'keep this draft'))
    await b.goto('/')
    await expect(b.getByRole('button', { name: 'Đăng xuất', exact: true })).toBeVisible()
    // Login của b có thể đồng bộ lại a trước khi bước logout tiếp theo bắt đầu.
    await expect
      .poll(() => a.evaluate(() => sessionStorage.getItem('moc-draft:same-account')))
      .toBe('keep this draft')
    await expect(a.getByRole('button', { name: 'Đăng xuất', exact: true })).toBeVisible()
    await a.evaluate(() => sessionStorage.setItem('moc-draft:test-old-user', 'old account draft'))
    await b.getByRole('button', { name: 'Đăng xuất', exact: true }).click()
    await expect(a).toHaveURL(/\/dang-nhap?session=changed$/)
    await expect(a.getByRole('heading', { name: 'Phiên đăng nhập đã thay đổi' })).toBeVisible()
    expect(await a.evaluate(() => sessionStorage.getItem('moc-draft:test-old-user'))).toBeNull()
    await b.locator('#username').fill('giamkhao')
    await b.locator('#password').fill(PASSWORD)
    await b.locator('#kc-login').click()
    await expect(b.getByRole('button', { name: 'Đăng xuất', exact: true })).toBeVisible()
    await expect(a.getByRole('button', { name: 'Đăng xuất', exact: true })).toBeVisible()
    // Kiểm danh tính từ token OIDC của chính từng tab, không nhận danh tính từ message liên tab.
    for (const page of [a, b]) {
      const username = await page.evaluate(() => {
        const key = Object.keys(sessionStorage).find((k) => k.startsWith('oidc.user:'))
        return key ? JSON.parse(sessionStorage.getItem(key)!).profile.preferred_username : null
      })
      expect(username).toBe('giamkhao')
      const metadata = await page.evaluate(() =>
        Object.keys(localStorage)
          .filter((k) => k.startsWith('signet-session:'))
          .map((k) => JSON.parse(localStorage.getItem(k)!))
      )
      for (const n of metadata)
        expect(Object.keys(n).sort()).toEqual(['account', 'at', 'id', 'kind', 'sender', 'version'])
    }
  } finally {
    await a.context().close()
  }
})
