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
  const url = new URL(link, 'http://x')
  const table = decodeURIComponent(url.hash.slice(1))
  return table ? { table, row: url.searchParams.get('dong') ?? '' } : null
}
