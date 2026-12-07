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
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import {
  SINH_ERRORS, canCreateSinh, createSinhBuilder, newSinhBuilder, parseSpec, readPlan, sinhHttpError, sinhPath,
} from '../app/utils/sinhBuilder.ts'
import { formSchema } from '../app/lib/sinh-openapi.js'
import type { BuilderTransport } from '../app/utils/sinhBuilder.ts'

const spec = { phien_ban: 1, bang: 'muon_phong', cot: [] }
const plan = () => ({ ok: true, bang: 'muon_phong', duong_dan: '/sinh/#/muon_phong', thao_tac: ['Create table'],
  sql: 'create table', loi: [], xem_truoc: { description: 'Room loans', required: ['id', 'phong'],
    properties: { id: { type: 'integer', description: '<pk/>' }, phong: { type: 'string', description: 'Room' } } } })
const advice = () => ({ ...plan(), giai_thich: 'Room loans form', goi_y: [], cau_hoi: [],
  chua_ho_tro: [], dac_ta: spec })
const read = (file: string) => readFileSync(new URL(file, import.meta.url), 'utf8')
function setup(transport?: BuilderTransport) {
  const state = newSinhBuilder()
  const calls: { path: string; body: any }[] = []
  const builder = createSinhBuilder(state, async (path, body, signal) => {
    calls.push({ path, body })
    return transport ? transport(path, body, signal) : path.includes('tu-van') ? advice() : plan()
  })
  return { state, calls, builder }
}
function deferred() {
  let resolve!: (value: unknown) => void
  const promise = new Promise((ok) => { resolve = ok })
  return { promise, resolve }
}

