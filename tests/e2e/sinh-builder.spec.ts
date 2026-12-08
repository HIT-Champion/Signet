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
import type { Page } from '@playwright/test'
import { AXE_TAGS, PASSWORD, TOTP_SECRET, signIn } from './helpers'

// Dùng đăng nhập thật của stack; chỉ điều khiển phản hồi của trợ lý (/api/sinh/tu-van), rpc/tao và nháp rpc/nhap_*
// (hợp đồng #661) để kiểm UI mà không tạo bảng hay cần mô hình thật. Kiểm API/CSDL thật, quyền, công tắc và rollback
// đã ở scripts/kiem_sinh.py (#638) và test CSDL của nháp.
const spec = { phien_ban: 1, bang: 'muon_phong', nhan: { vi: 'Mượn phòng', en: 'Room loans' },
  gioi_thieu: '', cot: [{ ten: 'phong', nhan: { vi: 'Phòng', en: 'Room' }, kieu: 'chu_ngan', bat_buoc: true },
    { ten: 'loai', nhan: { vi: 'Loại phòng', en: 'Room type' }, kieu: 'mot_lua_chon', bat_buoc: true,
      lua_chon: ['Hội trường', 'Phòng học'] }],
  bao_cao: [{ ten: 'Số lượt theo loại phòng', nhom: 'loai', phep_tinh: 'đếm', cot_so: null, kieu_hien: 'cột' }],
  mau_in: [] }
const plan = { ok: true, bang: 'muon_phong', duong_dan: '/sinh/#/muon_phong', thao_tac: ['Tạo bảng sinh.muon_phong'],
  sql: 'create table sinh.muon_phong ...', loi: [], xem_truoc: { description: 'Mượn phòng\nen: Room loans',
    required: ['id', 'phong'], properties: { id: { type: 'integer', description: '<pk/>' },
      phong: { type: 'string', description: 'Phòng\nen: Room', maxLength: 200 } } } }
// Dạng cũ (#638): trang vẫn phải chạy khi máy chủ chưa có khóa mới
const legacy = { ...plan, giai_thich: 'Theo dõi lượt mượn phòng.', goi_y: [], cau_hoi: [],
  chua_ho_tro: ['Chưa hỗ trợ quy trình duyệt.'], dac_ta: spec }
const question = { dang: 'hoi', loi_nhan: 'Ai sẽ nhập các lượt mượn?', giai_thich: 'Ai sẽ nhập các lượt mượn?',
  lua_chon: [{ nhan: 'Giáo vụ khoa', gia_tri: 'giao_vu' }, { nhan: 'Giảng viên', gia_tri: 'giang_vien' }],
  goi_y: [], cau_hoi: [], chua_ho_tro: [], dac_ta: null, ok: null, bang: null, duong_dan: null, thao_tac: null,
  sql: null, xem_truoc: null, loi: [], tom_tat: null, thay_doi: [], du_lieu_mau: [], mau: null,
  da_co: [{ loai: 'ung_dung', ten: 'nghi_phep', nhan: 'Đơn nghỉ phép', duong_dan: '/nghi-phep/' }],
  buoc: [{ cong_cu: 'ung_dung_da_co', tom_tat: 'Đã xem 2 ứng dụng của đơn vị' }] }
const proposal = { ...plan, dang: 'de_xuat', loi_nhan: 'Em đề xuất ứng dụng Mượn phòng, giáo vụ khoa nhập.',
  giai_thich: 'Em đề xuất ứng dụng Mượn phòng, giáo vụ khoa nhập.', lua_chon: [], goi_y: [], cau_hoi: [],
  chua_ho_tro: ['Duyệt nhiều bước chưa có; trưởng khoa cập nhật ô Trạng thái thay cho bước duyệt.'], dac_ta: spec,
  tom_tat: { muc_dich: 'Theo dõi lượt mượn phòng', ai_nhap: 'Giáo vụ khoa', ai_xem: 'Cả khoa',
    thong_tin: ['Phòng — chữ, bắt buộc', 'Loại phòng — chọn một: Hội trường, Phòng học'],
    bao_cao: ['Đếm số lượt theo Loại phòng, biểu đồ cột'], mau_in: [] },
  thay_doi: ['Đã thêm ô «Loại phòng» (bắt buộc)'], da_co: [], mau: null, buoc: [],
  du_lieu_mau: ['Hội trường', 'Phòng học', 'Phòng học', 'Hội trường', 'Phòng học']
    .map((loai, i) => ({ phong: `Ví dụ ${i + 1}`, loai })) }

