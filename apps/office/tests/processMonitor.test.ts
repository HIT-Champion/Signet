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

// Trang Giám sát quy trình (#603): trạng thái, tên, trang của một phiên; hai câu GraphQL hỏi đúng trường của hợp đồng
// K6 (db/metadata/actions.graphql); trang chỉ gọi khi là lãnh đạo, tự làm mới và thôi khi rời trang; mục menu chỉ cho
// lãnh đạo; chữ monitor.* đủ hai thứ tiếng, cùng tham số.

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

const { DETAIL_QUERY, DETAIL_REFRESH_MS, MAPS_QUERY, LIST_QUERY, LIST_REFRESH_MS, PAGE_SIZE, STATES, createRequestSlot,
  pageInfo, processLabel, rowStatus } = await import('../app/utils/processMonitor.ts')
const source = (rel: string) => readFileSync(new URL(rel, import.meta.url), 'utf8')

type Messages = { [key: string]: string | Messages }
const load = (lang: string) => JSON.parse(source(`../app/locales/${lang}.json`)) as Messages

/** Tên trường của một `type X { … }` trong SDL các Action (bỏ chuỗi mô tả). */
function sdlFields(name: string): string[] {
  const sdl = source('../../../db/metadata/actions.graphql').replace(/"""[\s\S]*?"""|"[^"\n]*"/g, '')
  const body = new RegExp(`type ${name} \\{([^}]*)\\}`).exec(sdl)?.[1]
  assert.ok(body, `thiếu type ${name}`)
  return [...body.matchAll(/^\s*(\w+)\s*(?:\([^)]*\))?\s*:/gm)].map((m) => m[1]!).sort()
}
/** Trường hỏi ngay trong khối `head { … }` của một câu GraphQL (không tính trường của khối con). */
function asked(query: string, head: string): string[] {
  const start = query.indexOf(`${head} {`)
  assert.ok(start >= 0, `câu hỏi không có ${head}`)
  let depth = 0
  let text = ''
  for (const ch of query.slice(query.indexOf('{', start))) {
    if (ch === '{') depth++
    else if (ch === '}') depth--
    else if (depth === 1) text += ch
    if (depth === 0) break
  }
  return text.trim().split(/\s+/).filter(Boolean).sort()
}

test('trạng thái phiên: đang chạy, xong, bị hủy; tên quy trình rơi về khóa', () => {
  assert.equal(rowStatus({ endedAt: null, cancelled: false }), 'in_progress')
  assert.equal(rowStatus({ endedAt: '2026-12-01T08:00:00Z', cancelled: false }), 'done')
  assert.equal(rowStatus({ endedAt: '2026-12-01T08:00:00Z', cancelled: true }), 'cancelled')
  assert.equal(processLabel({ name: 'Xử lý văn bản đến', key: 'van-ban-den' }), 'Xử lý văn bản đến')
  assert.equal(processLabel({ name: '  ', key: 'nghi-phep.don' }), 'nghi-phep.don')
  assert.equal(processLabel({ name: null, key: 'nghi-phep.don' }), 'nghi-phep.don')
})

test('trang: từ 1, không có phiên vẫn là 1 / 1', () => {
  assert.deepEqual(pageInfo(0, 0), { page: 1, pages: 1 })
  assert.deepEqual(pageInfo(0, PAGE_SIZE), { page: 1, pages: 1 })
  assert.deepEqual(pageInfo(PAGE_SIZE, PAGE_SIZE + 1), { page: 2, pages: 2 })
  assert.deepEqual(pageInfo(40, 45, 20), { page: 3, pages: 3 })
})

test('polling không tạo yêu cầu trùng khi lựa chọn hiện tại đang tải', () => {
  const slot = createRequestSlot()
  const request = slot.begin()!
  assert.equal(slot.begin(), null)
  assert.equal(request.isCurrent(), true)
  request.finish()
  assert.ok(slot.begin())
})

test('đổi A → B → A: cả phản hồi thành công lẫn lỗi của lượt A cũ đều hết hiệu lực', () => {
  const slot = createRequestSlot()
  const firstA = slot.begin()!
  const b = slot.begin(true)!
  const secondA = slot.begin(true)!
  assert.equal(firstA.isCurrent(), false)
  assert.equal(b.isCurrent(), false)
  assert.equal(secondA.isCurrent(), true)
})

test('lượt cũ xong không mở khóa polling khi lượt mới vẫn đang chờ', () => {
  const slot = createRequestSlot()
  const old = slot.begin()!
  const current = slot.begin(true)!
  old.finish()
  assert.equal(slot.begin(), null)
  assert.equal(current.isCurrent(), true)
  current.finish()
  assert.ok(slot.begin())
})

