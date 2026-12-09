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

// Ngày hạn là ngày thuần; không đổi theo múi giờ máy người dùng.
export function outgoingDueError(value: string, day: string, original = ''): '' | 'format' | 'year' | 'dueBefore' {
  if (!value) return ''
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return 'format'
  const year = Number(value.slice(0, 4))
  if (year < 1900 || year > 2099) return 'year'
  const parsed = new Date(`${value}T00:00:00Z`)
  if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== value) return 'format'
  return value < day && value !== original ? 'dueBefore' : ''
}
