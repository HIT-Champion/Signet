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
  MAX_TURNS, SINH_ERRORS, canCreateSinh, createSinhBuilder, createSummary, draftTitle, newSinhBuilder, parseSpec,
  readAdvice, readApps, readDraft, readDrafts, readPlan, sampleReports, sinhHttpError, sinhPath, specColumns,
  specProcess, trimHistory,
} from '../app/utils/sinhBuilder.ts'
import { formSchema } from '../app/lib/sinh-openapi.js'
import type { BuilderTransport, Turn } from '../app/utils/sinhBuilder.ts'

const spec = { phien_ban: 1, bang: 'muon_phong', cot: [] }
const plan = () => ({ ok: true, bang: 'muon_phong', duong_dan: '/sinh/#/muon_phong', thao_tac: ['Create table'],
  sql: 'create table', loi: [], xem_truoc: { description: 'Room loans', required: ['id', 'phong'],
    properties: { id: { type: 'integer', description: '<pk/>' }, phong: { type: 'string', description: 'Room' } } } })
// Dạng cũ (#638, chưa có khóa của #661): trang vẫn phải chạy
const advice = () => ({ ...plan(), giai_thich: 'Room loans form', goi_y: [], cau_hoi: [],
  chua_ho_tro: [], dac_ta: spec })
const read = (file: string) => readFileSync(new URL(file, import.meta.url), 'utf8')
const drafted: BuilderTransport = async (path) => path.endsWith('nhap_luu') ? { ok: true, id: 'd1' }
  : path.endsWith('nhap_ds') ? { ok: true, nhap: [] } : { ok: true }
