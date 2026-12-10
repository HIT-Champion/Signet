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


// Việc duyệt dòng của ứng dụng tạo từ mô tả trong hộp việc (#664): myTasks trả link /sinh/?dong=<id>#<bảng> (trang
// /sinh mở bảng theo #). Duyệt, từ chối ngay ở hộp việc bằng completeTask (kết quả duyet | tu_choi): svc-workflow ghi
// bằng token người duyệt qua PostgREST, trigger của khung CSDL kiểm, rồi hoàn thành việc trong Flowable.

export const SINH_OUTCOMES = ['duyet', 'tu_choi'] as const

/** link của việc → bảng, số dòng; việc văn bản (không có link) hay link lạ → null. */
export function sinhTask(link: string | null | undefined): { table: string; row: string } | null {
  if (!link?.startsWith('/sinh/')) return null
  try {
    const url = new URL(link, 'http://x')
    if (url.pathname !== '/sinh/') return null
    const table = decodeURIComponent(url.hash.replace(/^#\/?/, ''))
    const row = url.searchParams.get('dong') ?? ''
    return /^[a-zA-Z_][a-zA-Z0-9_]*$/.test(table) && /^[1-9]\d*$/.test(row)
      && Number.isSafeInteger(Number(row)) ? { table, row } : null
  } catch {
    return null
  }
}

export interface SinhRequestDetails {
  title: string
  summary: string
  fields: { label: string; value: string }[]
}
interface SinhSpec {
  definitions?: Record<string, { description?: string; properties?: Record<string, { description?: string }> }>
  paths?: Record<string, { get?: { summary?: string; description?: string } }>
}

function label(note: string | undefined, fallback: string, lang: string) {
  const lines = (note ?? '').split('\nNote:')[0]!.split('\n').map((v) => v.trim()).filter(Boolean)
  return (lang === 'en' ? lines.find((v) => v.startsWith('en:'))?.slice(3).trim() : '')
    || lines.find((v) => !v.startsWith('en:')) || fallback.replaceAll('_', ' ')
}

/** Chỉ mô tả dòng đã đọc bằng quyền hiện tại; Vue hiển thị giá trị như chữ, không render HTML. */
export function sinhRequestDetails(spec: SinhSpec, table: string, row: Record<string, unknown>, lang = 'vi'): SinhRequestDetails {
  const schema = spec.definitions?.[table]
  const get = spec.paths?.[`/${table}`]?.get
  const title = label(schema?.description || get?.summary, table, lang)
  const hidden = new Set(['id', 'tenant_id', 'created_by', 'created_at'])
  const fields = Object.entries(schema?.properties ?? {}).filter(([name]) => !hidden.has(name) && name in row)
    .map(([name, prop]) => ({
      label: label(prop.description, name, lang),
      value: row[name] == null ? '—' : Array.isArray(row[name]) ? row[name].join(', ')
        : typeof row[name] === 'object' ? JSON.stringify(row[name]) : String(row[name]),
    }))
  const summary = ['phong', 'tieu_de', 'ten', 'muc_dich'].map((name) => row[name])
    .filter((v): v is string => typeof v === 'string' && !!v.trim())
    .slice(0, 2).map((v) => v.slice(0, 160)).join(' · ')
  return { title, summary, fields }
}
