-- Copyright 2026 Signet Team
-- SPDX-License-Identifier: Apache-2.0
-- Quyền từng ứng dụng. Bảng cũ giữ chế độ cũ cho tới khi quản trị bật tách quyền.
create table sinh_khung.app_access (
  tenant_id uuid not null references core.tenants,
  bang text not null,
  primary key (tenant_id, bang)
);
create table sinh_khung.app_member (
  tenant_id uuid not null,
  bang text not null,
  user_id text not null,
  ghi boolean not null default false,
  buoc integer[] not null default '{}',
  primary key (tenant_id, bang, user_id),
  foreign key (tenant_id, bang) references sinh_khung.app_access on delete cascade,
  foreign key (tenant_id, user_id) references core.users(tenant_id, id),
  check (buoc <@ array[1,2])
);
grant select, insert, update, delete on sinh_khung.app_access, sinh_khung.app_member to moc_harness;
create trigger app_access_audit after insert or update or delete on sinh_khung.app_access
 for each row execute function core.audit('bang');
create trigger app_member_audit after insert or update or delete on sinh_khung.app_member
 for each row execute function core.audit('bang','user_id');

create function sinh_khung.app_right(t uuid, b text, u text, r text) returns jsonb
language sql stable security definer set search_path = pg_catalog, pg_temp as $$
 select jsonb_build_object('scoped', a.tenant_id is not null,
   'read', a.tenant_id is null or r = 'tenant_admin' or m.user_id is not null,
   'write', a.tenant_id is null or r = 'tenant_admin' or coalesce(m.ghi,false),
   'steps', coalesce(to_jsonb(m.buoc), '[]'::jsonb))
 from (select 1) x left join sinh_khung.app_access a on a.tenant_id=t and a.bang=b
 left join sinh_khung.app_member m on m.tenant_id=t and m.bang=b and m.user_id=u
 and exists(select 1 from core.users z where z.id=u and z.tenant_id=t and z.enabled)
$$;
alter function sinh_khung.app_right(uuid,text,text,text) owner to moc_harness;
revoke all on function sinh_khung.app_right(uuid,text,text,text) from public;

create function sinh_khung.app_can(b text, mode text, step integer default 0) returns boolean
language plpgsql stable security definer set search_path = pg_catalog, pg_temp as $$
declare x jsonb;
begin
 x := sinh_khung.app_right(nullif(sinh_khung.claim('x-hasura-tenant-id'),'')::uuid,b,
   sinh_khung.claim('x-hasura-user-id'),sinh_khung.claim('x-hasura-default-role'));
 if mode='approve' then return not (x->>'scoped')::boolean or (x->'steps') @> to_jsonb(array[step]); end if;
 return coalesce((x->>mode)::boolean,false);
end $$;
alter function sinh_khung.app_can(text,text,integer) owner to moc_harness;
grant execute on function sinh_khung.app_can(text,text,integer) to staff,clerk,manager,director,tenant_admin;

create function sinh_tao.quyen_cua_toi() returns jsonb
language sql stable security definer set search_path = pg_catalog, pg_temp as $$
 select coalesce(jsonb_object_agg(a.bang,sinh_khung.app_right(a.tenant_id,a.bang,
   sinh_khung.claim('x-hasura-user-id'),sinh_khung.claim('x-hasura-default-role'))),'{}'::jsonb)
 from sinh_khung.app_access a where a.tenant_id=nullif(sinh_khung.claim('x-hasura-tenant-id'),'')::uuid
$$;
alter function sinh_tao.quyen_cua_toi() owner to moc_harness;
revoke all on function sinh_tao.quyen_cua_toi() from public;
grant execute on function sinh_tao.quyen_cua_toi() to staff,clerk,manager,director,tenant_admin;

