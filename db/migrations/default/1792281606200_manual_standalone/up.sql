-- Copyright 2026 Signet Team
-- SPDX-License-Identifier: Apache-2.0
-- Registry riêng cho ứng dụng thủ công. Schema chứa dữ liệu không nằm trong search_path của PostgREST.
create table sinh_khung.standalone (
  code text primary key check (code ~ '^[a-z][a-z0-9]*(_[a-z0-9]+)*$' and length(code) between 2 and 30),
  tenant_id uuid not null,
  bang text not null unique check (bang = 'app__' || code),
  spec jsonb not null,
  definition json not null,
  created_at timestamptz not null default now(),
  foreign key (tenant_id, bang) references sinh_khung.app_access(tenant_id, bang)
);
grant select, insert on sinh_khung.standalone to moc_harness;
create trigger standalone_audit after insert or update or delete on sinh_khung.standalone
  for each row execute function core.audit('code');

-- Chỉ vai khung NOLOGIN tạo schema và view. Người dựng chỉ gửi đặc tả, không nhận quyền DDL.
do $$ begin
  execute format('grant create on database %I to moc_harness', current_database());
end $$;
grant create on schema sinh_tao to moc_harness;
grant update(bang,dac_ta) on sinh_khung.tao_lan to moc_harness;

create function sinh_tao.tao_doc_lap(dac_ta jsonb, thu boolean default true) returns json
language plpgsql security definer set search_path = pg_catalog, pg_temp as $$
declare
  t uuid := nullif(sinh_khung.claim('x-hasura-tenant-id'),'')::uuid;
  code text := dac_ta->>'bang';
  ns text := 'app_' || code;
  b text := 'app__' || code; -- hai dấu _ không hợp lệ với mã của phần mở rộng Office
  tmp text := 'build_' || left(replace(gen_random_uuid()::text, '-', ''), 20);
  plan json;
  form_def json;
  err jsonb;
  typ text;
  rel text;
begin
  if t is null or sinh_khung.claim('x-hasura-default-role') is distinct from 'tenant_admin' then
    raise exception using errcode='42501', message='Chỉ quản trị đơn vị tạo ứng dụng';
  end if;
  err := sinh_khung.tao_kiem_ten('bang', dac_ta->'bang', array['rpc']);
  if err <> '[]' then return json_build_object('ok',false,'loi',err); end if;
  -- Chỉ nhận hợp đồng của trình tạo thủ công. Không cho liên kết hoặc ghi báo cáo vào bảng Office.
  if jsonb_typeof(dac_ta->'cot') is distinct from 'array'
     or (dac_ta - array['phien_ban','bang','nhan','gioi_thieu','cot','duyet']) <> '{}'::jsonb
     or exists (select 1 from jsonb_array_elements(dac_ta->'cot') c
        where jsonb_typeof(c) <> 'object' or c->>'kieu' not in
          ('chu_ngan','chu_dai','so_nguyen','so_thuc','ngay','ngay_gio','dung_sai','mot_lua_chon')
          or (c - array['ten','nhan','kieu','bat_buoc','lua_chon']) <> '{}'::jsonb) then
    return json_build_object('ok',false,'loi',sinh_khung.tao_loi('cot','kieu_sai','Đặc tả thủ công không hợp lệ'));
  end if;
  perform pg_advisory_xact_lock(hashtextextended('standalone:' || code,0));
  if to_regnamespace(ns) is not null or to_regclass(format('sinh_tao.%I',b)) is not null
     or exists (select from sinh_khung.app_access a where a.bang=b)
     or to_regclass(format('sinh.%I',b)) is not null then
    return json_build_object('ok',false,'loi',sinh_khung.tao_loi('bang','bang_da_co','Mã ứng dụng đã được sử dụng'));
  end if;
  begin
    -- Tái dùng bộ sinh đã kiểm kiểu, hạn mức, audit, RLS, trình duyệt và trigger outbox.
    -- Toàn bộ DDL cùng giao dịch. Bảng dựng trung gian không bao giờ hiện ra ngoài giao dịch.
    plan := sinh_tao.tao_base(jsonb_set(dac_ta,'{bang}',to_jsonb(tmp)),dac_ta->>'gioi_thieu',false);
    if not (plan->>'ok')::boolean then return plan; end if;
    -- Giữ thứ tự cột của JSON khi đổi tên kiểu enum từ tên trung gian sang kiểu thật.
    form_def := replace((plan->'xem_truoc')::text,'sinh.'||tmp||'_',ns||'.')::json;
    execute format('create schema %I',ns);
    execute format('grant usage on schema %I to staff,clerk,manager,director,tenant_admin',ns);
    for typ in
      select pt.typname from pg_attribute a join pg_type pt on pt.oid=a.atttypid
       where a.attrelid=to_regclass(format('sinh.%I',tmp)) and pt.typtype='e'
         and pt.typnamespace='sinh'::regnamespace and starts_with(pt.typname,tmp || '_')
    loop
      execute format('alter type sinh.%I set schema %I',typ,ns);
      execute format('alter type %I.%I rename to %I',ns,typ,substr(typ,length(tmp)+2));
    end loop;
    execute format('alter table sinh.%I set schema %I',tmp,ns);
    execute format('alter table %I.%I rename to %I',ns,tmp,b);
    execute format('alter sequence %I.%I rename to %I',ns,tmp||'_id_seq',b||'_id_seq');
    rel := format('%I.%I',ns,b);
    execute format('alter table %s rename constraint %I to %I',rel,tmp||'_pkey',b||'_pkey');
    execute format('alter table %s rename constraint %I to %I',rel,tmp||'_tenant_id_id_key',b||'_tenant_id_id_key');
    execute format('alter table %s rename constraint %I to %I',rel,tmp||'_tenant_id_fkey',b||'_tenant_id_fkey');
    execute format('drop policy moc_app_read on %s',rel);
    execute format('create policy moc_app_read on %s as restrictive for all '
      'using (tenant_id=%L::uuid and sinh_khung.app_can(%L,''read'')) '
      'with check (tenant_id=%L::uuid and sinh_khung.app_can(%L,''read''))',rel,t,b,t,b);
    -- API mỗi ứng dụng dùng quyền của người gọi, giữ nguyên RLS ở bảng gốc.
    execute format('create view sinh_tao.%I with (security_invoker=true) as select * from %s',b,rel);
    execute format('grant select, insert, update, delete on sinh_tao.%I to staff,clerk,manager,director,tenant_admin',b);
    update sinh_khung.tao_lan l set bang=b,dac_ta=tao_doc_lap.dac_ta
      where l.tenant_id=t and l.bang=tmp;
    insert into sinh_khung.app_access(tenant_id,bang,parent_app) values(t,b,'standalone');
    insert into sinh_khung.standalone(code,tenant_id,bang,spec,definition)
      values(code,t,b,dac_ta,form_def);
    if thu is not false then raise sqlstate 'MOC02'; end if;
    perform pg_notify('pgrst','reload schema');
  exception when sqlstate 'MOC02' then null;
  end;
  return json_build_object('ok',true,'bang',b,'schema',ns,'duong_dan','/app/' || code,
    'thao_tac',json_build_array('Tạo schema '||ns,'Tạo bảng '||rel),
    'xem_truoc',form_def,'loi','[]'::json);
