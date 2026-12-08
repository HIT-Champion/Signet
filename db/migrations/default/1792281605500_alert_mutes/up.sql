-- Copyright 2026 Signet Team
--
-- Licensed under the Apache License, Version 2.0 (the "License");
-- you may not use this file except in compliance with the License.
-- You may obtain a copy of the License at
--
--     http://www.apache.org/licenses/LICENSE-2.0
--
-- Unless required by applicable law or agreed to in writing, software
-- distributed under the License is distributed on an "AS IS" BASIS,
-- WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
-- See the License for the specific language governing permissions and
-- limitations under the License.
--
-- SPDX-License-Identifier: Apache-2.0

-- Tắt tạm cảnh báo vận hành theo đơn vị (F3.13, #660). Quản trị đơn vị tắt một cảnh báo (tên luật trong
-- platform/monitoring/canh-bao.yml) cho riêng đơn vị mình 1–168 giờ: svc-workflow bỏ đơn vị đó khi gửi ops.alert,
-- đơn vị khác và người vận hành vẫn nhận, Alertmanager không bị đụng. Mỗi đơn vị một dòng cho mỗi cảnh báo, tắt lại
-- thì ghi đè. Hai cảnh báo về chính đường gửi (AlertDeliveryFailing, AlertmanagerDown) không tắt được. Chỉ
-- svc-workflow (vai trò service, Action alertMutes, muteAlert, unmuteAlert) đọc, ghi bảng; nó ghi sổ kiểm toán
-- `alert.muted`, `alert.unmuted` (entity core.alert_mutes) trong cùng giao dịch với dòng.
--
-- Bản trước (migration 1792281605000) cho quản trị đơn vị tạo lệnh tắt trong Alertmanager, có hiệu lực với cả bản cài;
-- nay bỏ. Dòng sổ cũ `alert.silenced`, `alert.unsilenced` vẫn hiện như trước. Màn Sổ kiểm toán hiện tên cảnh báo, số
-- giờ, giờ hết của hai dòng mới; lý do (`reason`) chỉ có tên khóa như mọi chữ tự do.

create table core.alert_mutes (
  tenant_id  uuid not null references core.tenants on delete cascade,
  alertname  text not null,
  ends_at    timestamptz not null,
  reason     text not null,
  created_by text not null,
  created_at timestamptz not null default now(),
  primary key (tenant_id, alertname),
  constraint alert_mutes_alertname check (alertname ~ '^[A-Za-z_][A-Za-z0-9_]{0,99}$'
    and alertname not in ('AlertDeliveryFailing', 'AlertmanagerDown')),
  constraint alert_mutes_reason check (length(reason) between 1 and 300),
  constraint alert_mutes_hours check (ends_at > created_at and ends_at <= created_at + interval '168 hours')
);

comment on table core.alert_mutes is 'Cảnh báo vận hành một đơn vị tắt tạm cho riêng mình: svc-workflow không gửi '
  'ops.alert của cảnh báo đó tới đơn vị tới ends_at';

create or replace function core.audit_overview(r core.audit_log) returns jsonb
language sql stable
as $$
  select case when jsonb_typeof(r.diff) <> 'object' then '{}'::jsonb else (
    select coalesce(jsonb_object_agg(k, case when k = any (array[
             'status', 'urgency', 'direction', 'register_number', 'registered_at', 'due_on', 'issued_on',
             'restricted', 'is_public', 'role', 'enabled', 'department_id', 'user_id', 'signer_id',
             'document_id', 'file_id', 'year', 'entries', 'masked',
             'to_tenant_id', 'incoming_document_id', 'source_id', 'attempts', 'delivered_at'
           ]) or (r.action = 'file.rejected' and k in ('signature', 'size_bytes'))
              or (r.entity in ('office.case_files', 'office.case_file_documents')
                  and k in ('code', 'closed_on', 'retention_years', 'archived_at', 'archive_sha256', 'case_file_id'))
              or (r.action = 'case_file.archived' and k in ('code', 'archive_sha256', 'documents', 'files'))
              or (r.action = 'case_file.read' and k in ('code', 'archive_sha256'))
              or (r.action = 'intake.suggested'
                  and k in ('method', 'pages', 'found', 'summary_source', 'model', 'duration_ms', 'reason'))
              or (r.action = 'assistant.answered'
                  and k in ('ask_id', 'mode', 'answer_source', 'hits', 'cited', 'semantic', 'model', 'embed_model',
                            'duration_ms', 'warnings', 'route', 'route_reason', 'followup', 'model_where'))
              or (r.action = 'assignment.suggested'
                  and k in ('outcome', 'outcome_reason', 'due_days', 'confidence', 'evidence', 'candidates', 'semantic',
                            'duration_ms'))
              or (r.action in ('import.created', 'import.finished')
                  and k in ('kind', 'format', 'register', 'total', 'ok', 'duplicate', 'failed'))
              or (r.action in ('alert.silenced', 'alert.unsilenced', 'alert.muted', 'alert.unmuted')
                  and k in ('alertname', 'hours', 'ends_at'))
           then r.diff -> k end), '{}'::jsonb)
      from jsonb_object_keys(r.diff) as k
  ) end
$$;
