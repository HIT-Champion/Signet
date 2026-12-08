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

// Cảnh báo vận hành (F3.13, #660): người nhận chọn được, luật của form tắt tạm (cùng luật svc-workflow kiểm ở biên),
// trang chỉ có ở menu của quản trị đơn vị, câu của trang và của sổ kiểm toán có ở cả hai ngôn ngữ.

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { MAX_REASON, MUTE_HOURS, UNMUTABLE, candidates, muteProblem } from '../app/utils/alerts.ts'

const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8')

test('người chọn được: chưa có trong danh sách nhận, xếp theo tên (tên trống thì theo tài khoản)', () => {
  const users = [
    { id: 'u3', full_name: 'Trần Thị Thu', username: 'vanthu', role: 'clerk' },
    { id: 'u1', full_name: 'Ngô Văn Tín', username: 'quantri', role: 'tenant_admin' },
    { id: 'u2', full_name: '', username: 'an.it', role: 'staff' },
  ]
  assert.deepEqual(candidates(users, ['u1']).map((u) => u.id), ['u2', 'u3'])
  assert.deepEqual(candidates(users, []).map((u) => u.id), ['u2', 'u1', 'u3'])
})

test('form tắt tạm: tên luật tắt được, số giờ trong danh sách (tối đa 7 ngày), có lý do không quá 300 ký tự', () => {
  assert.equal(muteProblem('ComponentDown', 4, 'Bảo trì CSDL'), null)
  assert.equal(muteProblem(' SlowRoute ', 168, '  x  '), null)
  for (const name of ['', 'Component Down', 'Tên-có-dấu', '9Gio', 'x'.repeat(101)]) {
    assert.equal(muteProblem(name, 4, 'lý do'), 'alertname', name)
  }
  for (const hours of [0, 2, 169, Number.NaN]) assert.equal(muteProblem('SlowRoute', hours, 'lý do'), 'hours')
  for (const reason of ['', '   ', 'x'.repeat(MAX_REASON + 1)]) {
    assert.equal(muteProblem('SlowRoute', 4, reason), 'reason')
  }
  assert.deepEqual(MUTE_HOURS, [1, 4, 24, 72, 168])
  // cảnh báo về đường gửi: đơn vị tắt thì không còn biết chuông, email của mình hỏng
  for (const name of UNMUTABLE) assert.equal(muteProblem(` ${name} `, 4, 'lý do'), 'unmutable', name)
  assert.deepEqual(UNMUTABLE, ['AlertDeliveryFailing', 'AlertmanagerDown'])
})

test('trang Cảnh báo vận hành chỉ có trong menu của quản trị đơn vị', () => {
  const nav = read('../app/layouts/default.vue').split('\n')
  const at = nav.findIndex((line) => line.includes("to: '/canh-bao'"))
  assert.ok(at > 0)
  assert.equal(nav[at - 1]!.trim(), "if (role === 'tenant_admin') {")
})

test('câu của trang, của dòng sổ tắt tạm có ở cả hai ngôn ngữ', () => {
  for (const lang of ['vi', 'en']) {
    const messages = JSON.parse(read(`../app/locales/${lang}.json`))
    for (const code of ['not_found', 'not_mutable']) {
      assert.ok(messages.opsAlerts.error[code], `${lang} ${code}`)
    }
    // dòng sổ cũ (alert.silenced, bản trước #660) vẫn hiện được
    assert.ok(messages.audit.action.alert.silenced && messages.audit.action.alert.unsilenced, lang)
    assert.ok(messages.audit.action.alert.muted && messages.audit.action.alert.unmuted, lang)
    assert.ok(messages.audit.entity.ops.silence && messages.audit.entity.core.alert_recipients, lang)
    assert.ok(messages.audit.entity.core.alert_mutes, lang)
    assert.match(messages.opsAlerts.hours, /\{n\}/, lang)
  }
})
