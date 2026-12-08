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

-- Sửa, gỡ ứng dụng đã tạo từ mô tả (#662). Như sinh_tao.tao: SECURITY DEFINER chủ moc_studio, chỉ tenant_admin có
-- EXECUTE, không nhận SQL, tự dựng lệnh từ đặc tả (sinh_khung.tao_cot, tao_phu của 1792281605200), thu = true chạy
-- thật rồi hủy. Chỉ bảng do đơn vị trong token tạo (sinh_khung.tao_chu). Bảng trong sinh dùng chung cho mọi đơn vị nên
-- mọi kiểm "có dòng", "có dữ liệu" tính cả dòng của đơn vị khác. Mỗi lệnh DDL vẫn qua khung (gac) và vào sổ kiểm toán.

alter table sinh_khung.tao_lan add column loai text not null default 'tao'
  constraint tao_lan_loai check (loai in ('tao', 'sua', 'xoa'));

-- Hạn mức tạo chỉ đếm lần tạo, không đếm lần sửa, gỡ
create or replace function sinh_khung.tao_dem(don_vi uuid) returns bigint
language sql stable set search_path = pg_catalog, pg_temp
as $$
  select count(*) from sinh_khung.tao_lan where tenant_id = $1 and loai = 'tao' and luc > now() - interval '24 hours'
$$;

-- Dòng sổ mới nhất là lần gỡ thì bảng (dù trùng tên, vd Studio tạo lại) không còn của đơn vị nào
create or replace function sinh_khung.tao_chu(bang text) returns uuid
language sql stable set search_path = pg_catalog, pg_temp
as $$
  select t.tenant_id from (select tenant_id, loai from sinh_khung.tao_lan where bang = $1 order by id desc limit 1) t
   where t.loai <> 'xoa' and to_regclass('sinh.' || quote_ident($1)) is not null
$$;

-- Chạy các lệnh trong giao dịch con; thu thì hủy. Lỗi dạng loi, không đưa chi tiết SQL ra trang
create function sinh_khung.tao_chay(lenh text[], thu boolean) returns jsonb
language plpgsql set search_path = pg_catalog, pg_temp
as $$
declare v text;
begin
  begin
    foreach v in array lenh loop
      execute v;
    end loop;
    if thu then
      raise sqlstate 'MOC01';
    end if;
  exception
    when sqlstate 'MOC01' then null;
    when integrity_constraint_violation then          -- ràng buộc mới không khớp dòng đã có (mọi đơn vị)
      return sinh_khung.tao_loi('', 'khong_sua_duoc',
                                'Dữ liệu đã nhập không thỏa đặc tả mới (giá trị ngoài giới hạn, ô bắt buộc trống…)');
    when others then
      return sinh_khung.tao_loi('', 'csdl_tu_choi', format('Cơ sở dữ liệu từ chối thay đổi này (mã %s)', sqlstate));
  end;
  return '[]';
end
$$;

create function sinh_tao.dac_ta(bang text) returns json
language plpgsql stable security definer set search_path = pg_catalog, pg_temp
as $$
declare
  don_vi uuid := nullif(sinh_khung.claim('x-hasura-tenant-id'), '')::uuid;
begin
  if don_vi is null then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('', 'thieu_don_vi', 'Token không có đơn vị'));
  end if;
  if sinh_khung.tao_chu(bang) is distinct from don_vi then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('bang', 'khong_co',
                             'Không có ứng dụng này do đơn vị tạo'));
  end if;
  return json_build_object('ok', true, 'dac_ta', (select t.dac_ta from sinh_khung.tao_lan t where t.bang = $1
                                                  order by t.id desc limit 1), 'loi', '[]'::json);
end
$$;

-- Được: thêm cột (bắt buộc thì cần mac_dinh hoặc bảng chưa có dòng), đổi nhãn, gợi ý, thêm lựa chọn (giữ thứ tự), nới
-- độ dài, bật/tắt bắt buộc, sửa luật #663, thay báo cáo, mẫu in của đơn vị, bỏ cột chưa có giá trị nào. Còn lại:
-- khong_sua_duoc. Thứ tự cột trong đặc tả không đổi thứ tự trong bảng: cột mới luôn ở cuối.
create function sinh_tao.sua(bang text, dac_ta jsonb, mo_ta text default '', thu boolean default true) returns json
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
  t := sinh_khung.tao_chu_thich(dac_ta -> 'nhan', dac_ta -> 'gioi_thieu');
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