// Nháp rpc/nhap_*: danh sách cho trước, ghi lại thân các lần lưu, xóa; failSave cho lưu lỗi 503. rpc/da_tao (ứng
// dụng đơn vị đã tạo, #662) trả apps
async function mockDrafts(page: Page, list: unknown[], log: { saves: any[]; deletes: any[] }, failSave = false,
  apps: unknown[] = []) {
  await page.route('**/rest/v1/rpc/da_tao', (route) => route.fulfill({ json: { ok: true, bang: apps, loi: [] } }))
  await page.route('**/rest/v1/rpc/nhap_*', async (route) => {
    expect(route.request().method()).toBe('POST')
    expect(route.request().headers()['content-profile']).toBe('sinh_tao')
    const body = route.request().postDataJSON()
    const name = new URL(route.request().url()).pathname.split('/').pop()
    if (name === 'nhap_ds') return route.fulfill({ json: { ok: true, nhap: list } })
    if (name === 'nhap_doc') return route.fulfill({ json: { ok: true, nhap: {
      id: body.id, tieu_de: 'Mượn phòng hội trường',
      lich_su: [{ vai: 'nguoi', noi_dung: 'Mượn phòng hội trường' }, { vai: 'tro_ly', noi_dung: proposal.loi_nhan }],
      dac_ta: spec, bang: null, cap_nhat: '2026-12-08T09:00:00Z' } } })
    if (name === 'nhap_xoa') {
      log.deletes.push(body)
      return route.fulfill({ json: { ok: true } })
    }
    log.saves.push(body)
    return failSave ? route.fulfill({ status: 503, json: {} }) : route.fulfill({ json: { ok: true, id: 'n1' } })
  })
}

