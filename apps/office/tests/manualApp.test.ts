// Copyright 2026 Signet Team
// SPDX-License-Identifier: Apache-2.0
import test from 'node:test'
import assert from 'node:assert/strict'
import { manualProblems, manualSpec, technicalName, type ManualApp } from '../app/utils/manualApp.ts'
const sample = (): ManualApp => ({ name: 'phieu_kho', title: 'Phiếu kho', description: '', fields: [
  { name: 'ma_hang', label: 'Mã hàng', kind: 'chu_ngan', required: true, options: '' },
], approvals: ['Trưởng kho duyệt'] })
test('manual app produces an existing create contract with explicit approval labels', () => {
  const a = sample()
  assert.deepEqual(manualProblems(a), [])
  const spec = manualSpec(a)
  assert.equal(spec.cot[0]!.kieu, 'chu_ngan')
  assert.equal(spec.duyet?.buoc[0]!.nhan.vi, 'Trưởng kho duyệt')
  assert.equal(technicalName('Đăng ký nhân sự'), 'dang_ky_nhan_su')
})
test('reject reserved and duplicate field names before creating database objects', () => {
  const a = sample(); a.fields[0]!.name = 'tenant_id'
  assert.ok(manualProblems(a).length)
  a.fields[0]!.name = 'ma_hang'; a.fields.push({ ...a.fields[0]! })
  assert.ok(manualProblems(a).length)
})
test('choice values and empty approvals require correction', () => {
  const a = sample(); a.fields[0]!.kind = 'mot_lua_chon'; a.fields[0]!.options = 'Nhập\nNhập'
  assert.ok(manualProblems(a).length)
  a.fields[0]!.options = 'Nhập\nXuất'; a.approvals = ['']
  assert.ok(manualProblems(a).length)
  a.approvals = []
  assert.deepEqual(manualProblems(a), [])
  assert.equal(manualSpec(a).duyet, undefined)
})
