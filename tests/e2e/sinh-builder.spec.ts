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

import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { AXE_TAGS, PASSWORD, TOTP_SECRET, signIn } from './helpers'

// Dùng đăng nhập thật của stack; chỉ điều khiển phản hồi của hai endpoint mới để kiểm UI mà không tạo bảng.
// Kiểm API/CSDL thật, quyền, công tắc và rollback đã ở scripts/kiem_sinh.py (#638).
const spec = { phien_ban: 1, bang: 'muon_phong', nhan: { vi: 'Mượn phòng', en: 'Room loans' },
  gioi_thieu: '', cot: [{ ten: 'phong', nhan: { vi: 'Phòng', en: 'Room' }, kieu: 'chu_ngan', bat_buoc: true }],
  bao_cao: [], mau_in: [] }
const plan = { ok: true, bang: 'muon_phong', duong_dan: '/sinh/#/muon_phong', thao_tac: ['Tạo bảng sinh.muon_phong'],
  sql: 'create table sinh.muon_phong ...', loi: [], xem_truoc: { description: 'Mượn phòng\nen: Room loans',
    required: ['id', 'phong'], properties: { id: { type: 'integer', description: '<pk/>' },
      phong: { type: 'string', description: 'Phòng\nen: Room', maxLength: 200 } } } }
const advice = { ...plan, giai_thich: 'Theo dõi lượt mượn phòng.', goi_y: [], cau_hoi: [],
  chua_ho_tro: ['Chưa hỗ trợ quy trình duyệt.'], dac_ta: spec }

test('sinh builder: preview, edit, confirm, role and keyboard access', async ({ browser }) => {
  test.skip(!PASSWORD || !TOTP_SECRET, 'requires seeded demo credentials')
  const admin = await signIn(browser, 'quantri', { otp: true })
  try {
    const creates: unknown[] = []
    await admin.route('**/api/sinh/tu-van', (route) => route.fulfill({ json: advice }))
    await admin.route('**/rest/v1/rpc/tao', async (route) => {
      expect(route.request().method()).toBe('POST')
      expect(route.request().headers()['content-profile']).toBe('sinh_tao')
      const body = route.request().postDataJSON()
      if (!body.thu) creates.push(body)
      await route.fulfill({ json: plan })
    })
    await admin.getByRole('link', { name: 'Ứng dụng', exact: true }).click()
    await admin.getByTestId('open-sinh-builder').click()
    await admin.getByTestId('sinh-message').fill('Tôi muốn quản lý mượn phòng')
    await admin.getByTestId('sinh-consult').click()
    await expect(admin.getByTestId('sinh-form-preview').getByLabel('Phòng', { exact: true })).toBeVisible()
    expect(creates).toHaveLength(0)
    const axe = await new AxeBuilder({ page: admin }).withTags(AXE_TAGS).analyze()
    expect(axe.violations).toEqual([])
    await admin.getByTestId('sinh-accept').focus()
    await admin.keyboard.press('Enter')
    await expect(admin.getByTestId('sinh-create')).toBeVisible()
    await admin.getByText('Chỉnh đặc tả JSON (nâng cao)', { exact: true }).click()
    await admin.getByTestId('sinh-spec').fill(JSON.stringify({ ...spec, gioi_thieu: 'Đã sửa' }))
    await expect(admin.getByTestId('sinh-create')).toHaveCount(0)
    await expect(admin.getByTestId('sinh-accept')).toBeDisabled()
    await admin.getByTestId('sinh-preview-again').click()
    await expect(admin.getByTestId('sinh-accept')).toBeEnabled()
    await admin.getByTestId('sinh-accept').click()
    await admin.getByTestId('sinh-create').click()
    await expect(admin.getByTestId('sinh-builder-success')).toBeVisible()
    expect(creates).toHaveLength(1)
    await expect(admin.getByRole('link', { name: 'Mở ứng dụng', exact: true }))
      .toHaveAttribute('href', '/sinh/#/muon_phong')
  } finally { await admin.context().close() }
  const staff = await signIn(browser, 'chuyenviendt')
  try {
    // Đợi ứng dụng đã khôi phục phiên và tải danh mục; đếm nút 0 có thể qua ngay khi trang chưa mount.
    await staff.getByRole('link', { name: 'Ứng dụng', exact: true }).click()
    await expect(staff.getByTestId('apps-builtin')).toBeVisible()
    await expect(staff.getByTestId('open-sinh-builder')).toHaveCount(0)
    await staff.goto('/ung-dung/tao-tu-mo-ta')
    await expect(staff.getByTestId('sinh-builder-denied')).toBeVisible()
    await expect(staff.getByTestId('sinh-message')).toHaveCount(0)
  } finally { await staff.context().close() }
})

test('sinh builder: disabled/quota reasons, cancellation and unknown creation result', async ({ browser }) => {
  test.skip(!PASSWORD || !TOTP_SECRET, 'requires seeded demo credentials')
  const page = await signIn(browser, 'quantri', { otp: true })
  try {
    let mode = 'tat'
    await page.route('**/api/sinh/tu-van', async (route) => {
      if (mode === 'wait') return
      await route.fulfill({ json: mode === 'ok' ? advice : { ...advice, ok: false, xem_truoc: null,
        loi: [{ ma: mode, duong: '', thong_bao: mode }] } })
    })
    await page.route('**/rest/v1/rpc/tao', (route) => route.abort('failed'))
    await expect(page.getByRole('link', { name: 'Ứng dụng', exact: true })).toBeVisible()
    await page.goto('/ung-dung/tao-tu-mo-ta')
    for (const reason of ['tat', 'qua_han_muc']) {
      mode = reason
      await page.getByTestId('sinh-message').fill('Quản lý mượn phòng')
      await page.getByTestId('sinh-consult').click()
      await expect(page.getByTestId('sinh-plan-errors')).toBeVisible()
      await expect(page.getByTestId('sinh-accept')).toBeDisabled()
    }
    mode = 'wait'
    await page.getByTestId('sinh-message').fill('Thêm ngày mượn')
    await page.getByTestId('sinh-consult').click()
    await expect(page.getByTestId('sinh-busy')).toBeVisible()
    await page.getByRole('button', { name: 'Dừng chờ', exact: true }).click()
    await expect(page.getByTestId('sinh-busy')).toHaveCount(0)
    mode = 'ok'
    await page.getByTestId('sinh-consult').click()
    await expect(page.getByTestId('sinh-accept')).toBeEnabled()
    await page.getByTestId('sinh-accept').click()
    await page.getByTestId('sinh-create').click()
    await expect(page.getByTestId('sinh-error')).toContainText('Chưa xác định được')
    await expect(page.getByTestId('sinh-consult')).toBeDisabled()
    await expect(page.getByTestId('sinh-create')).toBeDisabled()
  } finally { await page.context().close() }
})
