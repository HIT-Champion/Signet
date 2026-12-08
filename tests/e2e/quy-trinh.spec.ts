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

import { expect, test, type Page, type Route } from '@playwright/test'
import { PASSWORD, TOTP_SECRET, signIn } from './helpers'

// #631: màn thật, chỉ giữ và trả phản hồi của hai Action giám sát để kiểm thứ tự. Đăng nhập vẫn qua Keycloak;
// không gửi dữ liệu mẫu tới lõi, không thay quyền, không tạo hay sửa phiên Flowable.
const instance = (id: string, name = id) => ({
  id, key: `qa.${id}`, name, version: 1, app: 'qa', startedAt: '2026-12-01T08:00:00Z',
  endedAt: null, cancelled: false, startedBy: 'QA', current: [],
})
const detail = (id: string, name = id) => ({ instance: instance(id, name), diagram: null, steps: [] })
const settle = (page: Page) => page.evaluate(() => new Promise<void>((done) => {
  requestAnimationFrame(() => requestAnimationFrame(() => done()))
}))

test('giám sát: lỗi của lọc cũ không che danh sách mới', async ({ browser }) => {
  test.skip(!PASSWORD || !TOTP_SECRET, 'cần tài khoản lãnh đạo mẫu của make e2e')
  const page = await signIn(browser, 'truongkhoa', { otp: true })
  let old: Route | undefined
  await page.route('**/v1/graphql', async (route) => {
    const { query, variables } = route.request().postDataJSON()
    if (!query.includes('processInstances(')) return route.continue()
    if (variables.state === 'running') { old = route; return }
    await route.fulfill({ json: { data: { processInstances: { total: 1, items: [instance('finished')] } } } })
  })
  await page.goto('/quy-trinh')
  await expect.poll(() => Boolean(old)).toBe(true)
  await page.getByTestId('monitor-state-finished').click()
  await expect(page.getByTestId('instance-finished')).toBeVisible()
  await old!.fulfill({ status: 500, json: { errors: [{ message: 'stale monitor response' }] } })
  await settle(page)
  await expect(page.getByTestId('instance-finished')).toBeVisible()
  await expect(page.getByRole('alert').filter({ hasText: 'stale monitor response' })).toHaveCount(0)
  await page.context().close()
})

test('giám sát: chọn phiên mới tải ngay, lượt A cũ không ghi đè lượt A mới', async ({ browser }) => {
  test.skip(!PASSWORD || !TOTP_SECRET, 'cần tài khoản lãnh đạo mẫu của make e2e')
  const page = await signIn(browser, 'truongkhoa', { otp: true })
  let old: Route | undefined
  await page.route('**/v1/graphql', async (route) => {
    const { query, variables } = route.request().postDataJSON()
    if (query.includes('processInstances(')) {
      return route.fulfill({ json: { data: { processInstances: {
        total: 2, items: [instance('A'), instance('B')],
      } } } })
    }
    if (!query.includes('processInstance(')) return route.continue()
    if (variables.id === 'A' && !old) { old = route; return }
    await route.fulfill({ json: { data: { processInstance: detail(variables.id, `New ${variables.id}`) } } })
  })
  await page.goto('/quy-trinh')
  await page.getByTestId('instance-A').getByRole('button').click()
  await expect.poll(() => Boolean(old)).toBe(true)
  await page.getByTestId('instance-B').getByRole('button').click()
  // Hạn ngắn hơn polling 5 giây: lỗi cũ chỉ tải B ở lượt polling, không phải lúc chọn.
  await expect(page.getByTestId('monitor-instance-id')).toHaveText('B', { timeout: 2_000 })
  await page.getByTestId('instance-A').getByRole('button').click()
  await expect(page.getByTestId('monitor-detail').getByRole('heading', { name: 'New A' })).toBeVisible()
  await old!.fulfill({ json: { data: { processInstance: detail('A', 'Old A') } } })
  await settle(page)
  await expect(page.getByTestId('monitor-detail').getByRole('heading', { name: 'New A' })).toBeVisible()
  await page.context().close()
})