end $$;
alter function sinh_tao.tao_doc_lap(jsonb,boolean) owner to moc_harness;
revoke all on function sinh_tao.tao_doc_lap(jsonb,boolean) from public;
grant execute on function sinh_tao.tao_doc_lap(jsonb,boolean) to tenant_admin;

create function sinh_tao.ung_dung_doc_lap(ma text default null) returns json
language sql stable security definer set search_path = pg_catalog, pg_temp as $$
  select coalesce(json_agg(json_build_object(
    'code',s.code,'bang',s.bang,'title',s.spec#>>'{nhan,vi}','description',s.spec->>'gioi_thieu',
    'definition',case when ma is not null then s.definition end,
    'spec',case when ma is not null then s.spec end,
    'write',sinh_khung.app_can(s.bang,'write'),
    'steps',sinh_khung.app_right(s.tenant_id,s.bang,sinh_khung.claim('x-hasura-user-id'),
                                 sinh_khung.claim('x-hasura-default-role'))->'steps')
    order by s.created_at desc),'[]'::json)
  from sinh_khung.standalone s
  where s.tenant_id=nullif(sinh_khung.claim('x-hasura-tenant-id'),'')::uuid
    and (ma is null or s.code=ma) and sinh_khung.app_can(s.bang,'read')
$$;
alter function sinh_tao.ung_dung_doc_lap(text) owner to moc_harness;
revoke all on function sinh_tao.ung_dung_doc_lap(text) from public;
grant execute on function sinh_tao.ung_dung_doc_lap(text) to staff,clerk,manager,director,tenant_admin;

create or replace function sinh_tao.phan_quyen(bang text, thanh_vien jsonb default null) returns jsonb
language plpgsql security definer set search_path = pg_catalog, pg_temp as $$
declare t uuid := nullif(sinh_khung.claim('x-hasura-tenant-id'),'')::uuid; m jsonb; v jsonb; n integer; rel regclass;
begin
 if t is null or sinh_khung.claim('x-hasura-default-role') is distinct from 'tenant_admin' then
   raise exception using errcode='42501',message='Chỉ quản trị đơn vị cấp quyền ứng dụng';
 end if;
 if bang ~ '^app__[a-z][a-z0-9_]{1,29}$' then
   select to_regclass(format('%I.%I','app_'||s.code,s.bang)) into rel
     from sinh_khung.standalone s where s.tenant_id=t and s.bang=phan_quyen.bang;
 elsif bang ~ '^[a-z][a-z0-9_]{0,62}$' and sinh_khung.tao_chu(bang)=t then
   rel := to_regclass(format('sinh.%I',bang));
 end if;
 if rel is null then
   raise exception using errcode='42501',message='Ứng dụng không thuộc đơn vị này';
 end if;
 select to_jsonb(array_remove(string_to_array(encode(g.tgargs,'escape'),'\000'),'')) into v
 from pg_trigger g where g.tgrelid=rel and g.tgname='moc_duyet';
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
       'select tenant_id,%L,id,''them'',%L,created_by,trang_thai,buoc_duyet from %s where tenant_id=%L and trang_thai=''Chờ duyệt''',bang,v,rel,t);
   end if;
 end if;
 return jsonb_build_object('scoped',exists(select 1 from sinh_khung.app_access a where a.tenant_id=t and a.bang=phan_quyen.bang),
   'steps',n,'members',coalesce((select jsonb_agg(jsonb_build_object('id',a.user_id,'write',a.ghi,'steps',a.buoc))
     from sinh_khung.app_member a where a.tenant_id=t and a.bang=phan_quyen.bang),'[]'::jsonb),
   'users',(select coalesce(jsonb_agg(jsonb_build_object('id',u.id,'name',u.full_name,'username',u.username)),'[]'::jsonb)
     from core.users u where u.tenant_id=t and u.enabled));
end $$;

notify pgrst,'reload schema';
