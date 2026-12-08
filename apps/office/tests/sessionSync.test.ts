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

import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createSessionCoordinator, sessionNotice, type SessionNotice } from '../app/utils/sessionSync.ts'

const notice = (at: number, kind: 'login' | 'logout' = 'login'): SessionNotice =>
  ({ version: 1, id: `event-${at}`, sender: 'other-tab', kind, at })

function setup(initial: SessionNotice | null = null) {
  let stored = initial
  const changed: SessionNotice[] = []
  const sent: SessionNotice[] = []
  const bus = createSessionCoordinator({ sender: 'this-tab', initial, read: () => stored,
    write: (n) => { stored = n }, send: (n) => sent.push(n), changed: (n) => changed.push(n) })
  return { bus, changed, sent, store: (n: SessionNotice) => { stored = n } }
}

test('session notices reject malformed input and strip unknown fields, never copy credentials', () => {
  for (const value of [null, [], {}, { ...notice(1), kind: 'token' }, { ...notice(1), at: Infinity },
    { ...notice(1), id: '' }, { ...notice(1), sender: 'x'.repeat(101) }]) assert.equal(sessionNotice(value), null)
  assert.deepEqual(sessionNotice({ ...notice(1), access_token: 'secret' }), notice(1))
})

test('a login from another tab invalidates once, even when both transports deliver it', () => {
  const t = setup()
  t.store(notice(1)); t.bus.accept(notice(1)); t.bus.accept(notice(1)); t.bus.check()
  assert.deepEqual(t.changed, [notice(1)])
  assert.equal(t.sent.length, 0)
})

test('logout is propagated without publishing another logout or login', () => {
  const t = setup()
  t.bus.accept(notice(1, 'logout'))
  assert.deepEqual(t.changed, [notice(1, 'logout')])
  assert.equal(t.sent.length, 0)
})

test('latest storage revision wins over an old queued transport message', () => {
  const t = setup()
  t.store(notice(3))
  t.bus.accept(notice(2, 'logout'))
  assert.equal(t.changed.length, 0)
  t.bus.check()
  assert.deepEqual(t.changed, [notice(3)])
})

test('an older message cannot override the account after synchronization', () => {
  const t = setup()
  t.bus.accept(notice(4)); t.bus.accept(notice(2, 'logout'))
  assert.deepEqual(t.changed, [notice(4)])
})

test('publishing login carries only metadata and does not notify its own tab', () => {
  const t = setup()
  const n = t.bus.publish('login')
  t.bus.accept(n); t.bus.check()
  assert.deepEqual(Object.keys(n).sort(), ['at', 'id', 'kind', 'sender', 'version'])
  assert.equal(t.sent.length, 1)
  assert.equal(t.changed.length, 0)
})

test('a focused background tab catches up from storage, with no BroadcastChannel', () => {
  const t = setup(notice(1))
  t.store(notice(2, 'logout')); t.bus.check()
  assert.deepEqual(t.changed, [notice(2, 'logout')])
})

test('a restored tab with a remembered old revision detects a missed login', () => {
  const t = setup(notice(1)); t.store(notice(5)); t.bus.check()
  assert.deepEqual(t.changed, [notice(5)])
})

test('two local publications have increasing revisions even with an unchanged clock', () => {
  const t = setup()
  const a = t.bus.publish('logout'), b = t.bus.publish('login')
  assert.ok(b.at > a.at)
})

test('simultaneous revisions use a stable ID tie break', () => {
  const t = setup({ ...notice(1), id: 'b' })
  t.bus.accept({ ...notice(1), id: 'a' })
  t.bus.accept({ ...notice(1), id: 'c' })
  assert.deepEqual(t.changed, [{ ...notice(1), id: 'c' }])
})