test('sinh builder: guided questions, preview, edit, confirm, role and keyboard access', async ({ browser }) => {
  test.skip(!PASSWORD || !TOTP_SECRET, 'requires seeded demo credentials')
  const admin = await signIn(browser, 'quantri', { otp: true })
  try {
    const creates: unknown[] = []
    const asked: any[] = []
    const log = { saves: [] as any[], deletes: [] as any[] }
    await mockDrafts(admin, [], log)
    await admin.route('**/api/sinh/tu-van', (route) => {
      asked.push(route.request().postDataJSON())
      return route.fulfill({ json: asked.length === 1 ? question : proposal })
    })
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

    // Hỏi một câu kèm lựa chọn; chưa có đề xuất thì chưa có nút tạo
    await expect(admin.getByText('Ai sẽ nhập các lượt mượn?', { exact: true })).toBeVisible()
    await expect(admin.getByTestId('sinh-steps')).toHaveText('Đã xem 2 ứng dụng của đơn vị')
    await expect(admin.getByRole('link', { name: 'Mở «Đơn nghỉ phép»', exact: true }))
      .toHaveAttribute('href', '/nghi-phep/')
    await expect(admin.getByTestId('sinh-accept')).toHaveCount(0)
    await admin.getByRole('button', { name: 'Khác…', exact: true }).click()
    await expect(admin.getByTestId('sinh-message')).toBeFocused()
    await admin.getByRole('button', { name: 'Giáo vụ khoa', exact: true }).click()

    // Đề xuất: ngăn Xem trước mở sẵn trên màn rộng ở tab Biểu mẫu (biểu mẫu thật); các tab Tóm tắt, Thay đổi, Dữ
    // liệu mẫu, Báo cáo
    await expect(admin.getByTestId('sinh-form-preview').getByLabel('Phòng', { exact: true })).toBeVisible()
    expect(asked[1].lich_su.at(-1)).toEqual({ vai: 'nguoi', noi_dung: 'Giáo vụ khoa' })
    expect(asked[1].dac_ta).toBeNull()
    await expect(admin.getByTestId('sinh-unsupported')).toContainText('Duyệt nhiều bước chưa có')
    await expect(admin.getByTestId('sinh-proposal')).toContainText('2 ô thông tin · 1 báo cáo')
    await admin.getByTestId('sinh-tab-summary').click()
    await expect(admin.getByTestId('sinh-summary')).toContainText('Theo dõi lượt mượn phòng')
    await admin.getByTestId('sinh-tab-changes').click()
    await expect(admin.getByTestId('sinh-changes')).toContainText('Đã thêm ô «Loại phòng» (bắt buộc)')
    await admin.getByTestId('sinh-tab-samples').click()
    await expect(admin.getByTestId('sinh-sample-list')).toContainText('Ví dụ 5')
    await admin.getByTestId('sinh-tab-reports').click()
    const report = admin.getByTestId('sinh-sample-report')
    await expect(report).toContainText('Số lượt theo loại phòng')
    await expect(report.getByRole('row', { name: /Phòng học/ })).toContainText('3')
    expect(creates).toHaveLength(0)
    await expect.poll(() => log.saves.length).toBe(2)
    expect(log.saves[0]).toMatchObject({ id: null, tieu_de: 'Tôi muốn quản lý mượn phòng', bang: null })
    expect(log.saves[1]).toMatchObject({ id: 'n1', dac_ta: spec })
    const axe = await new AxeBuilder({ page: admin }).withTags(AXE_TAGS).analyze()
    expect(axe.violations).toEqual([])

    await admin.getByTestId('sinh-accept').focus()
    await admin.keyboard.press('Enter')
    await expect(admin.getByTestId('sinh-confirm')).toBeFocused()
    await expect(admin.getByTestId('sinh-confirm')).toContainText('«Mượn phòng»')
    await expect(admin.getByTestId('sinh-create')).toBeVisible()
    // Esc đóng popup; sửa đặc tả ở tab Nâng cao thì phải kiểm lại trước khi tạo
    await admin.keyboard.press('Escape')
    await expect(admin.getByTestId('sinh-create')).toBeHidden()
    await admin.getByTestId('sinh-tab-advanced').click()
    await admin.getByTestId('sinh-spec').fill(JSON.stringify({ ...spec, gioi_thieu: 'Đã sửa' }))
    await expect(admin.getByTestId('sinh-accept')).toBeDisabled()
    await admin.getByTestId('sinh-preview-again').click()
    await expect(admin.getByTestId('sinh-accept')).toBeEnabled()
    await admin.getByTestId('sinh-accept').click()
    await admin.getByTestId('sinh-create').click()
    await expect(admin.getByTestId('sinh-builder-success')).toBeVisible()
    expect(creates).toHaveLength(1)
    await expect(admin.getByRole('link', { name: 'Mở ứng dụng', exact: true }))
      .toHaveAttribute('href', '/sinh/#/muon_phong')
    await expect.poll(() => log.saves.at(-1)?.bang).toBe('muon_phong')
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
    // Lưu nháp lỗi: chỉ báo nhẹ, không chặn hội thoại
    await mockDrafts(page, [], { saves: [], deletes: [] }, true)
    await page.route('**/api/sinh/tu-van', async (route) => {
      if (mode === 'wait') return
      await route.fulfill({ json: mode === 'ok' ? legacy : { ...legacy, ok: false, xem_truoc: null,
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
    await expect(page.getByTestId('sinh-draft-error')).toContainText('Chưa lưu được bản nháp')
    await expect(page.getByTestId('sinh-error')).toHaveCount(0)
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
    await expect(page.getByTestId('sinh-create')).toBeHidden()
  } finally { await page.context().close() }
})

test('sinh builder: saved conversations resume with a fresh preview; deleting asks first', async ({ browser }) => {
  test.skip(!PASSWORD || !TOTP_SECRET, 'requires seeded demo credentials')
  const page = await signIn(browser, 'quantri', { otp: true })
  try {
    const log = { saves: [] as any[], deletes: [] as any[] }
    const checks: any[] = []
    await mockDrafts(page, [
      { id: 'n1', tieu_de: 'Mượn phòng hội trường', cap_nhat: '2026-12-08T09:00:00Z', bang: null },
      { id: 'n2', tieu_de: 'Đăng ký xe', cap_nhat: '2026-12-07T09:00:00Z', bang: 'dang_ky_xe' },
      { id: 'n3', tieu_de: 'Góp ý', cap_nhat: '2026-12-06T09:00:00Z', bang: null },
    ], log)
    await page.route('**/rest/v1/rpc/tao', (route) => {
      checks.push(route.request().postDataJSON())
      return route.fulfill({ json: plan })
    })
    await expect(page.getByRole('link', { name: 'Ứng dụng', exact: true })).toBeVisible()
    await page.goto('/ung-dung/tao-tu-mo-ta')
    const drafts = page.getByTestId('sinh-drafts')
    // nháp đã thành ứng dụng: bấm là sửa ứng dụng đó
    await expect(drafts.getByRole('button', { name: 'Đăng ký xe đã tạo', exact: true }))
      .toHaveAttribute('data-testid', 'sinh-edit')
    // Xóa nháp: menu ⋯ rồi popup hỏi lại; Hủy thì không xóa
    await drafts.getByLabel('Thao tác khác với «Góp ý»', { exact: true }).click()
    const remove = drafts.getByRole('listitem').filter({ hasText: 'Góp ý' }).getByTestId('sinh-draft-delete')
    await remove.click()
    await page.getByRole('button', { name: 'Hủy', exact: true }).click()
    await expect(remove).toBeVisible()
    expect(log.deletes).toHaveLength(0)
    await remove.click()
    await page.getByTestId('sinh-draft-delete-confirm').click()
    await expect(remove).toHaveCount(0)
    expect(log.deletes).toEqual([{ id: 'n3' }])
    await drafts.getByRole('button', { name: 'Mượn phòng hội trường', exact: true }).click()
    await expect(page.getByRole('log').getByText('Mượn phòng hội trường', { exact: true })).toBeVisible()
    await expect(page.getByTestId('sinh-form-preview').getByLabel('Phòng', { exact: true })).toBeVisible()
    expect(checks).toEqual([{ dac_ta: spec, mo_ta: 'Mượn phòng hội trường', thu: true }])
    await expect(page.getByTestId('sinh-accept')).toBeEnabled()
  } finally { await page.context().close() }
})

test('sinh builder: edit a created app through rpc/sua, then remove it after typing its name', async ({ browser }) => {
  test.skip(!PASSWORD || !TOTP_SECRET, 'requires seeded demo credentials')
  const page = await signIn(browser, 'quantri', { otp: true })
  try {
    const log = { saves: [] as any[], deletes: [] as any[] }
    const edits: any[] = []
    const asked: any[] = []
    const removals: any[] = []
    await mockDrafts(page, [{ id: 'n2', tieu_de: 'Mượn phòng hội trường', cap_nhat: '2026-12-07T09:00:00Z',
      bang: 'muon_phong' }], log, false, [{ bang: 'muon_phong', nhan: 'Mượn phòng', gioi_thieu: '', luc: '' }])
    await page.route('**/rest/v1/rpc/dac_ta', (route) => route.fulfill({ json: { ok: true, dac_ta: spec, loi: [] } }))
    const creates: unknown[] = []
    await page.route('**/rest/v1/rpc/tao', (route) => {
      creates.push(route.request().postDataJSON())
      return route.abort()
    })
    await page.route('**/rest/v1/rpc/sua', (route) => {
      expect(route.request().headers()['content-profile']).toBe('sinh_tao')
      edits.push(route.request().postDataJSON())
      return route.fulfill({ json: plan })
    })
    await page.route('**/api/sinh/tu-van', (route) => {
      asked.push(route.request().postDataJSON())
      return route.fulfill({ json: { ...proposal, dang: 'bao_thay_doi', thay_doi: ['Đã thêm ô «Loại phòng»'] } })
    })
    await page.route('**/rest/v1/rpc/xoa', (route) => {
      removals.push(route.request().postDataJSON())
      return route.fulfill({ json: removals.length === 1
        ? { ok: false, loi: [{ duong: 'bang', ma: 'khong_xoa_duoc', thong_bao: 'x' }] } : { ok: true, loi: [] } })
    })
    await expect(page.getByRole('link', { name: 'Ứng dụng', exact: true })).toBeVisible()
    await page.goto('/ung-dung/tao-tu-mo-ta')
    await expect(page.getByTestId('sinh-drafts').getByTestId('sinh-edit')).toHaveCount(1)
    await page.getByTestId('sinh-apps').getByRole('button', { name: 'Sửa ứng dụng «Mượn phòng»', exact: true }).click()

    // Bản đang chạy hiện ngay, xem trước bằng rpc/sua (thu true); trợ lý nhận bang
    await expect(page.getByTestId('sinh-editing')).toContainText('Đang sửa: Mượn phòng')
    await expect(page.getByTestId('sinh-form-preview').getByLabel('Phòng', { exact: true })).toBeVisible()
    expect(edits[0]).toEqual({ bang: 'muon_phong', dac_ta: spec, mo_ta: '', thu: true })
    await page.getByTestId('sinh-message').fill('Thêm ô loại phòng')
    await page.getByTestId('sinh-consult').click()
    await page.getByTestId('sinh-tab-changes').click()
    await expect(page.getByTestId('sinh-changes')).toContainText('Đã thêm ô «Loại phòng»')
    expect(asked[0]).toMatchObject({ bang: 'muon_phong', dac_ta: spec })
    await page.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click()
    await expect(page.getByTestId('sinh-confirm')).toContainText('Lưu thay đổi cho «Mượn phòng»')
    await page.getByRole('button', { name: 'Đồng ý, lưu ngay', exact: true }).click()
    await expect(page.getByTestId('sinh-builder-success')).toContainText('Đã lưu thay đổi')
    expect(edits.at(-1)).toEqual({ bang: 'muon_phong', dac_ta: spec, mo_ta: 'Thêm ô loại phòng', thu: false })
    expect(log.saves).toHaveLength(0)                                   // trao đổi sửa không lưu nháp
    expect(creates).toHaveLength(0)

    // Gỡ: nút chỉ bật khi gõ đúng tên; lỗi của hàm hiện lời thường; gỡ xong khóa trang
    await page.goto('/ung-dung/tao-tu-mo-ta')
    await page.getByTestId('sinh-apps').getByTestId('sinh-edit').click()
    await expect(page.getByTestId('sinh-editing')).toBeVisible()
    await page.getByTestId('sinh-remove').click()
    const confirm = page.getByTestId('sinh-remove-confirm')
    await page.getByTestId('sinh-remove-name').fill('Mượn')
    await expect(confirm).toBeDisabled()
    await page.getByTestId('sinh-remove-name').fill('Mượn phòng')
    await confirm.click()
    await expect(page.getByTestId('sinh-remove-error')).toContainText('đơn vị khác đã nhập dữ liệu')
    await confirm.click()
    await expect(page.getByTestId('sinh-removed')).toContainText('Đã gỡ ứng dụng «Mượn phòng»')
    expect(removals).toEqual(Array(2).fill({ bang: 'muon_phong', xac_nhan: 'Mượn phòng' }))
  } finally { await page.context().close() }
})
