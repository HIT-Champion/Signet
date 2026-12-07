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

-- Mô hình AI của đơn vị (#658): quản trị đơn vị đặt API chuẩn OpenAI cho đơn vị mình (svc-files, unit_ai.py). Chỉ
-- svc-files đọc, ghi bằng khóa quản trị Hasura: không vai trò người dùng nào có quyền trên bảng (metadata không cấp).
-- Khóa API không bao giờ ở dạng rõ: key_sealed là AES-256-GCM với khóa dữ liệu do két cấp (key_wrapped, vault:v1:…),
-- AAD gắn tenant_id như tệp mã hóa, nên chép bản mã sang đơn vị khác cũng không mở được.

create table core.tenant_ai (
  tenant_id   uuid primary key references core.tenants on delete cascade,
  endpoint    text not null check (endpoint ~ '^https://[^\s/?#@]+(/[^\s?#]*)?$' and char_length(endpoint) <= 500),
  model       text not null check (char_length(model) between 1 and 200),
  key_wrapped text,
  key_sealed  text,
  updated_by  text not null,
  updated_at  timestamptz not null default now(),
  constraint tenant_ai_key_pair check ((key_wrapped is null) = (key_sealed is null))
);

comment on table core.tenant_ai is 'Mô hình AI riêng của đơn vị (#658); khóa API chỉ ở dạng mã hóa';