test('rời trang bỏ hiệu lực lượt đang chờ mà không giữ khóa cũ', () => {
  const slot = createRequestSlot()
  const request = slot.begin()!
  slot.invalidate()
  assert.equal(request.isCurrent(), false)
  const next = slot.begin()!
  request.finish()
  assert.equal(next.isCurrent(), true)
  assert.equal(slot.begin(), null)
})

test('hai câu GraphQL hỏi đúng trường của hợp đồng K6', () => {
  assert.deepEqual([...STATES], ['running', 'finished', 'all'])
  assert.ok(PAGE_SIZE >= 1 && PAGE_SIZE <= 100, 'limit của Action từ 1 tới 100')
  assert.match(LIST_QUERY, /processInstances\(state: \$state, offset: \$offset, limit: \$limit, key: \$key\)/)
  assert.match(DETAIL_QUERY, /processInstance\(id: \$id\)/)
  const list = 'processInstances(state: $state, offset: $offset, limit: $limit, key: $key)'
  assert.deepEqual(asked(LIST_QUERY, list), sdlFields('ProcessInstancePage'))
  assert.deepEqual(asked(LIST_QUERY, 'items'), sdlFields('ProcessInstanceRow'))
  assert.deepEqual(asked(LIST_QUERY, 'current'), sdlFields('CurrentStep'))
  assert.deepEqual(asked(DETAIL_QUERY, 'processInstance(id: $id)'), sdlFields('ProcessInstanceDetail'))
  assert.deepEqual(asked(MAPS_QUERY, 'processMaps'), sdlFields('ProcessMap'))
  assert.deepEqual(asked(DETAIL_QUERY, 'instance'), sdlFields('ProcessInstanceRow'))
  assert.deepEqual(asked(DETAIL_QUERY, 'steps'), sdlFields('ProcessStep'))
  // sơ đồ cùng kiểu DocumentProcess của trang văn bản (processDiagram.test.ts kiểm câu hỏi ở đó)
  assert.match(DETAIL_QUERY, /diagram \{ key width height nodes \{ id kind name x y w h state \} /)
  assert.match(DETAIL_QUERY, /edges \{ id name points state \} \}/)
})

test('trang /quy-trinh: chỉ lãnh đạo gọi, tự làm mới khi tab hiện, thôi khi rời trang; vẽ bằng ProcessDiagram', () => {
  const page = source('../app/pages/quy-trinh.vue')
  assert.equal(LIST_REFRESH_MS, 15_000)
  assert.equal(DETAIL_REFRESH_MS, 5_000)
  assert.match(page, /claims\.value\?\.role === 'director'/)
  assert.match(page, /onMounted\(\(\) => \{\s*if \(!allowed\.value\) return/)
  assert.match(page, /gql<[^>]+>\(LIST_QUERY, want\)/)
  assert.match(page, /gql<[^>]+>\(DETAIL_QUERY, \{ id: want \}\)/)
  assert.equal((page.match(/if \(!document\.hidden\)/g) ?? []).length, 3)
  assert.match(page, /clearInterval\(listTimer\)/)
  assert.match(page, /clearInterval\(detailTimer\)/)
  assert.match(page, /listRequest\.invalidate\(\)/)
  assert.match(page, /detailRequest\.invalidate\(\)/)
  assert.match(page, /removeEventListener\('visibilitychange', onVisible\)/)
  assert.match(page, /<ProcessDiagram v-if="detail\.diagram" :diagram="detail\.diagram"/)
  assert.doesNotMatch(page, /bpmn-js/)
  const layout = source('../app/layouts/default.vue')
  assert.match(layout,
    /if \(role === 'director' \|\| role === 'tenant_admin'\) \{\s*items\.push\(\{ to: '\/quy-trinh', label: t\('nav\.monitor'\)/)
})

test('chữ monitor.* đủ ở vi và en, cùng tham số', () => {
  const vi = load('vi')
  const en = load('en')
  const leaves = (node: Messages, prefix = ''): [string, string][] => Object.entries(node).flatMap(([k, v]) =>
    typeof v === 'string' ? [[`${prefix}${k}`, v] as [string, string]] : leaves(v, `${prefix}${k}.`))
  const params = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort()
  const viLeaves = new Map(leaves(vi.monitor as Messages))
  const enLeaves = new Map(leaves(en.monitor as Messages))
  assert.deepEqual([...enLeaves.keys()].sort(), [...viLeaves.keys()].sort())
  for (const [key, text] of viLeaves) assert.deepEqual(params(enLeaves.get(key)!), params(text), key)
  for (const s of STATES) assert.ok(viLeaves.has(`state.${s}`), s)
  assert.equal(typeof (vi.nav as Messages).monitor, 'string')
  assert.equal(typeof (en.nav as Messages).monitor, 'string')
})
