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

// Cảnh báo vận hành (F3.13, #660), trang /canh-bao của quản trị đơn vị: kiểu dữ liệu của Action alertMutes
// (svc-workflow, alerts.py) và luật của form tắt tạm theo đơn vị — cùng luật svc-workflow kiểm lại ở biên (parse_mute).
// Tệp không dùng gì của Nuxt để Node chạy test được (tests/alerts.test.ts).

export interface DirectoryUser { id: string, full_name: string, username: string, role: string }
export interface AlertMute {
  alertname: string
  ends_at: string
  reason: string
  created_by: string
  created_at: string
}
export interface AlertMutes { mutes: AlertMute[], alerts: { alertname: string, summary: string }[] }

export const MAX_REASON = 300
// cảnh báo về chính đường gửi: svc-workflow và CHECK của core.alert_mutes đều từ chối tắt
export const UNMUTABLE = ['AlertDeliveryFailing', 'AlertmanagerDown']
// số giờ chọn được khi tắt tạm: tối đa 7 ngày (svc-workflow từ chối quá 168 giờ). Không đặt `export const` ngay sau
// dòng mảng này: bộ quét export của Nuxt (mlly) đọc lố, tên sau không được tự import (tests/autoImports.test.ts)
export const MUTE_HOURS = [1, 4, 24, 72, 168]
const ALERTNAME = /^[A-Za-z_][A-Za-z0-9_]{0,99}$/

/** Người trong danh bạ chưa được chọn nhận cảnh báo, xếp theo tên. */
export function candidates(users: DirectoryUser[], chosen: string[]): DirectoryUser[] {
  const taken = new Set(chosen)
  return users.filter((u) => !taken.has(u.id))
    .sort((a, b) => (a.full_name || a.username).localeCompare(b.full_name || b.username, 'vi'))
}

/** Form tắt tạm chưa gửi được vì đâu (khóa trong opsAlerts.problem), hoặc null khi gửi được. */
export function muteProblem(alertname: string, hours: number, reason: string): string | null {
  if (!ALERTNAME.test(alertname.trim())) return 'alertname'
  if (UNMUTABLE.includes(alertname.trim())) return 'unmutable'
  if (!MUTE_HOURS.includes(hours)) return 'hours'
  const text = reason.trim().replace(/\s+/g, ' ')
  if (!text || text.length > MAX_REASON) return 'reason'
  return null
}
