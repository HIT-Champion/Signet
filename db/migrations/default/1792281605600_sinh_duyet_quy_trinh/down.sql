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

-- Ngược của up.sql: sinh_khung.duyet() về bản của 1792281605400 (không ghi hàng, không SECURITY DEFINER), bỏ hàng.
-- Phiên Flowable đã chạy giữ nguyên trong lịch sử của Flowable.

create or replace function sinh_khung.duyet() returns trigger
language plpgsql set search_path = pg_catalog, pg_temp
as $$
declare
  vai text := sinh_khung.claim('x-hasura-default-role');
  nguoi text := sinh_khung.claim('x-hasura-user-id');
  cot_duyet text[] := array['trang_thai', 'buoc_duyet', 'y_kien_duyet', 'nguoi_duyet', 'luc_duyet'];
begin
  if tg_op = 'INSERT' then
    new.trang_thai := 'Chờ duyệt';
    new.buoc_duyet := 1;
    new.y_kien_duyet := null;
    new.nguoi_duyet := null;
    new.luc_duyet := null;
    return new;
  end if;
  if tg_op = 'DELETE' then
    if old.trang_thai <> 'Chờ duyệt' and vai is distinct from 'tenant_admin' then
      raise exception using errcode = '42501', message = 'duyệt: dòng đã có kết quả, chỉ quản trị đơn vị xóa được';
    end if;
    return old;
  end if;
  new.buoc_duyet := old.buoc_duyet;                   -- máy ghi bước, người, lúc duyệt
  new.nguoi_duyet := old.nguoi_duyet;
  new.luc_duyet := old.luc_duyet;
  if new.trang_thai is not distinct from old.trang_thai and new.y_kien_duyet is not distinct from old.y_kien_duyet then
    if old.trang_thai <> 'Chờ duyệt' and vai is distinct from 'tenant_admin' then
      raise exception using errcode = '42501', message = 'duyệt: dòng đã có kết quả, chỉ quản trị đơn vị sửa được';
    end if;
    return new;                                       -- sửa ô nghiệp vụ
  end if;
  if old.trang_thai <> 'Chờ duyệt' then
    raise exception 'duyệt: dòng đã có kết quả';
  end if;
  if new.trang_thai is null or new.trang_thai not in ('Đã duyệt', 'Từ chối') then
    raise exception 'duyệt: chọn Đã duyệt hoặc Từ chối';
  end if;
  if vai is distinct from tg_argv[old.buoc_duyet - 1] then
    raise exception using errcode = '42501',
      message = format('duyệt: bước %s do vai %s duyệt', old.buoc_duyet, tg_argv[old.buoc_duyet - 1]);
  end if;
  if nguoi is null or nguoi = old.created_by then
    raise exception using errcode = '42501', message = 'duyệt: người tạo dòng không tự duyệt';
  end if;
  if (to_jsonb(new) - cot_duyet) <> (to_jsonb(old) - cot_duyet) then
    raise exception using errcode = '42501', message = 'duyệt: người duyệt không sửa các ô khác';
  end if;
  new.nguoi_duyet := nguoi;
  new.luc_duyet := now();
  if new.trang_thai = 'Đã duyệt' and old.buoc_duyet < tg_nargs then
    new.buoc_duyet := old.buoc_duyet + 1;             -- sang bước sau, vẫn chờ
    new.trang_thai := 'Chờ duyệt';
  end if;
  return new;
end
$$;
alter function sinh_khung.duyet() security invoker;
alter function sinh_khung.duyet() owner to current_user;

drop table core.sinh_duyet_viec;
