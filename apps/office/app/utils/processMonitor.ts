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

// Trang Giám sát quy trình (#603): kiểu dữ liệu và câu GraphQL theo hợp đồng K6 (Action processInstances,
// processInstance trong db/metadata/actions.graphql), vài hàm thuần cho pages/quy-trinh.vue. Không dùng gì của Nuxt để
// Node chạy test được (tests/processMonitor.test.ts).

import type { DocumentProcess } from './processDiagram'

export const LIST_REFRESH_MS = 15_000
export const DETAIL_REFRESH_MS = 5_000
export const PAGE_SIZE = 20
export const STATES = ['running', 'finished', 'all'] as const
export type MonitorState = typeof STATES[number]
// loại bước có chữ riêng (monitor.kind.*); loại khác hiện nguyên tên thẻ BPMN
export const STEP_KINDS = ['startEvent', 'endEvent', 'userTask', 'serviceTask', 'boundaryEvent'] as const

export interface CurrentStep { name: string; assignee: string | null; since: string }
export interface ProcessInstanceRow {
  id: string
  key: string
  name: string | null
  version: number
  app: string | null
  startedAt: string
  endedAt: string | null
  cancelled: boolean
  startedBy: string | null
  current: CurrentStep[]
}
export interface ProcessStep {
  id: string
  kind: string
  name: string | null
  startedAt: string
  endedAt: string | null
  assignee: string | null
}
export interface ProcessInstanceDetail {
  instance: ProcessInstanceRow
  diagram: DocumentProcess | null
  steps: ProcessStep[]
}

const ROW = 'id key name version app startedAt endedAt cancelled startedBy current { name assignee since }'
export const LIST_QUERY = `query ($state: String, $offset: Int, $limit: Int, $key: String) {
  processInstances(state: $state, offset: $offset, limit: $limit, key: $key) { total items { ${ROW} } }
}`
const DIAGRAM = 'key width height nodes { id kind name x y w h state } edges { id name points state }'
/** Mỗi quy trình của đơn vị: bản mới nhất, số phiên đang chạy, sơ đồ chưa tô (Action processMaps). */
export interface ProcessMap { key: string; name: string | null; version: number; running: number;
  diagram: DocumentProcess | null }
export const MAPS_QUERY = `query { processMaps { key name version running diagram { ${DIAGRAM} } } }`
export const DETAIL_QUERY = `query ($id: String!) {
  processInstance(id: $id) {
    instance { ${ROW} }
    diagram { ${DIAGRAM} }
    steps { id kind name startedAt endedAt assignee }
  }
}`

type RowStatus = 'in_progress' | 'done' | 'cancelled'
/** Khóa status.* (StatusChip) của một phiên: đang chạy, xong bình thường hay bị hủy. */
export function rowStatus(row: Pick<ProcessInstanceRow, 'endedAt' | 'cancelled'>): RowStatus {
  if (!row.endedAt) return 'in_progress'
  return row.cancelled ? 'cancelled' : 'done'
}

/** Tên quy trình trong BPMN; BPMN không đặt tên thì khóa. */
export function processLabel(row: Pick<ProcessInstanceRow, 'name' | 'key'>): string {
  return row.name?.trim() || row.key
}

/** Trang hiện tại (từ 1) và số trang, cho dòng "Trang x / y"; không có phiên nào vẫn là trang 1 / 1. */
export function pageInfo(offset: number, total: number, size = PAGE_SIZE): { page: number; pages: number } {
  return { page: Math.floor(offset / size) + 1, pages: Math.max(1, Math.ceil(total / size)) }
}

/** Một lượt đọc hiện hành: polling không gửi trùng, lựa chọn mới thay ngay lượt đang chờ. */
export function createRequestSlot() {
  let version = 0
  let busy = false
  return {
    begin(replace = false) {
      if (busy && !replace) return null
      const mine = ++version
      busy = true
      return {
        isCurrent: () => mine === version,
        finish() { if (mine === version) busy = false },
      }
    },
    invalidate() { version++; busy = false },
  }
}
