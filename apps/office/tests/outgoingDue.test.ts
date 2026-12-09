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
import { outgoingDueError } from '../app/utils/outgoingDue.ts'

test('outgoing deadline accepts optional, today and future dates', () => {
  for (const value of ['', '2026-12-10', '2026-12-15', '2028-02-29']) {
    assert.equal(outgoingDueError(value, '2026-12-10'), '')
  }
})

test('outgoing deadline rejects past, nonexistent dates and unsupported years', () => {
  assert.equal(outgoingDueError('2026-12-09', '2026-12-10'), 'dueBefore')
  for (const value of ['2027-02-29', '2026-13-01', '2026-04-31', '10/12/2026']) {
    assert.equal(outgoingDueError(value, '2026-12-10'), 'format')
  }
  assert.equal(outgoingDueError('2100-01-01', '2026-12-10'), 'year')
})

test('unchanged overdue drafts remain editable, but a different past deadline is rejected', () => {
  assert.equal(outgoingDueError('2026-12-01', '2026-12-10', '2026-12-01'), '')
  assert.equal(outgoingDueError('2026-12-02', '2026-12-10', '2026-12-01'), 'dueBefore')
})
