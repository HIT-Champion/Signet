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

alter table core.apps drop constraint apps_schema_name_check,
  add constraint apps_schema_name_check check (schema_name ~ '^[a-z][a-z0-9_]*$' and char_length(schema_name) <= 50
                                               and schema_name not in ('core', 'office', 'personal', 'public',
                                                                       'moc_app', 'sinh', 'sinh_khung'));
drop schema sinh_tao cascade;
drop function sinh_khung.tao_chu_thich(jsonb, jsonb), sinh_khung.tao_kiem_ten(text, jsonb, text[]),
  sinh_khung.tao_kiem_chu(text, jsonb, integer, integer, boolean), sinh_khung.tao_loi(text, text, text);
drop table sinh_khung.tao_lan, sinh_khung.tao_cai_dat;
