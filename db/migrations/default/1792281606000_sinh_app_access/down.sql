-- Copyright 2026 Signet Team
-- SPDX-License-Identifier: Apache-2.0
-- Quay lại quyền vai trò chung cần quyết định rõ của người vận hành.
do $$ declare r record; begin
 for r in select c.oid,c.relname from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='sinh' and c.relkind='r' loop
  execute format('drop trigger if exists moc_app_guard on sinh.%I',r.relname);
  execute format('drop policy if exists moc_app_read on sinh.%I',r.relname);
 end loop;
end $$;
drop function sinh_khung.app_guard();
drop function sinh_khung.ap_khung(oid);
alter function sinh_khung.ap_khung_base(oid) rename to ap_khung;
drop function sinh_tao.tao(jsonb,text,boolean);
alter function sinh_tao.tao_base(jsonb,text,boolean) rename to tao;
grant execute on function sinh_tao.tao(jsonb,text,boolean) to tenant_admin;
drop function sinh_tao.phan_quyen(text,jsonb),sinh_tao.quyen_cua_toi();
drop function sinh_khung.app_can(text,text,integer),sinh_khung.app_right(uuid,text,text,text);
drop table sinh_khung.app_member,sinh_khung.app_access;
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

notify pgrst,'reload schema';
