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

// Sơ đồ quy trình duyệt của một dòng (#664): GET /api/workflow/sinh/so-do/<bảng>/<id> trả bố cục BPMN DI của quy trình
// riêng của bảng kèm trạng thái từng hình, từng đường. Hình học chép từ Văn phòng (apps/office/app/utils/
// processDiagram.ts, components/ProcessDiagram.vue) cho cùng một cách vẽ; trang này không có bước dựng nên viết lại
// bằng JS thuần, SVG dựng bằng createElementNS, mọi chữ qua textContent (tên bước do người tạo ứng dụng viết).

export const FONT = 12
const CHAR_W = 6.4
export const LINE_H = 15
const NEAR_LABEL = 120
const STEP_KINDS = new Set(['userTask', 'serviceTask', 'endEvent', 'boundaryEvent'])
const SVG = 'http://www.w3.org/2000/svg'

const num = (v) => typeof v === 'number' && Number.isFinite(v)
const stateOf = (s) => (s === 'done' || s === 'active' ? s : '')
const r1 = (v) => Math.round(v * 10) / 10

/** Cắt tên theo từ cho vừa bề rộng (px), tối đa maxLines dòng, dòng cuối thừa thì cắt và thêm "…". */
export function wrap(text, width, maxLines = 3) {
  const per = Math.max(4, Math.floor(width / CHAR_W))
  const lines = []
  for (const word of text.split(/\s+/).filter(Boolean)) {
    const last = lines.length ? lines[lines.length - 1] : null
    if (last !== null && last.length + 1 + word.length <= per) lines[lines.length - 1] = `${last} ${word}`
    else lines.push(word)
  }
  if (lines.length <= maxLines) return lines
  const kept = lines.slice(0, maxLines)
  kept[maxLines - 1] = `${kept[maxLines - 1].slice(0, per - 1)}…`
  return kept
}

// nhãn giữa việc, dưới event, trên gateway (trừ khi đỉnh trên có đường chạm vào)
function labelFor(n, name, topUsed) {
  const x = r1(n.x + n.w / 2)
  if (!n.kind.endsWith('Event') && !n.kind.endsWith('Gateway')) {
    const lines = wrap(name, n.w - 12, Math.max(1, Math.floor((n.h - 8) / LINE_H)))
    return { x, y: r1(n.y + n.h / 2 - ((lines.length - 1) * LINE_H) / 2 + FONT / 3), anchor: 'middle', lines }
  }
  if (n.kind.endsWith('Gateway')) {
    const lines = name && !topUsed ? wrap(name, NEAR_LABEL, 2) : []
    return { x, y: r1(n.y - 6 - (lines.length - 1) * LINE_H), anchor: 'middle', lines }
  }
  const lines = name && n.kind !== 'boundaryEvent' ? wrap(name, NEAR_LABEL, 2) : []
  return { x, y: r1(n.y + n.h + FONT + 4), anchor: 'middle', lines }
}

function shapeOf(n, topUsed) {
  const name = (n.name ?? '').trim()
  const base = { id: n.id, kind: n.kind, name: name || n.id, state: stateOf(n.state) }
  const cx = r1(n.x + n.w / 2)
  const cy = r1(n.y + n.h / 2)
  if (n.kind.endsWith('Event')) {
    const ring = n.kind === 'endEvent' ? 'thick' : n.kind === 'startEvent' ? 'thin' : 'double'
    return { ...base, shape: 'circle', cx, cy, r: r1(Math.min(n.w, n.h) / 2), ring, label: labelFor(n, name, false) }
  }
  if (n.kind.endsWith('Gateway')) {
    const points = [[cx, n.y], [n.x + n.w, cy], [cx, n.y + n.h], [n.x, cy]].map((p) => p.map(r1).join(',')).join(' ')
    // X: rẽ một nhánh (exclusive), +: chạy song song (parallel)
    const k = Math.min(n.w, n.h) / 5
    const [a, b, c, e] = [r1(cx - k), r1(cx + k), r1(cy - k), r1(cy + k)]
    const [a2, b2, c2, e2] = [r1(cx - 1.4 * k), r1(cx + 1.4 * k), r1(cy - 1.4 * k), r1(cy + 1.4 * k)]
    const mark = n.kind === 'exclusiveGateway' ? `M ${a} ${c} L ${b} ${e} M ${b} ${c} L ${a} ${e}`
      : n.kind === 'parallelGateway' ? `M ${cx} ${c2} L ${cx} ${e2} M ${a2} ${cy} L ${b2} ${cy}` : ''
    return { ...base, shape: 'diamond', cx, cy, points, mark, label: labelFor(n, name, topUsed) }
  }
  return { ...base, shape: 'rect', x: n.x, y: n.y, w: n.w, h: n.h, label: labelFor(n, base.name, false) }
}

