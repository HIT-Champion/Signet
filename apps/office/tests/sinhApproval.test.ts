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


// Việc duyệt dòng của ứng dụng tạo từ mô tả trong hộp việc và chuông (#664)
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

Object.assign(globalThis, { ref: <T>(value: T) => ({ value }) })
const { SINH_OUTCOMES, sinhTask } = await import('../app/utils/sinhApproval.ts')
const { describeNotification, notificationLink } = await import('../app/composables/useNotifications.ts')

const t = (key: string, params?: Record<string, unknown>) => (params ? `${key} ${JSON.stringify(params)}` : key)
const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8')

test('link của myTasks cho biết bảng và số dòng; việc văn bản không có', () => {
  assert.deepEqual(sinhTask('/sinh/?dong=7#dat_phong'), { table: 'dat_phong', row: '7' })
  assert.equal(sinhTask(null), null)
  assert.equal(sinhTask('/sinh/?dong=7#'), null)
  assert.equal(sinhTask('https://evil.example/#x'), null)
  // cùng kết quả svc-workflow nhận (sinh_duyet.OUTCOMES)
  assert.deepEqual([...SINH_OUTCOMES], ['duyet', 'tu_choi'])
})

test('thông báo sinh.duyet mở hộp việc, có câu ở cả hai ngôn ngữ', () => {
  assert.deepEqual(describeNotification(t, { kind: 'sinh.duyet', data: { bang: 'dat_phong', buoc: 2, so_buoc: 2 } }),
    { title: 'notify.sinhApproval {"step":2,"total":2}', detail: 'dat_phong', note: '' })
  assert.equal(notificationLink({ kind: 'sinh.duyet', document_id: null }), '/')
  for (const lang of ['vi', 'en']) {
    const all = JSON.parse(read(`../app/locales/${lang}.json`))
    assert.match(all.notify.sinhApproval ?? '', /\{step\}.*\{total\}/, `${lang} sinhApproval`)
    assert.match(all.inbox.sinhRow ?? '', /\{row\}.*\{table\}|\{table\}.*\{row\}/, `${lang} sinhRow`)
    assert.ok(all.task.sinh.buoc1 && all.task.sinh.buoc2, `${lang} task.sinh`)
  }
})

test('hộp việc xin link và tải lại sau khi duyệt ngay trong dòng', () => {
  const page = read('../app/pages/index.vue')
  assert.match(page, /myTasks \{[^}]*\blink\b/)
  assert.match(page, /<TaskQueueItem [^>]*@done="load"/)
  const item = read('../app/components/TaskQueueItem.vue')
  assert.match(item, /completeTask\(taskId: \$t, outcome: \$o\)/)
})