create function sinh_tao.phan_quyen(bang text, thanh_vien jsonb default null) returns jsonb
language plpgsql security definer set search_path = pg_catalog, pg_temp as $$
declare t uuid := nullif(sinh_khung.claim('x-hasura-tenant-id'),'')::uuid; m jsonb; v jsonb; n integer;
begin
 if t is null or sinh_khung.claim('x-hasura-default-role') is distinct from 'tenant_admin' then
   raise exception using errcode='42501',message='Chỉ quản trị đơn vị cấp quyền ứng dụng';
 end if;
 if bang !~ '^[a-z][a-z0-9_]{0,62}$' or to_regclass(format('sinh.%I',bang)) is null then
   raise exception 'Ứng dụng không tồn tại';
 end if;
 -- Không cho quản trị đơn vị quản lý bảng do đơn vị khác tạo.
 if sinh_khung.tao_chu(bang) is distinct from t then
   raise exception using errcode='42501',message='Ứng dụng không thuộc đơn vị này';
 end if;
 select to_jsonb(array_remove(string_to_array(encode(g.tgargs,'escape'),'\000'),'')) into v
 from pg_trigger g where g.tgrelid=to_regclass(format('sinh.%I',bang)) and g.tgname='moc_duyet';
 n := coalesce(jsonb_array_length(v),0);
 if thanh_vien is not null then
   if jsonb_typeof(thanh_vien) <> 'array' or jsonb_array_length(thanh_vien)>500 then raise exception 'Danh sách không hợp lệ'; end if;
   perform pg_advisory_xact_lock(hashtextextended('app-access:'||t::text||':'||bang,0));
   insert into sinh_khung.app_access values(t,bang) on conflict do nothing;
   delete from sinh_khung.app_member a where a.tenant_id=t and a.bang=phan_quyen.bang;
   for m in select * from jsonb_array_elements(thanh_vien) loop
     if not exists(select 1 from core.users u where u.tenant_id=t and u.id=m->>'id' and u.enabled) then
       raise exception 'Tài khoản không thuộc đơn vị hoặc đã khóa';
     end if;
     if exists(select 1 from jsonb_array_elements_text(coalesce(m->'steps','[]')) s where s::integer not between 1 and n) then
       raise exception 'Bước duyệt không hợp lệ';
     end if;
     insert into sinh_khung.app_member values(t,bang,m->>'id',coalesce((m->>'write')::boolean,false),
       array(select s::integer from jsonb_array_elements_text(coalesce(m->'steps','[]')) s));
   end loop;
   -- Hàng đợi cập nhật ứng viên của cả những phiên đang chạy.
   if n>0 then
     execute format('insert into core.sinh_duyet_viec(tenant_id,bang,dong,su_kien,vai,created_by,trang_thai,buoc_duyet) '
       'select tenant_id,%L,id,''them'',%L,created_by,trang_thai,buoc_duyet from sinh.%I where tenant_id=%L and trang_thai=''Chờ duyệt''',bang,v,bang,t);
   end if;
 end if;
 return jsonb_build_object('scoped',exists(select 1 from sinh_khung.app_access a where a.tenant_id=t and a.bang=phan_quyen.bang),
   'steps',n,'members',coalesce((select jsonb_agg(jsonb_build_object('id',a.user_id,'write',a.ghi,'steps',a.buoc))
     from sinh_khung.app_member a where a.tenant_id=t and a.bang=phan_quyen.bang),'[]'::jsonb),
   'users',(select coalesce(jsonb_agg(jsonb_build_object('id',u.id,'name',u.full_name,'username',u.username)),'[]'::jsonb)
     from core.users u where u.tenant_id=t and u.enabled));
end $$;
alter function sinh_tao.phan_quyen(text,jsonb) owner to moc_harness;
revoke all on function sinh_tao.phan_quyen(text,jsonb) from public;
grant execute on function sinh_tao.phan_quyen(text,jsonb) to tenant_admin;