// tên nhánh ("Đồng ý", "Từ chối") ở đoạn dài nhất: đoạn ngang thì chữ dưới đường, đoạn dọc thì chữ bên phải
function edgeLabel(p, name) {
  const len = (i) => Math.hypot(p[i + 2] - p[i], p[i + 3] - p[i + 1])
  let best = 0
  for (let i = 2; i + 3 < p.length; i += 2) if (len(i) > len(best)) best = i
  const [x1, y1, x2, y2] = p.slice(best, best + 4)
  if (Math.abs(x2 - x1) >= Math.abs(y2 - y1)) {
    const lines = wrap(name, Math.max(72, Math.abs(x2 - x1) - 8), 3)
    return { x: r1((x1 + x2) / 2), y: r1(Math.max(y1, y2) + FONT + 3), anchor: 'middle', lines }
  }
  const lines = wrap(name, NEAR_LABEL, 3)
  return { x: r1(x1 + 6), y: r1((y1 + y2) / 2 - ((lines.length - 1) * LINE_H) / 2 + FONT / 3), anchor: 'start', lines }
}

function edgeOf(e) {
  const p = e.points
  const d = Array.from({ length: p.length / 2 }, (_, i) => `${i ? 'L' : 'M'} ${p[2 * i]} ${p[2 * i + 1]}`).join(' ')
  const name = (e.name ?? '').trim()
  return { id: e.id, d, state: stateOf(e.state), label: name ? edgeLabel(p, name) : null }
}

/** Dữ liệu sơ đồ → hình để vẽ (như diagramView của Văn phòng): event tròn, gateway thoi, việc chữ nhật bo góc, đường
 *  "M x y L …"; steps: các bước dạng chữ cho trình đọc màn hình. Hình, đường thiếu tọa độ thì bỏ. */
export function diagramView(d) {
  const nodes = (d?.nodes ?? []).filter((n) => [n.x, n.y, n.w, n.h].every(num) && n.w > 0 && n.h > 0
    && typeof n.kind === 'string')
  const edges = (d?.edges ?? []).filter((e) => Array.isArray(e.points) && e.points.length >= 4
    && e.points.length % 2 === 0 && e.points.every(num))
  const ends = edges.flatMap((e) => [e.points.slice(0, 2), e.points.slice(-2)])
  const topUsed = (n) => ends.some(([x, y]) => Math.abs(x - n.x - n.w / 2) <= 1.5 && Math.abs(y - n.y) <= 1.5)
  const shapes = nodes.map((n) => shapeOf(n, n.kind.endsWith('Gateway') && topUsed(n)))
  const width = num(d?.width) && d.width > 0 ? d.width : Math.max(0, ...nodes.map((n) => n.x + n.w)) + 20
  const bottom = Math.max(0, ...shapes.map((s) => s.label.y + (s.label.lines.length - 1) * LINE_H + 5))
  const height = Math.max(num(d?.height) && d.height > 0 ? d.height : Math.max(0, ...nodes.map((n) => n.y + n.h)) + 20,
    Math.ceil(bottom))
  const steps = nodes
    .map((n, i) => ({ n, s: shapes[i] }))
    .filter(({ s }) => STEP_KINDS.has(s.kind) && (s.state !== '' || s.kind === 'userTask'))
    .sort((a, b) => (a.n.x - b.n.x) || (a.n.y - b.n.y))
    .map(({ s }) => ({ id: s.id, name: s.name, state: s.state }))
  return { viewBox: `0 0 ${width} ${height}`, width, height, shapes, edges: edges.map(edgeOf), steps }
}

const STATE_KEY = { done: 'done', active: 'active', '': 'todo' }
const STROKE = { done: 2, active: 3.5, '': 1.25 }
let soDoThu = 0                       // id mũi tên riêng cho mỗi sơ đồ: nhiều dòng mở cùng lúc

function svg(tag, attrs = {}) {
  const el = document.createElementNS(SVG, tag)
  for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) el.setAttribute(k, String(v))
  return el
}

function chu(label, cls, size = FONT) {
  const text = svg('text', { x: label.x, y: label.y, 'text-anchor': label.anchor, 'font-size': size, class: cls })
  label.lines.forEach((line, i) => {
    const span = svg('tspan', { x: label.x, dy: i ? LINE_H : 0 })
    span.textContent = line
    text.append(span)
  })
  return text
}

/** Khối sơ đồ: vùng cuộn ngang (nhận tiêu điểm để cuộn bằng phím) chứa <svg role="img">, chú giải ba trạng thái và
 *  danh sách bước dạng chữ. ``t`` là hàm dịch của trang. */