test('only tenant administrators may create; preview uses the exact /sinh mapper', () => {
  assert.equal(canCreateSinh('tenant_admin'), true)
  for (const role of ['director', 'staff', 'clerk', 'manager', null, undefined]) {
    assert.equal(canCreateSinh(role), false)
  }
  assert.equal(read('../app/lib/sinh-openapi.js'), read('../../sinh/public/openapi.js'))
  const { schema } = formSchema({ definitions: { muon_phong: plan().xem_truoc } }, 'muon_phong')
  assert.deepEqual(Object.keys(schema.properties), ['phong'])
  assert.deepEqual(schema.required, ['phong'])
})
test('advice never creates; explicit acceptance is required before create', async () => {
  const { builder, state, calls } = setup()
  await builder.consult('Track rooms')
  await builder.create()
  assert.equal(calls.length, 1)
  assert.deepEqual(calls[0].body.lich_su, [{ vai: 'nguoi', noi_dung: 'Track rooms' }])
  assert.equal(calls[0].body.dac_ta, null)
  assert.equal(state.accepted, false)
  builder.accept()
  await builder.create()
  assert.deepEqual(calls[1], { path: '/rest/v1/rpc/tao', body: {
    dac_ta: spec, mo_ta: 'Track rooms', thu: false,
  } })
  assert.equal(state.created, '/sinh/#/muon_phong')
  await builder.create()
  assert.equal(calls.length, 2)
})
test('manual editing invalidates approval and requires a fresh dry run', async () => {
  const { builder, state, calls } = setup()
  await builder.consult('Rooms')
  builder.accept()
  builder.edit(JSON.stringify({ ...spec, gioi_thieu: 'Changed' }))
  assert.equal(state.accepted, false)
  assert.equal(state.plan, null)
  builder.accept()
  await builder.create()
  assert.equal(calls.length, 1)
  await builder.preview()
  assert.equal(calls[1].body.thu, true)
  builder.accept()
  assert.equal(state.accepted, true)
})
test('changed specification cannot reuse an approval, even if changed outside the editor', async () => {
  const { builder, state, calls } = setup()
  await builder.consult('Rooms')
  builder.accept()
  state.draft += ' '
  await builder.create()
  assert.equal(calls.length, 1)
})
test('latest request and full bounded history are sent on refinement', async () => {
  const { builder, state, calls } = setup()
  await builder.consult('Rooms')
  await builder.consult('Add attendees')
  assert.equal(calls[1].body.lich_su.length, 3)
  assert.deepEqual(calls[1].body.dac_ta, spec)
  assert.equal(state.description, 'Add attendees')
  assert.equal(state.accepted, false)
})
test('blank, oversized messages, history and invalid JSON do not send requests', async () => {
  const { builder, state, calls } = setup()
  await builder.consult(' ')
  assert.equal(state.error, 'message_limit')
  await builder.consult('x'.repeat(4001))
  assert.equal(calls.length, 0)
  state.history = Array.from({ length: 20 }, () => ({ vai: 'nguoi', noi_dung: 'x' }))
  await builder.consult('Rooms')
  assert.equal(state.error, 'history_limit')
  state.history = []
  builder.edit('{')
  await builder.preview()
  assert.equal(state.error, 'invalid_json')
  assert.equal(calls.length, 0)
  for (const invalid of ['null', '[]', 'true', '1', '"text"']) assert.throws(() => parseSpec(invalid))
  assert.throws(() => parseSpec(' '.repeat(80001)), /spec_too_large/)
})
test('late advice after cancellation cannot replace a newer response', async () => {
  const old = deferred()
  let count = 0
  const { builder, state } = setup(async () => ++count === 1 ? old.promise : {
    ...advice(), giai_thich: 'New response',
  })
  const pending = builder.consult('Old')
  builder.cancel()
  await builder.consult('New')
  old.resolve(advice())
  await pending
  assert.equal(state.advice?.giai_thich, 'New response')
  assert.equal(state.busy, null)
})
test('double clicks do not send parallel creation requests; create cannot be cancelled in the UI', async () => {
  const held = deferred()
  const { builder, state, calls } = setup(async (path) => path.includes('tu-van') ? advice() : held.promise)
  await builder.consult('Rooms')
  builder.accept()
  const pending = builder.create()
  await builder.create()
  builder.cancel()
  builder.edit('{}')
  assert.equal(state.busy, 'create')
  assert.equal(calls.length, 2)
  held.resolve(plan())
  await pending
  assert.equal(state.created, '/sinh/#/muon_phong')
})
test('creation with a lost response is not automatically retried', async () => {
  const { builder, state, calls } = setup(async (path) => {
    if (path.includes('tu-van')) return advice()
    throw new Error('network')
  })
  await builder.consult('Rooms')
  builder.accept()
  await builder.create()
  assert.equal(state.error, 'create_unknown')
  assert.equal(state.uncertain, true)
  await builder.create()
  await builder.consult('Rooms again')
  assert.equal(calls.length, 2)
})
test('disabled, quota and database errors do not need successful-plan fields', async () => {
  for (const ma of ['tat', 'qua_han_muc', 'bang_da_co', 'thieu_don_vi', 'csdl_tu_choi']) {
    const { builder, state, calls } = setup(async () => ({
      ...advice(), ok: false, bang: null, xem_truoc: null, loi: [{ ma, duong: '', thong_bao: ma }],
    }))
    await builder.consult('Rooms')
    builder.accept()
    await builder.create()
    assert.equal(state.plan?.loi[0]?.ma, ma)
    assert.equal(calls.length, 1)
  }
  assert.equal(readPlan({ ok: false, loi: [] }).ok, false)
})
test('HTTP failures retain the conversation and deny approval', async () => {
  let fail = false
  const { builder, state } = setup(async () => {
    if (fail) throw new Error('ai_unavailable')
    return advice()
  })
  await builder.consult('Rooms')
  fail = true
  await builder.consult('Add date')
  assert.equal(state.history.length, 2)
  assert.equal(state.description, 'Rooms')
  assert.equal(state.error, 'ai_unavailable')
  assert.equal(state.plan, null)
})
test('only a matching internal app link is accepted; model output is never used as HTML', () => {
  for (const url of ['https://evil.test', '//evil.test', 'javascript:alert(1)', '/sinh/#/different']) {
    assert.equal(sinhPath(url, 'muon_phong'), '')
  }
  assert.throws(() => readPlan({ ok: true, loi: [] }), /invalid_response/)
  assert.throws(() => readPlan({ ok: false, loi: [{}] }), /invalid_response/)
  const page = read('../app/pages/ung-dung/tao-tu-mo-ta.vue')
  assert.equal(page.includes('v-html'), false)
  assert.equal(page.includes('localStorage'), false)
  assert.equal(page.includes('sessionStorage'), false)
})
test('all transport and plan errors have translations in both languages', () => {
  const codes = ['tat', 'qua_han_muc', 'bang_da_co', 'thieu_don_vi', 'ten_sai', 'ten_danh_rieng',
    'kieu_sai', 'thieu', 'qua_dai', 'lua_chon_sai', 'cot_khong_co', 'csdl_tu_choi', 'ten_trung', 'ky_tu_la', 'other']
  for (const lang of ['vi', 'en']) {
    const dict = JSON.parse(read(`../app/locales/${lang}.json`)).sinhBuilder
    for (const code of SINH_ERRORS) assert.equal(typeof dict.error[code], 'string')
    for (const code of codes) assert.equal(typeof dict.planError[code], 'string')
  }
})
test('HTML gateway failures retain HTTP meaning; creation 429 can be retried after waiting', async () => {
  for (const [status, code] of [[401, 'session'], [403, 'blocked'], [429, 'rate_limited'], [504, 'timeout']]) {
    assert.equal(sinhHttpError(Number(status), null, false), code)
  }
  assert.equal(sinhHttpError(422, { detail: [] }, true), 'invalid_request')
  assert.equal(sinhHttpError(503, { detail: { code: 'ai_timeout' } }, true), 'ai_timeout')
  let fail = true
  const { builder, state, calls } = setup(async (path) => {
    if (path.includes('tu-van')) return advice()
    if (fail) throw new Error(sinhHttpError(429, null, false))
    return plan()
  })
  await builder.consult('Rooms')
  builder.accept()
  await builder.create()
  assert.equal(state.error, 'rate_limited')
  assert.equal(state.uncertain, false)
  fail = false
  await builder.create()
  assert.equal(calls.length, 3)
  assert.equal(state.created, '/sinh/#/muon_phong')
})
