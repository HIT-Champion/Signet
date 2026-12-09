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

interface FileRow { role: string; version?: number; file: { id: string } | null }
interface SourceEvent { kind: string; data?: Record<string, unknown> | null }

export function outgoingPrimary<T extends FileRow>(files: readonly T[]): T | null {
  const main = files.filter((f) => f.role === 'main' && f.file)
  return main.length === 1 ? main[0]! : null
}

export function outgoingHistory<T extends FileRow>(files: readonly T[], events: readonly SourceEvent[]): T[] {
  const kinds = new Set(['office.document.submitted', 'office.document.resubmitted',
    'office.document.reviewed', 'office.document.approved'])
  const submitted = new Set(events.filter((e) => kinds.has(e.kind)).flatMap((e) => {
    const main = e.data?.main
    if (!main || typeof main !== 'object' || !('file_id' in main) || typeof main.file_id !== 'string') return []
    return [main.file_id]
  }))
  return files.filter((f) => f.role === 'draft' && f.file && submitted.has(f.file.id))
    .sort((a, b) => (b.version ?? 0) - (a.version ?? 0))
}