// Lời gọi rpc/nhap_* (nháp) ghi riêng vào saves để các test cũ vẫn đếm đúng lời gọi tư vấn, kiểm thử, tạo
function setup(transport?: BuilderTransport, drafts: BuilderTransport = drafted) {
  const state = newSinhBuilder()
  const calls: { path: string; body: any }[] = []
  const saves: { path: string; body: any }[] = []
  const builder = createSinhBuilder(state, async (path, body, signal) => {
    if (path.includes('/rpc/nhap_')) {
      saves.push({ path, body })
      return drafts(path, body, signal)
    }
    calls.push({ path, body })
    return transport ? transport(path, body, signal) : path.includes('tu-van') ? advice() : plan()
  })
  return { state, calls, saves, builder }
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
test('history and current specification are sent on refinement; the first request describes the app', async () => {
  const { builder, state, calls } = setup()
  await builder.consult('Rooms')
  await builder.consult('Add attendees')
  assert.equal(calls[1].body.lich_su.length, 3)
  assert.deepEqual(calls[1].body.dac_ta, spec)
  assert.equal(state.description, 'Rooms')
  assert.equal(state.accepted, false)
})
test('at most 40 turns are sent and saved; the oldest go first but the first request stays', async () => {
  const turns = (n: number): Turn[] => Array.from({ length: n }, (_, i) => ({
    vai: i % 2 ? 'tro_ly' : 'nguoi', noi_dung: `t${i}`,
  }))
  assert.equal(trimHistory(turns(MAX_TURNS)).length, MAX_TURNS)
  const trimmed = trimHistory(turns(45))
  assert.equal(trimmed.length, MAX_TURNS)
  assert.equal(trimmed[0]!.noi_dung, 't0')
  assert.equal(trimmed[1]!.noi_dung, 't6')
  assert.equal(trimmed.at(-1)!.noi_dung, 't44')
  const { builder, state, calls, saves } = setup()
  state.history = turns(50)
  await builder.consult('One more')
  await builder.saved()
  assert.equal(calls[0].body.lich_su.length, MAX_TURNS)
  assert.equal(calls[0].body.lich_su[0].noi_dung, 't0')
  assert.equal(calls[0].body.lich_su.at(-1).noi_dung, 'One more')
  assert.equal(state.history.length, 52)
  assert.equal(saves[0].body.lich_su.length, MAX_TURNS)
  assert.equal(saves[0].body.lich_su.at(-1).vai, 'tro_ly')
})
test('blank, oversized messages and invalid JSON do not send requests', async () => {
  const { builder, state, calls } = setup()
  await builder.consult(' ')
  assert.equal(state.error, 'message_limit')
  await builder.consult('x'.repeat(4001))
  assert.equal(calls.length, 0)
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
  assert.equal(state.advice?.loi_nhan, 'New response')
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
    'kieu_sai', 'thieu', 'qua_dai', 'lua_chon_sai', 'cot_khong_co', 'csdl_tu_choi', 'ten_trung', 'ky_tu_la', 'other',
    'khong_sua_duoc', 'khong_xoa_duoc', 'khong_ap_dung', 'ngoai_khoang', 'bang_khong_co', 'vai_trung',
    'xac_nhan_sai', 'khong_co']
  for (const lang of ['vi', 'en']) {
    const dict = JSON.parse(read(`../app/locales/${lang}.json`)).sinhBuilder
    for (const code of SINH_ERRORS) assert.equal(typeof dict.error[code], 'string')
    for (const code of codes) assert.equal(typeof dict.planError[code], 'string')
    for (const code of ['save', 'full', 'list', 'delete']) assert.equal(typeof dict.draftError[code], 'string')
    for (const key of ['title', 'hint', 'label', 'button', 'done']) {
      assert.equal(typeof dict.remove[key], 'string')
    }
    for (const key of ['purpose', 'enters', 'views', 'fields', 'reports', 'prints']) {
      assert.equal(typeof dict.card[key], 'string')
    }
  }
})
test('main-flow Vietnamese text avoids technical words; JSON only in the advanced section', () => {
  const dict = JSON.parse(read('../app/locales/vi.json')).sinhBuilder
  const technical = new Set(['advanced', 'spec', 'sql', 'beforeCreate', 'error', 'planError'])
  const words = /\b(bảng|cột|kiểu|json|schema|enum)\b/iu
  for (const [key, value] of Object.entries(dict)) {
    if (technical.has(key)) continue
    for (const text of typeof value === 'string' ? [value] : Object.values(value as Record<string, string>)) {
      assert.equal(words.test(text), false, `${key}: ${text}`)
    }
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

// #661: dạng trả lời mới, xem trước bằng dòng mẫu, nháp ở máy chủ
const fullSpec = { phien_ban: 1, bang: 'muon_phong', nhan: { vi: 'Mượn phòng', en: 'Room loans' }, cot: [
  { ten: 'loai', nhan: { vi: 'Loại phòng', en: 'Room type' }, kieu: 'mot_lua_chon',
    lua_chon: ['Hội trường', 'Phòng học', 'Phòng họp'] },
  { ten: 'ngay', nhan: { vi: 'Ngày mượn', en: '' }, kieu: 'ngay' },
  { ten: 'so_nguoi', nhan: { vi: 'Số người' }, kieu: 'so_nguyen' },
  { ten: 'may_chieu', nhan: { vi: 'Máy chiếu', en: 'Projector' }, kieu: 'dung_sai' },
], bao_cao: [
  { ten: 'Theo loại', nhom: 'loai', phep_tinh: 'đếm', cot_so: null, kieu_hien: 'cột' },
  { ten: 'Người theo tháng', nhom: 'ngay', phep_tinh: 'tổng', cot_so: 'so_nguoi', kieu_hien: 'bảng' },
  { ten: 'Trung bình', nhom: 'loai', phep_tinh: 'trung bình', cot_so: 'so_nguoi', kieu_hien: 'tròn' },
  { ten: 'Sai nhóm', nhom: 'khong_co', phep_tinh: 'đếm', cot_so: null, kieu_hien: 'cột' },
  { ten: 'Sai cột số', nhom: 'loai', phep_tinh: 'tổng', cot_so: 'khong_co', kieu_hien: 'cột' },
], mau_in: [{ ten: 'Phiếu', noi_dung: '# Phiếu' }] }
const rows = [
  { loai: 'Phòng học', ngay: '2026-12-01', so_nguoi: 30, may_chieu: true },
  { loai: 'Hội trường', ngay: '2026-11-20', so_nguoi: 100, may_chieu: false },
  { loai: 'Phòng học', ngay: '2026-12-05', so_nguoi: 40 },
  { loai: 'Phòng học', ngay: '2026-11-02', so_nguoi: 'x' },
  { loai: null, ngay: '2026-12-09', so_nguoi: 5 },
]
const agentic = () => ({ ...plan(), dang: 'de_xuat', loi_nhan: 'Em đề xuất ứng dụng Mượn phòng.',
  giai_thich: 'Em đề xuất ứng dụng Mượn phòng.', goi_y: [], cau_hoi: [], chua_ho_tro: [], dac_ta: fullSpec,
  lua_chon: [{ nhan: 'Được', gia_tri: 'dong_y' }], thay_doi: ['Đã thêm ô «Số người»'], du_lieu_mau: rows,
  tom_tat: { muc_dich: 'Theo dõi mượn phòng', ai_nhap: 'Giáo vụ', ai_xem: 'Cả khoa', thong_tin: ['Ngày mượn — ngày'],
    bao_cao: ['Đếm số lượt theo Loại phòng'], mau_in: ['Phiếu'] },
  da_co: [{ loai: 'ung_dung', ten: 'nghi_phep', nhan: 'Đơn nghỉ phép', duong_dan: '/nghi-phep' }],
  buoc: [{ cong_cu: 'ung_dung_da_co', tom_tat: 'Đã xem 3 ứng dụng của đơn vị' }], mau: null })

test('replies of the old backend still read; missing new keys are empty', () => {
  const { advice: old, plan: checked } = readAdvice(advice())
  assert.equal(old.loi_nhan, 'Room loans form')
  assert.deepEqual([old.lua_chon, old.thay_doi, old.du_lieu_mau, old.da_co, old.buoc], [[], [], [], [], []])
  assert.equal(old.tom_tat, null)
  assert.equal(checked?.ok, true)
  const { advice: next } = readAdvice(agentic())
  assert.equal(next.tom_tat?.ai_xem, 'Cả khoa')
  assert.deepEqual(next.thay_doi, ['Đã thêm ô «Số người»'])
  assert.equal(next.du_lieu_mau.length, 5)
  assert.equal(next.buoc[0]!.tom_tat, 'Đã xem 3 ứng dụng của đơn vị')
  const partial = readAdvice({ loi_nhan: 'Hello', giai_thich: 'Old', tom_tat: { muc_dich: 'X', thong_tin: 'bad' } })
  assert.equal(partial.advice.loi_nhan, 'Hello')
  assert.deepEqual(partial.advice.tom_tat, { muc_dich: 'X', ai_nhap: '', ai_xem: '', thong_tin: [], bao_cao: [],
    mau_in: [] })
  assert.equal(partial.plan, null)
  for (const bad of [null, [], {}, { loi_nhan: ' ' }, { loi_nhan: 'x', dac_ta: [] }, { loi_nhan: 'x', dac_ta: 'x' },
    { loi_nhan: 'x', ok: true, loi: [] }, { loi_nhan: 'x', ok: false }]) {
    assert.throws(() => readAdvice(bad), /invalid_response/)
  }
})
test('choices are capped at four; existing-app links must be internal; empty steps are dropped', () => {
  const { advice: a } = readAdvice({ loi_nhan: 'Ai được xem?', ok: null, dac_ta: null,
    lua_chon: [{ nhan: 'A' }, { nhan: ' ' }, 'B', { nhan: 'C' }, { nhan: 'D' }, { nhan: 'E' }, { nhan: 'F' }],
    da_co: ['https://evil.test', '//evil.test', 'javascript:alert(1)', '/\\evil.test', '/sinh/#/don_nghi', '']
      .map((duong_dan, i) => ({ loai: 'sinh', ten: `t${i}`, nhan: `App ${i}`, duong_dan })),
    buoc: [{ cong_cu: 'tim_mau', tom_tat: ' ' }, { cong_cu: 'tim_mau', tom_tat: 'Đã tìm 2 mẫu' }] })
  assert.deepEqual(a.lua_chon.map((c) => c.nhan), ['A', 'C', 'D', 'E'])
  assert.deepEqual(a.da_co.map((e) => e.duong_dan), ['/sinh/#/don_nghi'])
  assert.deepEqual(a.buoc.map((b) => b.tom_tat), ['Đã tìm 2 mẫu'])
})
test('a question reply keeps the current specification and cannot be accepted', async () => {
  const question = { dang: 'hoi', loi_nhan: 'Ai được xem các đơn?', giai_thich: 'Ai được xem các đơn?',
    lua_chon: [{ nhan: 'Cả khoa', gia_tri: 'khoa' }], dac_ta: null, ok: null, xem_truoc: null, loi: [] }
  const { builder, state, calls } = setup(async () => question)
  await builder.consult('Rooms')
  assert.equal(state.plan, null)
  assert.equal(state.draft, '')
  assert.equal(state.advice?.lua_chon[0]!.nhan, 'Cả khoa')
  builder.accept()
  assert.equal(state.accepted, false)
  await builder.consult('Cả khoa')
  assert.deepEqual(calls[1].body.lich_su.map((t: Turn) => t.noi_dung),
    ['Rooms', 'Ai được xem các đơn?', 'Cả khoa'])
  assert.equal(calls[1].body.dac_ta, null)
})
test('sample reports count, sum and average sample rows like /sinh; invalid reports are skipped', () => {
  const reports = sampleReports(fullSpec, rows, 'vi')
  assert.deepEqual(reports.map((r) => r.ten), ['Theo loại', 'Người theo tháng', 'Trung bình'])
  assert.deepEqual(reports[0]!.rows, [{ nhan: 'Hội trường', giaTri: 1 }, { nhan: 'Phòng học', giaTri: 3 },
    { nhan: 'Phòng họp', giaTri: 0 }])
  assert.equal(reports[0]!.max, 3)
  assert.deepEqual(reports[1]!.rows, [{ nhan: '11/2026', giaTri: 100 }, { nhan: '12/2026', giaTri: 75 }])
  assert.deepEqual(reports[2]!.rows.map((r) => r.giaTri), [100, 35, 0])
  assert.deepEqual(sampleReports(null, rows, 'vi'), [])
  assert.deepEqual(sampleReports(fullSpec, [], 'vi')[0]!.rows.map((r) => r.giaTri), [0, 0, 0])
  assert.deepEqual(sampleReports({ ...fullSpec, bao_cao: [{ ...fullSpec.bao_cao[2], phep_tinh: 'trung bình' }] },
    rows, 'vi')[0]!.rows.map((r) => r.giaTri), [100, 35, 0])
})
test('sample columns and the creation question use plain labels in the current language', () => {
  assert.deepEqual(specColumns(fullSpec, 'en').map((c) => c.nhan), ['Room type', 'Ngày mượn', 'Số người', 'Projector'])
  assert.deepEqual(specColumns({ cot: [{ ten: 'x' }, { nhan: { vi: 'No name' } }, 'bad'] }, 'vi'),
    [{ ten: 'x', nhan: 'x', kieu: '', lua_chon: [] }])
  assert.deepEqual(createSummary(fullSpec, 'en'), { name: 'Room loans', fields: 4, reports: 5, prints: 1 })
  assert.deepEqual(createSummary(null, 'vi'), { name: '', fields: 0, reports: 0, prints: 0 })
})
test('draft titles are the first request, whitespace folded, at most 60 characters', () => {
  assert.equal(draftTitle([{ vai: 'tro_ly', noi_dung: 'Hi' }, { vai: 'nguoi', noi_dung: '  Track\n room  loans ' }]),
    'Track room loans')
  const long = draftTitle([{ vai: 'nguoi', noi_dung: 'x'.repeat(100) }])
  assert.equal(long.length, 60)
  assert.ok(long.endsWith('…'))
})
test('each reply saves the turn as a draft; the draft id is reused, created apps record the table', async () => {
  const { builder, state, saves } = setup()
  await builder.consult('Rooms')
  await builder.saved()
  assert.deepEqual(saves[0], { path: '/rest/v1/rpc/nhap_luu', body: {
    id: null, tieu_de: 'Rooms', lich_su: state.history, dac_ta: spec, bang: null,
  } })
  assert.equal(state.draftId, 'd1')
  builder.accept()
  await builder.create()
  await builder.saved()
  assert.equal(saves.length, 2)
  assert.equal(saves[1]!.body.id, 'd1')
  assert.equal(saves[1]!.body.bang, 'muon_phong')
})
test('saving waits for the previous save so a new draft is not created twice', async () => {
  const first = deferred()
  let n = 0
  const { builder, saves, state } = setup(undefined, async (path) => path.endsWith('nhap_luu') && ++n === 1
    ? first.promise : { ok: true, id: 'd7' })
  await builder.consult('Rooms')
  await builder.consult('Add date')
  assert.equal(saves.length, 1)
  first.resolve({ ok: true, id: 'd7' })
  await builder.saved()
  assert.equal(saves.length, 2)
  assert.equal(saves[1]!.body.id, 'd7')
  assert.equal(state.draftId, 'd7')
})
test('save failures are reported quietly and never stop the conversation', async () => {
  let reply: unknown = new Error('network')
  const { builder, state, calls } = setup(undefined, async () => {
    if (reply instanceof Error) throw reply
    return reply
  })
  await builder.consult('Rooms')
  await builder.saved()
  assert.equal(state.draftError, 'save')
  assert.equal(state.error, '')
  reply = { ok: false, loi: [{ ma: 'qua_han_muc', duong: '', thong_bao: '' }] }
  await builder.consult('Add date')
  await builder.saved()
  assert.equal(state.draftError, 'full')
  assert.equal(state.history.length, 4)
  assert.equal(calls.length, 2)
  reply = { ok: true, id: 'd3' }
  await builder.consult('Add room')
  await builder.saved()
  assert.equal(state.draftError, '')
})
test('drafts can be listed, resumed with a fresh dry run and deleted', async () => {
  const history = [{ vai: 'nguoi', noi_dung: 'Rooms' }, { vai: 'tro_ly', noi_dung: 'Room loans form' }]
  const { builder, state, calls, saves } = setup(undefined, async (path, body: any) => {
    if (path.endsWith('nhap_ds')) return { ok: true, nhap: [
      { id: 'd1', tieu_de: 'Rooms', cap_nhat: '2026-12-08T10:00:00Z', bang: null },
      { id: 'd2', tieu_de: 'Cars', cap_nhat: '2026-12-07T10:00:00Z', bang: 'dang_ky_xe' }, { tieu_de: 'no id' }] }
    if (path.endsWith('nhap_doc')) return { ok: true, nhap: { id: body.id, tieu_de: 'Rooms', lich_su: history,
      dac_ta: spec, bang: null, cap_nhat: '' } }
    if (path.endsWith('nhap_xoa')) return { ok: body.id === 'd1' }
    return { ok: true, id: body.id ?? 'new' }
  })
  await builder.listDrafts()
  assert.deepEqual(state.drafts.map((d) => [d.id, d.bang]), [['d1', null], ['d2', 'dang_ky_xe']])
  await builder.openDraft('d1')
  assert.deepEqual(state.history, history)
  assert.equal(state.draftId, 'd1')
  assert.deepEqual(calls.at(-1), { path: '/rest/v1/rpc/tao', body: { dac_ta: spec, mo_ta: 'Rooms', thu: true } })
  assert.equal(state.plan?.ok, true)
  await builder.consult('Add date')
  await builder.saved()
  assert.equal(saves.at(-1)!.body.id, 'd1')
  await builder.deleteDraft('d2')
  assert.equal(state.draftError, 'delete')
  assert.equal(state.drafts.length, 2)
  await builder.deleteDraft('d1')
  assert.deepEqual(state.drafts.map((d) => d.id), ['d2'])
  assert.equal(state.draftId, null)
  assert.equal(state.draftError, '')
})
test('broken draft responses are rejected', async () => {
  for (const bad of [null, { ok: false, nhap: [] }, { ok: true }]) assert.throws(() => readDrafts(bad))
  for (const bad of [{ ok: true, nhap: { id: 'd', lich_su: [] } },
    { ok: true, nhap: { id: 'd', lich_su: [{ vai: 'he_thong', noi_dung: 'x' }] } },
    { ok: true, nhap: { id: 'd', lich_su: [{ vai: 'nguoi', noi_dung: 'x' }], dac_ta: [] } }]) {
    assert.throws(() => readDraft(bad), /invalid_response/)
  }
  const { builder, state } = setup(undefined, async () => ({ ok: true, nhap: 'x' }))
  await builder.listDrafts()
  assert.equal(state.draftError, 'list')
  await builder.openDraft('d1')
  assert.equal(state.error, 'invalid_response')
  assert.deepEqual(state.history, [])
})
test('switching account drops pending draft work of the previous account', async () => {
  const held = deferred()
  const { builder, state, saves } = setup(undefined, async () => held.promise)
  await builder.consult('Rooms')
  await builder.consult('Add date')
  builder.reset()
  held.resolve({ ok: true, id: 'old' })
  await builder.saved()
  assert.equal(saves.length, 1)
  assert.equal(state.draftId, null)
  assert.deepEqual(state.history, [])
})

// #662: chế độ sửa ứng dụng đã tạo — rpc/dac_ta, rpc/sua (thu true rồi false), rpc/xoa với tên gõ lại
const running = { phien_ban: 1, bang: 'muon_phong', nhan: { vi: 'Mượn phòng', en: 'Room loans' }, cot: [] }
const editing: BuilderTransport = async (path, body: any) => path.endsWith('dac_ta')
  ? (body.bang === 'muon_phong' ? { ok: true, dac_ta: running, loi: [] }
    : { ok: false, loi: [{ duong: 'bang', ma: 'khong_co', thong_bao: 'x' }] })
  : path.endsWith('xoa') ? (body.xac_nhan === 'Mượn phòng' ? { ok: true, loi: [] }
    : { ok: false, loi: [{ duong: 'bang', ma: 'khong_xoa_duoc', thong_bao: 'x' }] })
  : path.includes('tu-van') ? { ...advice(), dac_ta: running } : plan()

test('created apps are listed from rpc/da_tao; bad table names are dropped', async () => {
  assert.deepEqual(readApps({ ok: true, bang: [{ bang: 'muon_phong', nhan: 'Mượn phòng' }, { bang: 'Bad name' },
    { bang: 'xe', nhan: '' }] }), [{ bang: 'muon_phong', nhan: 'Mượn phòng' }, { bang: 'xe', nhan: 'xe' }])
  assert.throws(() => readApps({ ok: false }), /invalid_response/)
  const { builder, state, calls } = setup(async () => ({ ok: true, bang: [{ bang: 'xe', nhan: 'Xe' }] }))
  await builder.listApps()
  assert.deepEqual(calls, [{ path: '/rest/v1/rpc/da_tao', body: {} }])
  assert.deepEqual(state.apps, [{ bang: 'xe', nhan: 'Xe' }])
})
test('editing reads the running app, dry-runs and saves through rpc/sua only, and saves no draft', async () => {
  const { builder, state, calls, saves } = setup(editing)
  await builder.editApp('muon_phong')
  assert.equal(state.editing, 'muon_phong')
  assert.equal(state.editName, 'Mượn phòng')
  assert.deepEqual(JSON.parse(state.draft), running)
  assert.deepEqual(calls.map((c) => c.path), ['/rest/v1/rpc/dac_ta', '/rest/v1/rpc/sua'])
  assert.deepEqual(calls[1]!.body, { bang: 'muon_phong', dac_ta: running, mo_ta: '', thu: true })
  await builder.consult('Add a phone field')
  assert.deepEqual(calls[2]!.body, { lich_su: state.history.slice(0, 1), dac_ta: running, bang: 'muon_phong' })
  builder.accept()
  await builder.create()
  assert.deepEqual(calls.at(-1), { path: '/rest/v1/rpc/sua', body: {
    bang: 'muon_phong', dac_ta: running, mo_ta: 'Add a phone field', thu: false } })
  assert.equal(state.created, '/sinh/#/muon_phong')
  assert.equal(calls.some((c) => c.path.endsWith('/rpc/tao')), false)
  await builder.saved()
  assert.equal(saves.length, 0)
})
test('an app that is not the unit\'s cannot be opened for editing', async () => {
  const { builder, state } = setup(editing)
  await builder.editApp('cua_khac')
  assert.equal(state.error, 'app_missing')
  assert.equal(state.editing, null)
  assert.equal(state.draft, '')
})
test('removing needs the exact name; database refusals stay on the page; success locks the page', async () => {
  const { builder, state, calls } = setup(async (path, body: any) => path.endsWith('xoa')
    && body.xac_nhan === 'Mượn phòng' && calls.filter((c) => c.path.endsWith('xoa')).length === 1
    ? { ok: false, loi: [{ duong: 'bang', ma: 'khong_xoa_duoc', thong_bao: 'x' }] } : editing(path, body,
      AbortSignal.timeout(1000)))
  await builder.editApp('muon_phong')
  const before = calls.length
  await builder.remove('Mượn')
  assert.equal(calls.length, before) // tên chưa đúng: không gửi
  await builder.remove(' Mượn phòng ')
  assert.deepEqual(calls.at(-1), { path: '/rest/v1/rpc/xoa', body: { bang: 'muon_phong', xac_nhan: 'Mượn phòng' } })
  assert.equal(state.removeError, 'khong_xoa_duoc')
  assert.equal(state.removed, '')
  await builder.remove('Mượn phòng')
  assert.equal(state.removed, 'Mượn phòng')
  assert.equal(state.removeError, '')
  await builder.consult('More')
  assert.equal(calls.at(-1)!.path, '/rest/v1/rpc/xoa')
})
test('a lost removal or save response is uncertain and never retried', async () => {
  for (const kind of ['remove', 'save'] as const) {
    const { builder, state, calls } = setup(async (path, body, signal) => path.endsWith('xoa')
      || (path.endsWith('sua') && (body as any).thu === false) ? Promise.reject(new Error('network'))
      : editing(path, body, signal))
    await builder.editApp('muon_phong')
    if (kind === 'remove') await builder.remove('Mượn phòng')
    else { builder.accept(); await builder.create() }
    assert.equal(state.error, kind === 'remove' ? 'remove_unknown' : 'save_unknown')
    assert.equal(state.uncertain, true)
    const sent = calls.length
    await builder.remove('Mượn phòng')
    await builder.create()
    assert.equal(calls.length, sent)
  }
})
test('opening a draft leaves edit mode', async () => {
  const { builder, state, calls } = setup(editing, async (path, body: any) => path.endsWith('nhap_doc')
    ? { ok: true, nhap: { id: body.id, lich_su: [{ vai: 'nguoi', noi_dung: 'Rooms' }], dac_ta: spec } } : { ok: true })
  await builder.editApp('muon_phong')
  await builder.openDraft('d1')
  assert.equal(state.editing, null)
  assert.equal(calls.at(-1)!.path, '/rest/v1/rpc/tao')
})
test('sample reports group by the approval status the server adds to sample rows', () => {
  const approval = { cot: [], bao_cao: [{ ten: 'By status', nhom: 'trang_thai', phep_tinh: '\u0111\u1ebfm' }] }
  const rows = ['A', 'B', 'A'].map((trang_thai) => ({ trang_thai }))
  assert.deepEqual(sampleReports(approval, rows, 'en'), [{ ten: 'By status', max: 2,
    rows: [{ nhan: 'A', giaTri: 2 }, { nhan: 'B', giaTri: 1 }] }])
  assert.deepEqual(sampleReports(approval, [{}], 'en'), [])
})

test('the approval flow preview has the same shapes and ids as the BPMN the workflow service deploys', () => {
  const words = { send: 'Send', yes: 'Yes', no: 'No', rejected: 'Rejected', approved: 'Approved' }
  const role = (vai: string) => `role:${vai}`
  assert.equal(specProcess({ ...spec, duyet: { buoc: [] } }, 'en', words, role), null)
  assert.equal(specProcess(spec, 'en', words, role), null)
  const flow = specProcess({ ...spec, duyet: { buoc: [{ vai: 'manager', nhan: { vi: 'Trưởng bộ môn duyệt',
    en: 'Head approval' } }, { vai: 'director' }] } }, 'en', words, role)!
  assert.deepEqual(flow.nodes.map((n) => `${n.id}:${n.name}`), ['batDau:Send', 'buoc1:Head approval', 'kq1:null',
    'khongDuyet1:Rejected', 'buoc2:role:director', 'kq2:null', 'khongDuyet2:Rejected', 'daDuyet:Approved'])
  // sinh_bpmn.py: việc 120x80 ở x 120 + 290k, gateway sau việc 50px, "Không duyệt" ngay dưới gateway ở y 218
  assert.deepEqual(flow.nodes.find((n) => n.id === 'buoc2'), { id: 'buoc2', kind: 'userTask',
    name: 'role:director', x: 410, y: 60, w: 120, h: 80, state: '' })
  assert.deepEqual(flow.edges.find((e) => e.id === 'tuChoi1')?.points, [315, 125, 315, 200])
  assert.deepEqual(flow.edges.find((e) => e.id === 'dongY2')?.points, [630, 100, 700, 100])
  assert.deepEqual([flow.width, flow.height], [756, 256])
})
