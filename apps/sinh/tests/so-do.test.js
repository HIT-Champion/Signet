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

// Sơ đồ quy trình duyệt của một dòng (#664): hình học của so-do.js trên dữ liệu như svc-workflow trả.
import assert from 'node:assert/strict'
import { test } from 'node:test'

import { diagramView, wrap } from '../public/so-do.js'
import { yeuCauSoDo } from '../public/rest.js'

const SO_DO = {
  key: 'sinh-don_thu', width: 700, height: 260,
  nodes: [
    { id: 'batDau', kind: 'startEvent', name: 'Gửi', x: 40, y: 82, w: 36, h: 36, state: 'done' },
    { id: 'buoc1', kind: 'userTask', name: 'Trưởng bộ môn duyệt', x: 120, y: 60, w: 120, h: 80, state: 'done' },
    { id: 'kq1', kind: 'exclusiveGateway', name: null, x: 290, y: 75, w: 50, h: 50, state: 'done' },
    { id: 'khongDuyet1', kind: 'endEvent', name: 'Không duyệt', x: 297, y: 200, w: 36, h: 36, state: 'done' },
    { id: 'buoc2', kind: 'userTask', name: 'Trưởng khoa duyệt', x: 410, y: 60, w: 120, h: 80, state: '' },
    { id: 'daDuyet', kind: 'endEvent', name: 'Đã duyệt', x: 700, y: 82, w: 36, h: 36, state: '' },
    { id: 'hong', kind: 'userTask', name: 'thiếu tọa độ', x: 1, y: 1, w: 0, h: 10, state: '' },
  ],
  edges: [
    { id: 'vao1', name: null, points: [76, 100, 120, 100], state: 'done' },
    { id: 'tuChoi1', name: 'Từ chối', points: [315, 125, 315, 200], state: 'done' },
    { id: 'dongY1', name: 'Đồng ý', points: [340, 100, 410, 100], state: 'weird' },
    { id: 'le', name: 'x', points: [1, 2, 3], state: '' },
  ],
}

test('hình theo loại, trạng thái lạ thành chưa tới, hình và đường hỏng bị bỏ', () => {
  const v = diagramView(SO_DO)
  assert.deepEqual(v.shapes.map((s) => [s.id, s.shape, s.state]), [
    ['batDau', 'circle', 'done'], ['buoc1', 'rect', 'done'], ['kq1', 'diamond', 'done'],
    ['khongDuyet1', 'circle', 'done'], ['buoc2', 'rect', ''], ['daDuyet', 'circle', '']])
  assert.deepEqual(v.edges.map((e) => [e.id, e.state]), [['vao1', 'done'], ['tuChoi1', 'done'], ['dongY1', '']])
  assert.equal(v.shapes.find((s) => s.id === 'kq1').mark.startsWith('M '), true)
  assert.equal(v.shapes.find((s) => s.id === 'daDuyet').ring, 'thick')
})

test('nhãn nhánh: đoạn dọc chữ bên phải, đoạn ngang chữ dưới đường', () => {
  const v = diagramView(SO_DO)
  const tuChoi = v.edges.find((e) => e.id === 'tuChoi1').label
  assert.equal(tuChoi.anchor, 'start')
  assert.equal(tuChoi.x, 321)
  const dongY = v.edges.find((e) => e.id === 'dongY1').label
  assert.deepEqual([dongY.anchor, dongY.x, dongY.lines], ['middle', 375, ['Đồng ý']])
  assert.equal(v.edges.find((e) => e.id === 'vao1').d, 'M 76 100 L 120 100')
})

test('các bước dạng chữ: việc luôn có, kết thúc chỉ khi đã tới, theo x', () => {
  assert.deepEqual(diagramView(SO_DO).steps, [
    { id: 'buoc1', name: 'Trưởng bộ môn duyệt', state: 'done' },
    { id: 'khongDuyet1', name: 'Không duyệt', state: 'done' },
    { id: 'buoc2', name: 'Trưởng khoa duyệt', state: '' }])
  const v = diagramView({ nodes: [], edges: [] })
  assert.deepEqual([v.shapes, v.steps, v.width], [[], [], 20])
})

test('tên dài xuống dòng theo từ, quá số dòng thì cắt', () => {
  assert.deepEqual(wrap('Trưởng bộ môn duyệt', 108), ['Trưởng bộ môn', 'duyệt'])
  assert.equal(wrap('a b c d e f g h i j k l m n o p', 30, 2).at(-1).endsWith('…'), true)
})

test('đường của sơ đồ mã hóa bảng và id', () => {
  const [url, init] = yeuCauSoDo('tok', 'đơn thử', 12)
  assert.equal(url, '/api/workflow/sinh/so-do/%C4%91%C6%A1n%20th%E1%BB%AD/12')
  assert.deepEqual([init.method, init.headers.Authorization, init.cache], ['GET', 'Bearer tok', 'no-store'])
})