-- Gỡ: xac_nhan phải đúng nhan.vi của đặc tả mới nhất; từ chối khi đơn vị khác có dòng hay bảng khác liên kết tới.
-- Gỡ bảng, kiểu lựa chọn của bảng, báo cáo và mẫu in của bảng (mọi đơn vị: bảng không còn thì khai báo vô dụng)
create function sinh_tao.xoa(bang text, xac_nhan text) returns json
language plpgsql security definer set search_path = pg_catalog, pg_temp
as $$
declare
  don_vi uuid := nullif(sinh_khung.claim('x-hasura-tenant-id'), '')::uuid;
  nguoi text := coalesce(sinh_khung.claim('x-hasura-user-id'), '?');
  cu jsonb;
  oid_bang regclass;
  co boolean;
  v text;
  e jsonb;
begin
  if not coalesce((select s.bat from sinh_khung.tao_cai_dat s), false) then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('', 'tat',
                             'Máy chủ này chưa bật tạo ứng dụng từ mô tả (sinh_khung.tao_cai_dat)'));
  end if;
  if don_vi is null then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('', 'thieu_don_vi', 'Token không có đơn vị'));
  end if;
  perform pg_advisory_xact_lock(hashtextextended('sinh_tao:' || don_vi::text, 0));
  if sinh_khung.tao_chu(bang) is distinct from don_vi then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('bang', 'khong_co',
                             'Không có ứng dụng này do đơn vị tạo'));
  end if;
  select t.dac_ta into cu from sinh_khung.tao_lan t where t.bang = $1 order by t.id desc limit 1;
  if btrim(coalesce(xac_nhan, '')) is distinct from cu #>> '{nhan,vi}' then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('xac_nhan', 'xac_nhan_sai',
                             'Gõ lại đúng tên ứng dụng để xác nhận gỡ'));
  end if;
  oid_bang := format('sinh.%I', bang)::regclass;
  execute format('select exists (select 1 from sinh.%I where tenant_id <> %L)', bang, don_vi) into co;
  if co then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('bang', 'khong_xoa_duoc',
                             'Đơn vị khác đã nhập dữ liệu vào ứng dụng này nên không gỡ được'));
  end if;
  select string_agg(distinct f.conrelid::regclass::text, ', ') into v from pg_constraint f
   where f.confrelid = oid_bang and f.conrelid <> oid_bang and f.contype = 'f';
  if v is not null then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('bang', 'khong_xoa_duoc',
                             format('Ứng dụng %s đang liên kết tới ứng dụng này', v)));
  end if;
  e := sinh_khung.tao_chay(array[format('delete from sinh.bao_cao where bang = %L', bang),
                                 format('delete from sinh.mau_in where bang = %L', bang),
                                 format('drop table sinh.%I', bang)]
                           || array(select format('drop type sinh.%I', y.typname) from pg_attribute a
                                      join pg_type y on y.oid = a.atttypid
                                     where a.attrelid = oid_bang and a.attnum > 0 and not a.attisdropped
                                       and y.typtype = 'e' and y.typnamespace = 'sinh'::regnamespace
                                       and y.typname = bang || '_' || a.attname), false);
  if e <> '[]' then
    return json_build_object('ok', false, 'loi', e);
  end if;
  insert into sinh_khung.tao_lan (tenant_id, nguoi, bang, mo_ta, dac_ta, loai)
    values (don_vi, nguoi, bang, '', cu, 'xoa');
  return json_build_object('ok', true, 'loi', '[]'::json);
end
$$;

revoke all on function sinh_khung.tao_chay(text[], boolean), sinh_tao.dac_ta(text),
  sinh_tao.sua(text, jsonb, text, boolean), sinh_tao.xoa(text, text) from public;
grant execute on function sinh_khung.tao_chay(text[], boolean) to moc_studio;
alter function sinh_tao.dac_ta(text) owner to moc_studio;
alter function sinh_tao.sua(text, jsonb, text, boolean) owner to moc_studio;
alter function sinh_tao.xoa(text, text) owner to moc_studio;
grant execute on function sinh_tao.dac_ta(text), sinh_tao.sua(text, jsonb, text, boolean), sinh_tao.xoa(text, text)
  to tenant_admin;