export function veSoDo(d, t) {
  const view = diagramView(d)
  const id = `so-do-${++soDoThu}`
  // khóa viết đủ (không ghép chuỗi) để tests/i18n.test.js thấy khóa nào được dùng
  const stateText = (s) => (s === 'done' ? t('diagram.done') : s === 'active' ? t('diagram.active') : t('diagram.todo'))
  const box = document.createElement('div')
  box.className = 'so-do'
  const cuon = document.createElement('div')
  cuon.className = 'so-do-cuon'
  cuon.tabIndex = 0
  cuon.setAttribute('role', 'region')
  cuon.setAttribute('aria-label', t('diagram.label'))
  const root = svg('svg', { viewBox: view.viewBox, width: view.width, height: view.height, role: 'img',
    'aria-label': t('diagram.label') })
  const defs = svg('defs')
  for (const [suffix, cls] of [['', 'so-do-mui'], ['-xong', 'so-do-mui xong']]) {
    const m = svg('marker', { id: `${id}-mui${suffix}`, viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 7,
      markerHeight: 7, orient: 'auto-start-reverse' })
    m.append(svg('path', { d: 'M0 0 10 5 0 10Z', class: cls }))
    defs.append(m)
  }
  root.append(defs)
  for (const e of view.edges) {
    const g = svg('g', { 'data-id': e.id, 'data-state': e.state })
    const xong = e.state === 'done'
    g.append(svg('path', { d: e.d, fill: 'none', 'stroke-linejoin': 'round', 'stroke-width': xong ? 2 : 1.25,
      class: xong ? 'so-do-duong xong' : 'so-do-duong', 'marker-end': `url(#${id}-mui${xong ? '-xong' : ''})` }))
    if (e.label) g.append(chu(e.label, 'so-do-nhanh', FONT - 1))
    root.append(g)
  }
  for (const s of view.shapes) {
    const g = svg('g', { 'data-id': s.id, 'data-state': s.state, 'data-kind': s.kind })
    const title = svg('title')
    title.textContent = `${s.name} — ${stateText(s.state)}`
    g.append(title)
    const cls = `so-do-hinh ${STATE_KEY[s.state]}`
    const dash = s.state ? undefined : '5 4'
    if (s.shape === 'rect') {
      g.append(svg('rect', { x: s.x, y: s.y, width: s.w, height: s.h, rx: 10, class: cls,
        'stroke-width': STROKE[s.state], 'stroke-dasharray': dash }))
    } else if (s.shape === 'circle') {
      g.append(svg('circle', { cx: s.cx, cy: s.cy, r: s.r, class: cls, 'stroke-dasharray': dash,
        'stroke-width': STROKE[s.state] + (s.ring === 'thick' ? 1.5 : 0) }))
      if (s.ring === 'double') {
        g.append(svg('circle', { cx: s.cx, cy: s.cy, r: s.r - 4, class: cls, 'stroke-width': 1.25 }))
      }
    } else {
      g.append(svg('polygon', { points: s.points, class: cls, 'stroke-width': STROKE[s.state],
        'stroke-dasharray': dash }))
      if (s.mark) g.append(svg('path', { d: s.mark, fill: 'none', class: 'so-do-dau', 'stroke-width': 2.5,
        'stroke-linecap': 'round' }))
    }
    if (s.label.lines.length) g.append(chu(s.label, `so-do-chu ${STATE_KEY[s.state]}`))
    root.append(g)
  }
  cuon.append(root)
  const chuGiai = document.createElement('ul')
  chuGiai.className = 'so-do-chu-giai'
  for (const s of ['done', 'active', '']) {
    const li = document.createElement('li')
    const mau = svg('svg', { viewBox: '0 0 24 16', width: 24, height: 16, 'aria-hidden': 'true' })
    mau.append(svg('rect', { x: 2, y: 2, width: 20, height: 12, rx: 4, class: `so-do-hinh ${STATE_KEY[s]}`,
      'stroke-width': Math.min(STROKE[s], 2.5), 'stroke-dasharray': s ? undefined : '3 2' }))
    li.append(mau, document.createTextNode(stateText(s)))
    chuGiai.append(li)
  }
  const buoc = document.createElement('ol')
  buoc.className = 'so-do-buoc'
  buoc.setAttribute('aria-label', t('diagram.steps'))
  for (const s of view.steps) {
    const li = document.createElement('li')
    li.dataset.state = s.state
    li.textContent = `${s.name} — ${stateText(s.state)}`
    buoc.append(li)
  }
  box.append(cuon, chuGiai, buoc)
  return box
}