create function sinh_khung.app_guard() returns trigger
language plpgsql set search_path=pg_catalog,pg_temp as $$
begin
 if tg_op='UPDATE' and to_jsonb(new)->>'trang_thai' is distinct from to_jsonb(old)->>'trang_thai' then
   if not sinh_khung.app_can(tg_table_name,'approve',(to_jsonb(old)->>'buoc_duyet')::integer) then
     raise exception using errcode='42501',message='Chưa được giao duyệt bước này của ứng dụng';
   end if;
 elsif not sinh_khung.app_can(tg_table_name,'write') then
   raise exception using errcode='42501',message='Không có quyền ghi ứng dụng';
 end if;
 return case when tg_op='DELETE' then old else new end;
end $$;

-- Giữ nguyên toàn bộ khung tenant/audit, bổ sung lớp quyền ứng dụng.
alter function sinh_khung.ap_khung(oid) rename to ap_khung_base;
create function sinh_khung.ap_khung(bang oid) returns void
language plpgsql security definer set search_path=pg_catalog,pg_temp as $$
declare b text;
begin
 perform sinh_khung.ap_khung_base(bang);
 select c.relname into b from pg_class c join pg_namespace n on n.oid=c.relnamespace where c.oid=bang and n.nspname='sinh';
 if b is null then return; end if;
 if not exists(select 1 from pg_policy where polrelid=bang and polname='moc_app_read') then
   execute format('create policy moc_app_read on sinh.%I as restrictive for all using(sinh_khung.app_can(%L,''read'')) with check(sinh_khung.app_can(%L,''read''))',b,b,b);
   execute format('create trigger moc_app_guard before insert or update or delete on sinh.%I for each row execute function sinh_khung.app_guard()',b);
 end if;
end $$;
alter function sinh_khung.ap_khung(oid) owner to moc_harness;
revoke all on function sinh_khung.ap_khung(oid) from public;
grant execute on function sinh_khung.ap_khung(oid) to moc_studio;
do $$ declare r record; begin for r in select c.oid from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='sinh' and c.relkind='r' loop perform sinh_khung.ap_khung(r.oid); end loop; end $$;

-- Ứng dụng mới luôn có quyền riêng, chỉ quản trị nhìn thấy trước khi cấp thành viên.
alter function sinh_tao.tao(jsonb,text,boolean) rename to tao_base;
revoke all on function sinh_tao.tao_base(jsonb,text,boolean) from public,staff,clerk,manager,director,tenant_admin;
create function sinh_tao.tao(dac_ta jsonb,mo_ta text default '',thu boolean default true) returns json
language plpgsql security definer set search_path=pg_catalog,pg_temp as $$
declare r json;
begin
 if sinh_khung.claim('x-hasura-default-role') is distinct from 'tenant_admin' then raise exception using errcode='42501',message='Chỉ quản trị tạo ứng dụng'; end if;
 r:=sinh_tao.tao_base(dac_ta,mo_ta,thu);
 if not thu and (r->>'ok')::boolean then
   insert into sinh_khung.app_access values(nullif(sinh_khung.claim('x-hasura-tenant-id'),'')::uuid,r->>'bang') on conflict do nothing;
   delete from sinh_khung.app_member where tenant_id=nullif(sinh_khung.claim('x-hasura-tenant-id'),'')::uuid and bang=r->>'bang';
 end if;
 return r;
end $$;
alter function sinh_tao.tao(jsonb,text,boolean) owner to moc_studio;
grant select,insert on sinh_khung.app_access to moc_studio;
revoke all on function sinh_tao.tao(jsonb,text,boolean) from public;
grant execute on function sinh_tao.tao(jsonb,text,boolean) to tenant_admin;

notify pgrst,'reload schema';

grant select on core.users to moc_harness;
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
  if (not sinh_khung.app_can(tg_table_name,'approve',old.buoc_duyet)) or (not exists(select 1 from sinh_khung.app_access a where a.tenant_id=old.tenant_id and a.bang=tg_table_name) and vai is distinct from tg_argv[old.buoc_duyet - 1]) then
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

grant usage on schema sinh_tao to moc_studio,moc_harness;
grant usage on schema sinh_tao to staff,clerk,manager,director;

grant select,delete on sinh_khung.app_member to moc_studio;
