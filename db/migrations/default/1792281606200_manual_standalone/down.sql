-- Copyright 2026 Signet Team
-- SPDX-License-Identifier: Apache-2.0
do $$ begin
  if exists(select from sinh_khung.standalone) then
    raise exception 'Còn ứng dụng độc lập. Hãy sao lưu và di chuyển trước khi hạ phiên bản.';
  end if;
end $$;
create or replace function sinh_tao.phan_quyen(bang text, thanh_vien jsonb default null) returns jsonb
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

drop function sinh_tao.ung_dung_doc_lap(text);
drop function sinh_tao.tao_doc_lap(jsonb,boolean);
drop table sinh_khung.standalone;
revoke update(bang,dac_ta) on sinh_khung.tao_lan from moc_harness;
revoke create on schema sinh_tao from moc_harness;
do $$ begin
  execute format('revoke create on database %I from moc_harness',current_database());
end $$;
notify pgrst,'reload schema';
