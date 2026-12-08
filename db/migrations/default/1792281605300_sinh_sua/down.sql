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

-- Ngược của up.sql: bỏ sua, xoa, dac_ta; hạn mức tạo và chủ bảng về bản của 1792281605200_sinh_luat_cot. Dòng sổ sua,
-- xoa giữ lại (không còn cột loai).

drop function sinh_tao.xoa(text, text), sinh_tao.sua(text, jsonb, text, boolean), sinh_tao.dac_ta(text),
  sinh_khung.tao_chay(text[], boolean);

create or replace function sinh_khung.tao_chu(bang text) returns uuid
language sql stable set search_path = pg_catalog, pg_temp
as $$
  select t.tenant_id from sinh_khung.tao_lan t
   where t.bang = $1 and to_regclass('sinh.' || quote_ident($1)) is not null
   order by t.id desc limit 1
$$;

create or replace function sinh_khung.tao_dem(don_vi uuid) returns bigint
language sql stable set search_path = pg_catalog, pg_temp
as $$ select count(*) from sinh_khung.tao_lan where tenant_id = $1 and luc > now() - interval '24 hours' $$;

alter table sinh_khung.tao_lan drop column loai;
