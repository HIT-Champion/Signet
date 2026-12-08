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

-- Duyệt dòng của ứng dụng tạo từ mô tả chạy trên động cơ quy trình (#664). Trigger moc_duyet vẫn là nơi kiểm (vai của
-- bước, người tạo không tự duyệt, người duyệt không sửa ô khác, dòng đã có kết quả chỉ quản trị đơn vị sửa); thêm: mỗi
-- lần thêm dòng, quyết định một bước, xóa dòng còn chờ thì ghi một dòng vào hàng core.sinh_duyet_viec trong cùng giao
-- dịch. svc-workflow (sinh_duyet.py) đọc hàng theo thứ tự, đưa quy trình Flowable sinh-duyet theo CSDL (khởi chạy,
-- hoàn thành việc của bước vừa quyết, hủy phiên của dòng đã xóa), báo người có vai của bước đang chờ, rồi xóa dòng hàng.

-- Hàng việc cho svc-workflow. Bản chụp các cột duyệt ngay sau lần ghi: svc-workflow không đọc bảng sinh (Hasura không
-- track, PostgREST cần token người dùng). Không vai trò người dùng nào đọc được: Hasura track không cấp quyền (chỉ khóa
-- quản trị của svc-workflow); trigger ghi qua moc_harness.
create table core.sinh_duyet_viec (
  id           bigint generated always as identity primary key,
  tenant_id    uuid not null references core.tenants on delete cascade,
  bang         text not null,
  dong         bigint not null,
  su_kien      text not null check (su_kien in ('them', 'quyet', 'xoa')),
  vai          jsonb not null check (jsonb_typeof(vai) = 'array'),      -- vai của từng bước, đối số của trigger
  created_by   text,
  trang_thai   text not null,
  buoc_duyet   smallint not null,
  nguoi_duyet  text,
  y_kien_duyet text,
  created_at   timestamptz not null default now()
);
grant insert on core.sinh_duyet_viec to moc_harness;

-- Như bản của 1792281605400, thêm ghi hàng. SECURITY DEFINER (chủ moc_harness) để ghi được core.sinh_duyet_viec;
-- vai, người vẫn đọc từ claim của phiên nên luật kiểm không đổi. Hàm trigger không gọi thẳng được.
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
    insert into core.sinh_duyet_viec (tenant_id, bang, dong, su_kien, vai, created_by, trang_thai, buoc_duyet)
    values (new.tenant_id, tg_table_name, new.id, 'them', to_jsonb(tg_argv), new.created_by, 'Chờ duyệt', 1);
    return new;
  end if;
  if tg_op = 'DELETE' then
    if old.trang_thai <> 'Chờ duyệt' and vai is distinct from 'tenant_admin' then
      raise exception using errcode = '42501', message = 'duyệt: dòng đã có kết quả, chỉ quản trị đơn vị xóa được';
    end if;
    if old.trang_thai = 'Chờ duyệt' then                -- phiên quy trình còn chạy: svc-workflow hủy
      insert into core.sinh_duyet_viec (tenant_id, bang, dong, su_kien, vai, created_by, trang_thai, buoc_duyet)
      values (old.tenant_id, tg_table_name, old.id, 'xoa', to_jsonb(tg_argv), old.created_by, 'Chờ duyệt',
              old.buoc_duyet);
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
  insert into core.sinh_duyet_viec (tenant_id, bang, dong, su_kien, vai, created_by, trang_thai, buoc_duyet,
                                    nguoi_duyet, y_kien_duyet)
  values (old.tenant_id, tg_table_name, old.id, 'quyet', to_jsonb(tg_argv), old.created_by, new.trang_thai::text,
          new.buoc_duyet, new.nguoi_duyet, new.y_kien_duyet);
  return new;
end
$$;
alter function sinh_khung.duyet() owner to moc_harness;
alter function sinh_khung.duyet() security definer;

-- Dòng đang chờ từ trước bản này: đưa vào hàng để svc-workflow khởi chạy quy trình. Vai lấy từ đối số của trigger
-- moc_duyet từng bảng (tgargs: các chuỗi nối bằng byte 0)
do $moc$
declare r record;
begin
  for r in select c.relname,
                  to_jsonb(array_remove(string_to_array(encode(t.tgargs, 'escape'), '\000'), '')) as vai
             from pg_trigger t join pg_class c on c.oid = t.tgrelid join pg_namespace n on n.oid = c.relnamespace
            where n.nspname = 'sinh' and t.tgname = 'moc_duyet' and not t.tgisinternal
  loop
    execute format('insert into core.sinh_duyet_viec (tenant_id, bang, dong, su_kien, vai, created_by, trang_thai,'
                   ' buoc_duyet) select tenant_id, %L, id, %L, %L, created_by, %L, buoc_duyet from sinh.%I'
                   ' where trang_thai = %L order by id',
                   r.relname, 'them', r.vai, 'Chờ duyệt', r.relname, 'Chờ duyệt');
  end loop;
end
$moc$;
