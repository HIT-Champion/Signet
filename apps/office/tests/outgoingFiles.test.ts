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

// Định dạng ngày giờ theo kiểu Việt Nam (dd/mm/yyyy), dùng chung cho mọi trang. Luôn theo giờ Việt Nam như
// svc-workflow và CSDL, không theo múi giờ của máy người dùng (đi công tác, máy đặt sai múi giờ).

import assert from 'node:assert/strict'
import { test } from 'node:test'
import { outgoingPrimary, outgoingHistory } from '../app/utils/outgoingFiles.ts'
const row = (id: string, role: string, version = 1) => ({ role, version, file: { id } })
test('only an unambiguous main is the primary; never pick an attachment or old draft', () => {
  assert.equal(outgoingPrimary([row('a', 'attachment'), row('d', 'draft')]), null)
  assert.equal(outgoingPrimary([row('a', 'main'), row('b', 'main')]), null)
  assert.equal(outgoingPrimary([row('a', 'attachment'), row('b', 'main')])?.file?.id, 'b')
})
test('history includes only draft files identified by submission or approval events', () => {
  const rows = [row('old', 'draft'), row('newer', 'draft', 2), row('legacy', 'draft'), row('now', 'main', 3)]
  const events = [
    { kind: 'office.document.submitted', data: { main: { file_id: 'old' } } },
    { kind: 'office.document.approved', data: { main: { file_id: 'newer' } } },
    { kind: 'other', data: { main: { file_id: 'legacy' } } },
  ]
  assert.deepEqual(outgoingHistory(rows, events).map(r => r.file?.id), ['newer', 'old'])
  assert.deepEqual(outgoingHistory(rows, []), [])
})
