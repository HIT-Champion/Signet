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

-- Duyệt một hoặc hai bước cho ứng dụng tạo từ mô tả (#664). Duyệt nằm trong khung sinh (cột + trigger), không qua
-- Flowable: bảng sinh đi qua PostgREST và RLS, không qua động cơ quy trình; Flowable vẫn dành cho ứng dụng cài bằng
-- `moc app`. Đặc tả thêm khóa "duyet": {"buoc": [{"vai", "nhan"}]}; tao (và sua khi bảng chưa có dòng) thêm cột
-- trang_thai, buoc_duyet, y_kien_duyet, nguoi_duyet, luc_duyet (tên dành riêng của cột người dùng), trigger moc_duyet
-- và dòng "duyet: {json}" trong chú thích bảng cho /sinh.
--
-- Chưa có thông báo: khung không có đường an toàn nào tới bảng thông báo của lõi (moc_harness chỉ được ghi sổ kiểm
-- toán), nên người duyệt tự lọc dòng Chờ duyệt.

-- Trigger khung. Đối số là vai của từng bước. Vai, người đọc từ claim như cot_chuan đọc đơn vị, người
-- (x-hasura-default-role là vai PostgREST đổi sang). Không SECURITY DEFINER: chỉ đọc claim và sửa NEW, không cần quyền
-- gì thêm. Phiên không có claim (Studio, superuser) cũng theo đúng luật này.
create function sinh_khung.duyet() returns trigger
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

-- Kiểm, dựng mục duyet của đặc tả (dùng chung cho tao, sua). Trả {loi} hay {loi: [], dong (dòng chú thích bảng), lenh,
-- thao_tac, cot: [[tên, JSON Schema], …]}. Kiểu sinh.<bang>_trang_thai đã có hay chưa thì nơi gọi kiểm
create function sinh_khung.tao_duyet(bang text, duyet jsonb) returns jsonb
language plpgsql stable set search_path = pg_catalog, pg_temp
as $$
declare
  loi jsonb := '[]';
  b jsonb := duyet -> 'buoc';
  d text;
  i integer;
  vai text[] := '{}';
  t text := bang || '_trang_thai';
  cot jsonb;
begin
  if jsonb_typeof(b) is distinct from 'array' or jsonb_array_length(b) not between 1 and 2 then
    return jsonb_build_object('loi', sinh_khung.tao_loi('duyet.buoc', 'thieu', 'Cần 1 hoặc 2 bước duyệt'));
  end if;
  for i in 0 .. jsonb_array_length(b) - 1 loop
    d := format('duyet.buoc[%s]', i);
    if coalesce(b -> i ->> 'vai', '') not in ('manager', 'director', 'tenant_admin') then
      loi := loi || sinh_khung.tao_loi(d || '.vai', 'kieu_sai', 'Vai duyệt là manager, director hay tenant_admin');
    elsif b -> i ->> 'vai' = any(vai) then
      loi := loi || sinh_khung.tao_loi(d || '.vai', 'vai_trung', 'Hai bước không cùng một vai');
    end if;
    vai := vai || (b -> i ->> 'vai');
    if jsonb_typeof(b -> i -> 'nhan') is distinct from 'object' then
      loi := loi || sinh_khung.tao_loi(d || '.nhan', 'thieu', 'Chưa có nhãn {vi, en}');
    else
      loi := loi || sinh_khung.tao_kiem_chu(d || '.nhan.vi', b -> i #> '{nhan,vi}', 1, 80)
                 || sinh_khung.tao_kiem_chu(d || '.nhan.en', b -> i #> '{nhan,en}', 0, 80);
    end if;
  end loop;
  if loi <> '[]' then
    return jsonb_build_object('loi', loi);
  end if;
  -- shortcut: format int16 của smallint theo cách PostgREST ghi bigint là int64; chưa so với OpenAPI thật
  cot := jsonb_build_array(
    jsonb_build_array('trang_thai', jsonb_build_object('default', 'Chờ duyệt', 'enum',
      jsonb_build_array('Chờ duyệt', 'Đã duyệt', 'Từ chối'), 'format', 'sinh.' || t, 'type', 'string',
      'description', E'Trạng thái\nen: Status')),
    jsonb_build_array('buoc_duyet', jsonb_build_object('default', 1, 'format', 'int16', 'type', 'integer',
      'description', E'Bước duyệt\nen: Approval step')),
    jsonb_build_array('y_kien_duyet', jsonb_build_object('format', 'character varying', 'maxLength', 1000,
      'type', 'string', 'description', E'Ý kiến duyệt\nen: Approval note')),
    jsonb_build_array('nguoi_duyet', jsonb_build_object('format', 'text', 'type', 'string',
      'description', E'Người duyệt\nen: Approver')),
    jsonb_build_array('luc_duyet', jsonb_build_object('format', 'timestamp with time zone', 'type', 'string',
      'description', E'Lúc duyệt\nen: Approved at')));
  return jsonb_build_object(
    'loi', loi,
    'dong', 'duyet: ' || jsonb_build_object('buoc', (select jsonb_agg(jsonb_build_object('vai', x -> 'vai',
                                                                       'nhan', x -> 'nhan') order by n)
                                                       from jsonb_array_elements(b) with ordinality as u(x, n)))::text,
    -- trigger trước cột: kiem_bang đòi bảng có cột buoc_duyet phải bật moc_duyet
    'lenh', jsonb_build_array(
      format('create type sinh.%I as enum (%L, %L, %L)', t, 'Chờ duyệt', 'Đã duyệt', 'Từ chối'),
      format('create trigger moc_duyet before insert or update or delete on sinh.%I for each row'
             ' execute function sinh_khung.duyet(%s)', bang,
             (select string_agg(format('%L', v), ', ' order by n) from unnest(vai) with ordinality as u(v, n))),
      format('alter table sinh.%I add column trang_thai sinh.%I not null default %L,'
             ' add column buoc_duyet smallint not null default 1, add column y_kien_duyet varchar(1000),'
             ' add column nguoi_duyet text, add column luc_duyet timestamptz', bang, t, 'Chờ duyệt'))
      || (select jsonb_agg(format('comment on column sinh.%I.%I is %L', bang, x ->> 0, x #>> '{1,description}'))
            from jsonb_array_elements(cot) as u(x)),
    'thao_tac', jsonb_build_array(format('Thêm %s bước duyệt cho sinh.%s', cardinality(vai), bang)),
    'cot', cot);
end
$$;
revoke all on function sinh_khung.tao_duyet(text, jsonb) from public;
grant execute on function sinh_khung.tao_duyet(text, jsonb) to moc_studio;

create or replace function sinh_khung.kiem_bang(bang oid) returns void
language plpgsql set search_path = pg_catalog, pg_temp
as $$
declare r record; t text;
begin
  select c.relname, c.relrowsecurity, c.relowner::regrole::text as chu into r
    from pg_class c where c.oid = bang and c.relkind in ('r', 'p');
  if not found then return; end if;
  if r.chu <> 'moc_studio' then
    raise exception 'khung: bảng % phải thuộc moc_studio', r.relname;
  end if;
  if not r.relrowsecurity then
    raise exception 'khung: bảng % phải giữ ENABLE ROW LEVEL SECURITY', r.relname;
  end if;
  if not exists (select 1 from pg_policy where polrelid = bang and polname = 'moc_don_vi' and not polpermissive
                   and polcmd = '*' and polroles = array[0]::oid[]) then
    raise exception 'khung: bảng % thiếu policy đơn vị moc_don_vi (restrictive, mọi lệnh, to public)', r.relname;
  end if;
  foreach t in array array['moc_cot_chuan', 'moc_so', 'moc_khong_xoa_het'] loop
    if not exists (select 1 from pg_trigger where tgrelid = bang and tgname = t and tgenabled in ('O', 'A')) then
      raise exception 'khung: bảng % phải bật trigger %', r.relname, t;
    end if;
  end loop;
  foreach t in array array['tenant_id', 'created_by', 'created_at'] loop      -- cot_chuan ghi cả ba cột
    if not exists (select 1 from pg_attribute where attrelid = bang and attname = t and not attisdropped) then
      raise exception 'khung: bảng % thiếu cột chuẩn %', r.relname, t;
    end if;
  end loop;
  -- bảng có duyệt (#664): không tắt, không bỏ trigger moc_duyet trong khi còn cột buoc_duyet
  if exists (select 1 from pg_attribute where attrelid = bang and attname = 'buoc_duyet' and not attisdropped)
     and not exists (select 1 from pg_trigger where tgrelid = bang and tgname = 'moc_duyet' and tgenabled in ('O', 'A'))
  then
    raise exception 'khung: bảng % có cột buoc_duyet phải bật trigger moc_duyet', r.relname;
  end if;
end
$$;

create or replace function sinh_khung.gac_xoa() returns event_trigger
language plpgsql set search_path = pg_catalog, pg_temp
as $$
declare r record; doi boolean := false;
begin
  if current_user = 'moc_harness' or (select rolsuper from pg_roles where rolname = current_user) then return; end if;
  for r in select * from pg_event_trigger_dropped_objects() loop
    if r.object_type = 'schema' and r.object_identity = 'sinh' then
      raise exception 'khung: không xóa schema sinh';
    end if;
    -- policy, trigger không có schema_name; address_names = {schema, bảng, tên}
    if coalesce(r.schema_name, r.address_names[1]) is distinct from 'sinh' then continue; end if;
    if r.object_type in ('policy', 'trigger', 'table column')
       and r.address_names[3] in ('moc_don_vi', 'moc_cot_chuan', 'moc_so', 'moc_khong_xoa_het', 'moc_duyet',
                                  'tenant_id', 'created_by', 'created_at')
       and to_regclass(format('%I.%I', r.address_names[1], r.address_names[2])) is not null then
      raise exception 'khung: không xóa % (%) của khung', r.object_type, r.object_identity;
    end if;
    if r.original then
      perform sinh_khung.ghi_ddl(tg_tag, r.object_identity);
      doi := true;
    end if;
  end loop;
  if doi then perform pg_notify('pgrst', 'reload schema'); end if;
end
$$;

create or replace function sinh_tao.tao(dac_ta jsonb, mo_ta text default '', thu boolean default true) returns json
language plpgsql security definer set search_path = pg_catalog, pg_temp
as $$
declare
  don_vi uuid := nullif(sinh_khung.claim('x-hasura-tenant-id'), '')::uuid;
  nguoi text := coalesce(sinh_khung.claim('x-hasura-user-id'), '?');
  cai_dat sinh_khung.tao_cai_dat;
  loi jsonb := '[]';
  bang text;
  cot jsonb;
  cac_cot jsonb;
  c jsonb;
  ten text;
  kieu_cot jsonb := '{}';                     -- tên cột → kiểu, để kiểm báo cáo, mẫu in
  lenh text[] := '{}';                        -- create type, create table
  sau text[] := '{}';                         -- ràng buộc, chú thích: chạy sau khi khung gắn cột chuẩn
  cot_sql text[] := array['id bigint generated by default as identity primary key'];
  thao_tac text[] := '{}';                   -- kiểu lựa chọn
  thao_tac_sau text[] := '{}';               -- bảng khác, báo cáo, mẫu in
  khoa text[] := array['id'];
  gia_tri jsonb[] := array[jsonb_build_object('description', E'Note:\nThis is a Primary Key.<pk/>',
                                              'format', 'int64', 'type', 'integer')];
  bat_buoc text[] := array['id'];
  khoang jsonb := '[]';
  phu jsonb;
  dy jsonb;                                   -- phần duyệt (#664)
  v text;
  t text;
  i integer;
  tat_ca text[];
begin
  dac_ta := jsonb_strip_nulls(dac_ta);          -- khóa null (đầu ra mô hình theo schema strict) như không có
  select * into cai_dat from sinh_khung.tao_cai_dat;
  if not coalesce(cai_dat.bat, false) then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('', 'tat',
                             'Máy chủ này chưa bật tạo ứng dụng từ mô tả (sinh_khung.tao_cai_dat)'));
  end if;
  if don_vi is null then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('', 'thieu_don_vi', 'Token không có đơn vị'));
  end if;
  if not thu then             -- hai lần tạo cùng lúc của một đơn vị không cùng lọt hạn mức
    perform pg_advisory_xact_lock(hashtextextended('sinh_tao:' || don_vi::text, 0));
  end if;
  if sinh_khung.tao_dem(don_vi) >= cai_dat.toi_da_moi_ngay then
    loi := loi || sinh_khung.tao_loi('', 'qua_han_muc',
                                     format('Đơn vị đã tạo %s ứng dụng trong 24 giờ qua', cai_dat.toi_da_moi_ngay));
  end if;
  if char_length(coalesce(mo_ta, '')) > 4000 then
    loi := loi || sinh_khung.tao_loi('mo_ta', 'qua_dai', 'Lời mô tả dài quá 4000 ký tự');
  end if;
  if jsonb_typeof(dac_ta) is distinct from 'object' or dac_ta -> 'phien_ban' is distinct from '1'::jsonb then
    return json_build_object('ok', false, 'loi', loi || sinh_khung.tao_loi('', 'kieu_sai',
                             'Đặc tả phải là đối tượng JSON có "phien_ban": 1'));
  end if;

  -- Bảng: tên, nhãn, giới thiệu
  loi := loi || sinh_khung.tao_kiem_ten('bang', dac_ta -> 'bang', array['rpc']);
  bang := coalesce(dac_ta ->> 'bang', '');   -- format('%I', null) báo lỗi; tên sai đã vào loi, không chạy lệnh nào
  if jsonb_typeof(dac_ta -> 'bang') = 'string' and to_regtype(format('sinh.%I', bang)) is not null then
    loi := loi || sinh_khung.tao_loi('bang', 'bang_da_co', format('Đã có bảng hay kiểu sinh.%s', bang));
  end if;
  if jsonb_typeof(dac_ta -> 'nhan') is distinct from 'object' then
    loi := loi || sinh_khung.tao_loi('nhan', 'thieu', 'Chưa có nhãn {vi, en}');
  else
    loi := loi || sinh_khung.tao_kiem_chu('nhan.vi', dac_ta #> '{nhan,vi}', 1, 80)
               || sinh_khung.tao_kiem_chu('nhan.en', dac_ta #> '{nhan,en}', 0, 80);
  end if;
  loi := loi || sinh_khung.tao_kiem_chu('gioi_thieu', dac_ta -> 'gioi_thieu', 0, 300);

  -- Cột
  cot := dac_ta -> 'cot';
  if jsonb_typeof(cot) is distinct from 'array' or jsonb_array_length(cot) not between 1 and 30 then
    loi := loi || sinh_khung.tao_loi('cot', 'thieu', 'Cần từ 1 đến 30 cột');
    cot := '[]';
  end if;
  select coalesce(jsonb_object_agg(x ->> 'ten', x -> 'kieu'), '{}') into cac_cot
    from jsonb_array_elements(cot) as u(x) where jsonb_typeof(x -> 'ten') = 'string';
  for i in 0 .. jsonb_array_length(cot) - 1 loop
    c := sinh_khung.tao_cot(bang, format('cot[%s]', i), cot -> i, cac_cot, don_vi);
    loi := loi || (c -> 'loi');
    ten := coalesce(cot -> i ->> 'ten', '');
    if ten = any(array['trang_thai', 'buoc_duyet', 'y_kien_duyet', 'nguoi_duyet', 'luc_duyet']) then
      loi := loi || sinh_khung.tao_loi(format('cot[%s].ten', i), 'ten_danh_rieng',
                                       format('"%s" là tên dành riêng của phần duyệt', ten));
      continue;
    end if;
    if kieu_cot ? ten then
      loi := loi || sinh_khung.tao_loi(format('cot[%s].ten', i), 'ten_trung', format('Cột "%s" đã có ở trên', ten));
      continue;
    end if;
    if not c ? 'p' or ten = '' then continue; end if;
    kieu_cot := kieu_cot || jsonb_build_object(ten, c ->> 'kieu');
    if c ->> 'kieu' = 'mot_lua_chon' then
      t := bang || '_' || ten;
      if to_regtype(format('sinh.%I', t)) is not null then
        loi := loi || sinh_khung.tao_loi(format('cot[%s].ten', i), 'bang_da_co',
                                         format('Đã có kiểu hay bảng sinh.%s; đổi tên cột', t));
      end if;
      lenh := lenh || format('create type sinh.%I as enum (%s)', t,
                             (select string_agg(format('%L', y), ', ' order by o)
                                from jsonb_array_elements_text(c -> 'lua_chon') with ordinality as u(y, o)));
      thao_tac := thao_tac || format('Tạo kiểu lựa chọn sinh.%s (%s giá trị)', t, jsonb_array_length(c -> 'lua_chon'));
    end if;
    cot_sql := cot_sql || (c ->> 'dinh_nghia');
    if (c -> 'not_null')::boolean then bat_buoc := bat_buoc || ten; end if;
    for t, v in select * from jsonb_each_text(c -> 'them') loop       -- khóa cho bảng đích, một lần mỗi bảng
      if not t = any(sau) then
        sau := sau || t;
        thao_tac_sau := thao_tac_sau || v;
      end if;
    end loop;
    if (c -> 'khong_trung')::boolean then
      sau := sau || format('alter table sinh.%I add unique (tenant_id, %I)', bang, ten);
    end if;
    sau := sau || array(select format('alter table sinh.%I add constraint %I %s', bang, k, m)
                          from jsonb_each_text(c -> 'rang_buoc') as u(k, m));
    if c ->> 'chu_thich' is not null then
      sau := sau || format('comment on column sinh.%I.%I is %L', bang, ten, c ->> 'chu_thich');
    end if;
    if jsonb_typeof(c -> 'khoang') = 'array' then khoang := khoang || jsonb_build_array(c -> 'khoang'); end if;
    khoa := khoa || ten;
    gia_tri := gia_tri || (c -> 'p');
  end loop;

  if dac_ta ? 'duyet' then
    dy := sinh_khung.tao_duyet(bang, dac_ta -> 'duyet');
    loi := loi || (dy -> 'loi');
    kieu_cot := kieu_cot || '{"trang_thai": "mot_lua_chon"}';      -- báo cáo nhóm theo trạng thái được
    if to_regtype(format('sinh.%I', bang || '_trang_thai')) is not null then
      loi := loi || sinh_khung.tao_loi('duyet', 'bang_da_co', format('Đã có kiểu hay bảng sinh.%s_trang_thai', bang));
    end if;
  end if;
  phu := sinh_khung.tao_phu(bang, dac_ta, kieu_cot);
  loi := loi || (phu -> 'loi');
  if jsonb_array_length(loi) > 0 then
    return json_build_object('ok', false, 'loi', loi);
  end if;

  -- unique (tenant_id, id): đích của liên kết từ bảng khác (#663)
  lenh := lenh || format('create table sinh.%I (%s)', bang, array_to_string(cot_sql, ', '))
               || format('comment on table sinh.%I is %L', bang,
                         sinh_khung.tao_chu_thich(dac_ta -> 'nhan', dac_ta -> 'gioi_thieu', dy ->> 'dong'))
               || format('alter table sinh.%I add unique (tenant_id, id)', bang);
  thao_tac := thao_tac || format('Tạo bảng sinh.%s (%s cột)', bang, array_length(khoa, 1) - 1) || thao_tac_sau
              || array(select jsonb_array_elements_text(dy -> 'thao_tac'))
              || array(select jsonb_array_elements_text(phu -> 'thao_tac'));
  if dy is not null then                      -- cột duyệt thêm sau cột người dùng, như trong bảng
    khoa := khoa || array(select x ->> 0 from jsonb_array_elements(dy -> 'cot') as u(x));
    gia_tri := gia_tri || array(select x -> 1 from jsonb_array_elements(dy -> 'cot') as u(x));
    bat_buoc := bat_buoc || array['trang_thai', 'buoc_duyet'];
  end if;
  tat_ca := lenh || sau || array(select jsonb_array_elements_text(dy -> 'lenh'))
            || array(select jsonb_array_elements_text(phu -> 'bao_cao'))
            || array(select jsonb_array_elements_text(phu -> 'mau_in'));
  begin
    foreach v in array tat_ca loop
      execute v;
    end loop;
    if thu then
      raise sqlstate 'MOC01';                         -- xem trước: hủy giao dịch con, giữ kết quả
    end if;
    insert into sinh_khung.tao_lan (tenant_id, nguoi, bang, mo_ta, dac_ta)
      values (don_vi, nguoi, bang, coalesce(mo_ta, ''), dac_ta);
  exception
    when sqlstate 'MOC01' then null;
    when duplicate_table or duplicate_object then
      return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('bang', 'bang_da_co',
                               format('Đã có bảng hay kiểu trùng tên với sinh.%s', bang)));
    when others then                                  -- không đưa chi tiết SQL ra trang
      return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('', 'csdl_tu_choi',
                               format('Cơ sở dữ liệu từ chối đặc tả này (mã %s)', sqlstate)));
  end;
  -- json giữ thứ tự cột; json_strip_nulls chỉ bỏ x-moc-range khi không có luật ngày
  return json_strip_nulls(json_build_object(
    'ok', true, 'bang', bang, 'duong_dan', '/sinh/#/' || bang, 'thao_tac', to_json(thao_tac),
    'sql', array_to_string(tat_ca, E';\n') || ';',
    'xem_truoc', json_build_object(
      'description', sinh_khung.tao_chu_thich(dac_ta -> 'nhan', dac_ta -> 'gioi_thieu', dy ->> 'dong'),
      'required', to_json(bat_buoc),
      'properties', (select json_object_agg(k, g::json order by o)
                       from unnest(khoa, gia_tri) with ordinality as u(k, g, o)),
      'type', 'object',
      'x-moc-range', case when khoang <> '[]' then khoang::json end),
    'loi', '[]'::json));
end
$$;

create or replace function sinh_tao.sua(bang text, dac_ta jsonb, mo_ta text default '', thu boolean default true)
  returns json
language plpgsql security definer set search_path = pg_catalog, pg_temp
as $$
declare
  don_vi uuid := nullif(sinh_khung.claim('x-hasura-tenant-id'), '')::uuid;
  nguoi text := coalesce(sinh_khung.claim('x-hasura-user-id'), '?');
  loi jsonb := '[]';
  cu jsonb;                                   -- đặc tả mới nhất trong sổ
  oid_bang regclass;
  co_dong boolean;                            -- bảng có dòng (mọi đơn vị)
  co boolean;
  cot jsonb;
  cac_cot jsonb;
  cac_cot_cu jsonb;
  c jsonb;                                    -- phần dựng của cột theo đặc tả mới
  o jsonb;                                    -- … theo đặc tả cũ
  d text;
  ten text;
  bo text;
  kieu_cot jsonb := '{}';
  ten_cu text[];
  lenh text[] := '{}';                        -- kiểu, giá trị lựa chọn, khóa của bảng đích
  doi text[] := '{}';                         -- bỏ ràng buộc, bỏ cột, đổi cột, thêm cột
  sau text[] := '{}';                         -- ràng buộc, chú thích, báo cáo, mẫu in
  phu jsonb;
  dy jsonb;                                   -- phần duyệt (#664)
  cot_duyet text[] := array['trang_thai', 'buoc_duyet', 'y_kien_duyet', 'nguoi_duyet', 'luc_duyet'];
  thao_tac text[] := '{}';
  cot_xem jsonb;                              -- [{k, p, o: thứ tự trong bảng, r: bắt buộc}] cho xem_truoc
  khoang jsonb := '[]';
  cu_lc text[];
  moi_lc text[];
  so integer := 0;
  t text;
  v text;
  k text;
  i integer;
  j integer;
  tat_ca text[];
  e jsonb;
begin
  dac_ta := jsonb_strip_nulls(dac_ta);
  if not coalesce((select s.bat from sinh_khung.tao_cai_dat s), false) then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('', 'tat',
                             'Máy chủ này chưa bật tạo ứng dụng từ mô tả (sinh_khung.tao_cai_dat)'));
  end if;
  if don_vi is null then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('', 'thieu_don_vi', 'Token không có đơn vị'));
  end if;
  if not thu then             -- chung khóa với tao: lần ghi của một đơn vị nối nhau, hạn mức không lọt
    perform pg_advisory_xact_lock(hashtextextended('sinh_tao:' || don_vi::text, 0));
  end if;
  if sinh_khung.tao_chu(bang) is distinct from don_vi then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('bang', 'khong_co',
                             'Không có ứng dụng này do đơn vị tạo'));
  end if;
  if (select count(*) from sinh_khung.tao_lan t where t.tenant_id = don_vi and t.loai = 'sua'
                                                 and t.luc > now() - interval '24 hours') >= 20 then
    loi := loi || sinh_khung.tao_loi('', 'qua_han_muc', 'Đơn vị đã sửa ứng dụng 20 lần trong 24 giờ qua');
  end if;
  if char_length(coalesce(mo_ta, '')) > 4000 then
    loi := loi || sinh_khung.tao_loi('mo_ta', 'qua_dai', 'Lời mô tả dài quá 4000 ký tự');
  end if;
  if jsonb_typeof(dac_ta) is distinct from 'object' or dac_ta -> 'phien_ban' is distinct from '1'::jsonb then
    return json_build_object('ok', false, 'loi', loi || sinh_khung.tao_loi('', 'kieu_sai',
                             'Đặc tả phải là đối tượng JSON có "phien_ban": 1'));
  end if;
  select t.dac_ta into cu from sinh_khung.tao_lan t where t.bang = $1 order by t.id desc limit 1;
  oid_bang := format('sinh.%I', bang)::regclass;
  execute format('select exists (select 1 from sinh.%I)', bang) into co_dong;

  if dac_ta -> 'bang' is distinct from to_jsonb(bang) then
    loi := loi || sinh_khung.tao_loi('bang', 'khong_sua_duoc', 'Không đổi được tên bảng; tạo ứng dụng mới nếu cần');
  end if;
  if jsonb_typeof(dac_ta -> 'nhan') is distinct from 'object' then
    loi := loi || sinh_khung.tao_loi('nhan', 'thieu', 'Chưa có nhãn {vi, en}');
  else
    loi := loi || sinh_khung.tao_kiem_chu('nhan.vi', dac_ta #> '{nhan,vi}', 1, 80)
               || sinh_khung.tao_kiem_chu('nhan.en', dac_ta #> '{nhan,en}', 0, 80);
  end if;
  loi := loi || sinh_khung.tao_kiem_chu('gioi_thieu', dac_ta -> 'gioi_thieu', 0, 300);

  cot := dac_ta -> 'cot';
  if jsonb_typeof(cot) is distinct from 'array' or jsonb_array_length(cot) not between 1 and 30 then
    loi := loi || sinh_khung.tao_loi('cot', 'thieu', 'Cần từ 1 đến 30 cột');
    cot := '[]';
  end if;
  select coalesce(jsonb_object_agg(x ->> 'ten', x -> 'kieu'), '{}') into cac_cot
    from jsonb_array_elements(cot) as u(x) where jsonb_typeof(x -> 'ten') = 'string';
  select coalesce(jsonb_object_agg(x ->> 'ten', x -> 'kieu'), '{}') into cac_cot_cu
    from jsonb_array_elements(cu -> 'cot') as u(x);
  cot_xem := jsonb_build_array(jsonb_build_object('k', 'id', 'o', 0, 'r', true, 'p', jsonb_build_object(
               'description', E'Note:\nThis is a Primary Key.<pk/>', 'format', 'int64', 'type', 'integer')));
  for i in 0 .. jsonb_array_length(cot) - 1 loop
    d := format('cot[%s]', i);
    c := sinh_khung.tao_cot(bang, d, cot -> i, cac_cot, don_vi);
    loi := loi || (c -> 'loi');
    ten := coalesce(cot -> i ->> 'ten', '');
    if kieu_cot ? ten then
      loi := loi || sinh_khung.tao_loi(d || '.ten', 'ten_trung', format('Cột "%s" đã có ở trên', ten));
      continue;
    end if;
    if not c ? 'p' or ten = '' then continue; end if;
    kieu_cot := kieu_cot || jsonb_build_object(ten, c ->> 'kieu');
    o := null;
    select sinh_khung.tao_cot(bang, '', x, cac_cot_cu, don_vi) into o
      from jsonb_array_elements(cu -> 'cot') as u(x) where x ->> 'ten' = ten;
    for t, v in select * from jsonb_each_text(c -> 'them') loop
      if not t = any(lenh) then
        lenh := lenh || t;
        thao_tac := thao_tac || v;
      end if;
    end loop;
    if o is null then                                                    -- cột mới
      if ten = any(array['trang_thai', 'buoc_duyet', 'y_kien_duyet', 'nguoi_duyet', 'luc_duyet']) then
        loi := loi || sinh_khung.tao_loi(d || '.ten', 'ten_danh_rieng',
                                         format('"%s" là tên dành riêng của phần duyệt', ten));
        continue;
      end if;
      if exists (select 1 from pg_attribute a where a.attrelid = oid_bang and a.attname = ten and not a.attisdropped)
      then
        loi := loi || sinh_khung.tao_loi(d || '.ten', 'khong_sua_duoc',
                                         format('Bảng đã có cột "%s" ngoài đặc tả; đặt tên khác', ten));
        continue;
      end if;
      if (c -> 'not_null')::boolean and c ->> 'mac_dinh' is null and co_dong then
        loi := loi || sinh_khung.tao_loi(d || '.bat_buoc', 'khong_sua_duoc',
                                         'Bảng đã có dòng: ô mới bắt buộc cần giá trị mặc định');
      end if;
      if c ->> 'kieu' = 'mot_lua_chon' then
        t := bang || '_' || ten;
        if to_regtype(format('sinh.%I', t)) is not null then
          loi := loi || sinh_khung.tao_loi(d || '.ten', 'bang_da_co',
                                           format('Đã có kiểu hay bảng sinh.%s; đổi tên cột', t));
        end if;
        lenh := lenh || format('create type sinh.%I as enum (%s)', t,
                               (select string_agg(format('%L', y), ', ' order by n)
                                  from jsonb_array_elements_text(c -> 'lua_chon') with ordinality as u(y, n)));
      end if;
      doi := doi || format('alter table sinh.%I add column %s', bang, c ->> 'dinh_nghia');
      if (c -> 'khong_trung')::boolean then
        sau := sau || format('alter table sinh.%I add unique (tenant_id, %I)', bang, ten);
      end if;
      sau := sau || array(select format('alter table sinh.%I add constraint %I %s', bang, u.k, u.m)
                            from jsonb_each_text(c -> 'rang_buoc') as u(k, m))
                 || format('comment on column sinh.%I.%I is %L', bang, ten, c ->> 'chu_thich');
      thao_tac := thao_tac || format('Thêm cột sinh.%s.%s', bang, ten);
      so := so + 1;
      cot_xem := cot_xem || jsonb_build_object('k', ten, 'p', c -> 'p', 'o', 10000 + so, 'r', c -> 'not_null');
    else                                                                 -- cột đã có
      if o ->> 'kieu' is distinct from c ->> 'kieu' then
        loi := loi || sinh_khung.tao_loi(d || '.kieu', 'khong_sua_duoc',
                                         'Không đổi kiểu của ô đã có; thêm ô mới nếu cần');
        continue;
      end if;
      if o -> 'khong_trung' <> c -> 'khong_trung' then
        loi := loi || sinh_khung.tao_loi(d || '.khong_trung', 'khong_sua_duoc',
                                         'Chưa đổi được luật không trùng của ô đã có');
      end if;
      if (c #>> '{p,maxLength}')::integer < (o #>> '{p,maxLength}')::integer then
        loi := loi || sinh_khung.tao_loi(d || '.do_dai_toi_da', 'khong_sua_duoc', 'Không thu hẹp độ dài của ô đã có');
      elsif c ->> 'kieu_sql' <> o ->> 'kieu_sql' then                    -- chỉ còn nới varchar: không chép lại bảng
        doi := doi || format('alter table sinh.%I alter column %I type %s', bang, ten, c ->> 'kieu_sql');
        thao_tac := thao_tac || format('Nới độ dài sinh.%s.%s lên %s ký tự', bang, ten, c #>> '{p,maxLength}');
      end if;
      if c ->> 'kieu' in ('mot_lua_chon', 'nhieu_lua_chon') then
        cu_lc := array(select x.enumlabel::text from pg_enum x
                        where x.enumtypid = to_regtype(format('sinh.%I', bang || '_' || ten)) order by x.enumsortorder);
        if c ->> 'kieu' = 'nhieu_lua_chon' or cardinality(cu_lc) = 0 then
          cu_lc := array(select jsonb_array_elements_text(o -> 'lua_chon'));
        end if;
        moi_lc := array(select jsonb_array_elements_text(c -> 'lua_chon'));
        if array(select y from unnest(moi_lc) with ordinality as u(y, n) where y = any(cu_lc) order by n) <> cu_lc
        then
          loi := loi || sinh_khung.tao_loi(d || '.lua_chon', 'khong_sua_duoc',
                                           'Không bỏ, đổi tên hay đổi thứ tự lựa chọn đã có; chỉ thêm lựa chọn mới');
        else
          for j in 1 .. cardinality(moi_lc) loop
            continue when moi_lc[j] = any(cu_lc);
            thao_tac := thao_tac || format('Thêm lựa chọn «%s» cho sinh.%s.%s', moi_lc[j], bang, ten);
            continue when c ->> 'kieu' = 'nhieu_lua_chon';               -- CHECK mới đi theo rang_buoc bên dưới
            -- ALTER TYPE … ADD VALUE chạy được trong giao dịch con, nhưng giá trị mới chưa dùng được tới khi commit
            lenh := lenh || format('alter type sinh.%I add value %L %s', bang || '_' || ten, moi_lc[j],
                                   case when j = 1 then format('before %L', cu_lc[1])
                                        else format('after %L', moi_lc[j - 1]) end);
            if c #> '{p,default}' = to_jsonb(moi_lc[j]) then
              loi := loi || sinh_khung.tao_loi(d || '.mac_dinh', 'khong_sua_duoc',
                                               'Lựa chọn vừa thêm chỉ đặt làm mặc định được ở lần sửa sau');
            end if;
          end loop;
        end if;
      end if;
      if (c -> 'not_null')::boolean and not (o -> 'not_null')::boolean then
        execute format('select exists (select 1 from sinh.%I where %I is null)', bang, ten) into co;
        if co then
          loi := loi || sinh_khung.tao_loi(d || '.bat_buoc', 'khong_sua_duoc',
                                           'Còn dòng để trống ô này nên chưa bắt buộc được');
        else
          doi := doi || format('alter table sinh.%I alter column %I set not null', bang, ten);
          thao_tac := thao_tac || format('Bắt buộc nhập sinh.%s.%s', bang, ten);
        end if;
      elsif not (c -> 'not_null')::boolean and (o -> 'not_null')::boolean then
        doi := doi || format('alter table sinh.%I alter column %I drop not null', bang, ten);
        thao_tac := thao_tac || format('Bỏ bắt buộc sinh.%s.%s', bang, ten);
      end if;
      if c ->> 'mac_dinh' is distinct from o ->> 'mac_dinh' then
        doi := doi || format('alter table sinh.%I alter column %I %s', bang, ten,
                             coalesce('set default ' || (c ->> 'mac_dinh'), 'drop default'));
        thao_tac := thao_tac || format('Đổi giá trị mặc định của sinh.%s.%s', bang, ten);
      end if;
      -- ràng buộc đổi hay bỏ: xóa (nếu có) rồi thêm lại; thêm lại thì PostgreSQL kiểm mọi dòng đã có
      for k in select u.key from jsonb_each(o -> 'rang_buoc') as u
                where (c -> 'rang_buoc' -> u.key) is distinct from u.value
               union select u.key from jsonb_each(c -> 'rang_buoc') as u where not (o -> 'rang_buoc') ? u.key loop
        doi := doi || format('alter table sinh.%I drop constraint if exists %I', bang, k);
        if c -> 'rang_buoc' ? k then
          sau := sau || format('alter table sinh.%I add constraint %I %s', bang, k, c -> 'rang_buoc' ->> k);
        end if;
        thao_tac := thao_tac || format('Đổi luật %s của sinh.%s', k, bang);
      end loop;
      t := col_description(oid_bang, (select a.attnum from pg_attribute a
                                       where a.attrelid = oid_bang and a.attname = ten));
      if t is distinct from c ->> 'chu_thich' then
        sau := sau || format('comment on column sinh.%I.%I is %L', bang, ten, c ->> 'chu_thich');
        thao_tac := thao_tac || format('Đổi nhãn, gợi ý, luật hiện trên trang của sinh.%s.%s', bang, ten);
      end if;
      cot_xem := cot_xem || jsonb_build_object('k', ten, 'p', c -> 'p', 'r', c -> 'not_null',
        'o', (select a.attnum from pg_attribute a where a.attrelid = oid_bang and a.attname = ten));
    end if;
    if jsonb_typeof(c -> 'khoang') = 'array' then khoang := khoang || jsonb_build_array(c -> 'khoang'); end if;
  end loop;

  -- Cột bỏ: chỉ khi chưa dòng nào (mọi đơn vị) có giá trị, và không báo cáo nào còn lại nhóm, tính theo cột đó
  ten_cu := array(select x ->> 'ten' from jsonb_array_elements(coalesce(cu -> 'bao_cao', '[]')) as u(x));
  for bo in select x ->> 'ten' from jsonb_array_elements(cu -> 'cot') as u(x) where not cac_cot ? (x ->> 'ten') loop
    continue when not exists (select 1 from pg_attribute a where a.attrelid = oid_bang and a.attname = bo
                                                             and not a.attisdropped);
    execute format('select exists (select 1 from sinh.%I where %I is not null)', bang, bo) into co;
    if co then
      loi := loi || sinh_khung.tao_loi('cot', 'khong_sua_duoc', format('Ô "%s" đã có dữ liệu nên không bỏ được', bo));
    elsif exists (select 1 from sinh.bao_cao b where b.bang = $1 and bo in (b.nhom, b.cot_so)
                                                and not (b.tenant_id = don_vi and b.ten = any(ten_cu))) then
      loi := loi || sinh_khung.tao_loi('cot', 'khong_sua_duoc', format('Ô "%s" đang dùng trong một báo cáo', bo));
    else
      doi := doi || format('alter table sinh.%I drop column %I', bang, bo);
      if cac_cot_cu ->> bo = 'mot_lua_chon' and to_regtype(format('sinh.%I', bang || '_' || bo)) is not null then
        doi := doi || format('drop type sinh.%I', bang || '_' || bo);
      end if;
      thao_tac := thao_tac || format('Bỏ cột sinh.%s.%s', bang, bo);
    end if;
  end loop;

  -- Duyệt: chỉ thêm khi bảng chưa có dòng nào; giữ nguyên các bước (đổi nhãn được), không bỏ
  if dac_ta ? 'duyet' then
    dy := sinh_khung.tao_duyet(bang, dac_ta -> 'duyet');
    kieu_cot := kieu_cot || '{"trang_thai": "mot_lua_chon"}';
    if not cu ? 'duyet' then
      loi := loi || (dy -> 'loi');
      if co_dong or exists (select 1 from pg_attribute a where a.attrelid = oid_bang and not a.attisdropped
                              and a.attname = any(cot_duyet)) then
        loi := loi || sinh_khung.tao_loi('duyet', 'khong_sua_duoc',
                                         'Chỉ thêm bước duyệt khi ứng dụng chưa có dòng nào');
      elsif to_regtype(format('sinh.%I', bang || '_trang_thai')) is not null then
        loi := loi || sinh_khung.tao_loi('duyet', 'bang_da_co', format('Đã có kiểu sinh.%s_trang_thai', bang));
      elsif dy -> 'loi' = '[]' then
        sau := sau || array(select jsonb_array_elements_text(dy -> 'lenh'));
        thao_tac := thao_tac || array(select jsonb_array_elements_text(dy -> 'thao_tac'));
        cot_xem := cot_xem || (select jsonb_agg(jsonb_build_object('k', x ->> 0, 'p', x -> 1, 'o', 20000 + n,
                                                                   'r', x ->> 0 in ('trang_thai', 'buoc_duyet')))
                                 from jsonb_array_elements(dy -> 'cot') with ordinality as u(x, n));
      end if;
    elsif jsonb_path_query_array(dac_ta -> 'duyet', '$.buoc[*].vai')
          is distinct from jsonb_path_query_array(cu -> 'duyet', '$.buoc[*].vai') then
      loi := loi || sinh_khung.tao_loi('duyet', 'khong_sua_duoc', 'Chưa đổi được các bước duyệt của ứng dụng đã tạo');
    else                                      -- đã có duyệt: chỉ đổi nhãn bước (dòng chú thích bảng)
      loi := loi || (dy -> 'loi');
      cot_xem := cot_xem || coalesce((select jsonb_agg(jsonb_build_object('k', x ->> 0, 'p', x -> 1,
                   'r', x ->> 0 in ('trang_thai', 'buoc_duyet'), 'o', (select a.attnum from pg_attribute a
                    where a.attrelid = oid_bang and a.attname = x ->> 0)))
                 from jsonb_array_elements(dy -> 'cot') as u(x)), '[]');
    end if;
  elsif cu ? 'duyet' then
    loi := loi || sinh_khung.tao_loi('duyet', 'khong_sua_duoc', 'Chưa bỏ được bước duyệt của ứng dụng đã tạo');
  end if;

  -- Báo cáo, mẫu in của đơn vị: thay những cái đặc tả cũ đã tạo (theo tên), giữ cái người dùng tự thêm
  phu := sinh_khung.tao_phu(bang, dac_ta, kieu_cot);
  loi := loi || (phu -> 'loi');
  if coalesce(dac_ta -> 'bao_cao', '[]') <> coalesce(cu -> 'bao_cao', '[]') then
    sau := sau || format('delete from sinh.bao_cao where tenant_id = %L and bang = %L and ten = any(%L::text[])',
                         don_vi, bang, ten_cu)
               || array(select jsonb_array_elements_text(phu -> 'bao_cao'));
    thao_tac := thao_tac || format('Thay báo cáo của đơn vị (%s)', jsonb_array_length(phu -> 'bao_cao'));
  end if;
  if coalesce(dac_ta -> 'mau_in', '[]') <> coalesce(cu -> 'mau_in', '[]') then
    sau := sau || format('delete from sinh.mau_in where tenant_id = %L and bang = %L and ten = any(%L::text[])',
                         don_vi, bang, array(select x ->> 'ten'
                                               from jsonb_array_elements(coalesce(cu -> 'mau_in', '[]')) as u(x)))
               || array(select jsonb_array_elements_text(phu -> 'mau_in'));
    thao_tac := thao_tac || format('Thay mẫu in của đơn vị (%s)', jsonb_array_length(phu -> 'mau_in'));
  end if;
  t := sinh_khung.tao_chu_thich(dac_ta -> 'nhan', dac_ta -> 'gioi_thieu', dy ->> 'dong');
  if obj_description(oid_bang, 'pg_class') is distinct from t then
    sau := sau || format('comment on table sinh.%I is %L', bang, t);
    thao_tac := thao_tac || format('Đổi tên, giới thiệu của sinh.%s', bang);
  end if;

  if jsonb_array_length(loi) > 0 then
    return json_build_object('ok', false, 'loi', loi);
  end if;
  tat_ca := lenh || doi || sau;
  e := sinh_khung.tao_chay(tat_ca, thu);
  if e <> '[]' then
    return json_build_object('ok', false, 'loi', e);
  end if;
  if not thu then
    insert into sinh_khung.tao_lan (tenant_id, nguoi, bang, mo_ta, dac_ta, loai)
      values (don_vi, nguoi, bang, coalesce(mo_ta, ''), dac_ta, 'sua');
  end if;
  return json_strip_nulls(json_build_object(
    'ok', true, 'bang', bang, 'duong_dan', '/sinh/#/' || bang, 'thao_tac', to_json(thao_tac),
    'sql', coalesce(array_to_string(tat_ca, E';\n') || ';', ''),
    'xem_truoc', json_build_object(
      'description', t,
      'required', (select json_agg(x ->> 'k' order by (x ->> 'o')::integer)
                     from jsonb_array_elements(cot_xem) as u(x) where (x -> 'r')::boolean),
      'properties', (select json_object_agg(x ->> 'k', (x -> 'p')::json order by (x ->> 'o')::integer)
                       from jsonb_array_elements(cot_xem) as u(x)),
      'type', 'object',
      'x-moc-range', case when khoang <> '[]' then khoang::json end),
    'loi', '[]'::json));
end
$$;
