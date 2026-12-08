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

-- Luật cột cho ứng dụng tạo từ mô tả (#663): giá trị mặc định, giới hạn số, ngày sau một ngày khác, chọn nhiều,
-- liên kết sang bảng khác của cùng đơn vị. Đặc tả vẫn "phien_ban": 1, các khóa mới đều tùy chọn.
--
-- Giữ mô hình tin cậy của 1792281604800_sinh_tao: hàm tự dựng lệnh từ đặc tả có cấu trúc, tên theo regex, giá trị
-- qua format %I/%L hay đã kiểm là số JSON, không nhận SQL. Phần kiểm và dựng một cột tách thành sinh_khung.tao_cot,
-- phần báo cáo, mẫu in thành sinh_khung.tao_phu, để hàm sửa (#662) dùng lại.
--
-- OpenAPI của PostgREST không có CHECK, nên cột có luật thì chú thích cột thêm một dòng "luat: {json}" ngay sau dòng
-- "en: …"; /sinh (apps/sinh/public/openapi.js note()) bỏ dòng đó khỏi gợi ý. xem_truoc mang cùng thông tin dạng JSON
-- Schema: default, minimum, maximum, items.enum, uniqueItems, minItems; x-moc-range ở gốc như schema-form.js.

-- Mảng không có phần tử trùng hay null; dùng trong CHECK của cột chọn nhiều nên vai người dùng cần EXECUTE (mặc định
-- của PUBLIC)
create function sinh_khung.khong_trung(x text[]) returns boolean
language sql immutable strict set search_path = pg_catalog, pg_temp
as $$ select cardinality(x) = (select count(distinct e) from unnest(x) e) $$;

-- Như tao_chu_thich(nhan, goi_y), thêm một dòng (luật, duyệt) ngay sau dòng "en: …"
create function sinh_khung.tao_chu_thich(nhan jsonb, goi_y jsonb, dong text) returns text
language sql immutable set search_path = pg_catalog, pg_temp
as $$
  select (nhan ->> 'vi')
         || case when coalesce(nhan ->> 'en', '') <> '' then E'\nen: ' || (nhan ->> 'en') else '' end
         || coalesce(E'\n' || dong, '')
         || case when jsonb_typeof(goi_y) = 'string' and goi_y #>> '{}' <> '' then E'\n' || (goi_y #>> '{}') else '' end
$$;

-- Số JSON; nguyen thì phải là số nguyên vừa bigint. Đúng thì mảng rỗng
create function sinh_khung.tao_kiem_so(duong text, x jsonb, nguyen boolean) returns jsonb
language plpgsql immutable set search_path = pg_catalog, pg_temp
as $$
begin
  if jsonb_typeof(x) is distinct from 'number' then
    return sinh_khung.tao_loi(duong, 'kieu_sai', 'Phải là số');
  end if;
  if nguyen and ((x #>> '{}')::numeric <> trunc((x #>> '{}')::numeric)
                 or (x #>> '{}')::numeric not between -9223372036854775808 and 9223372036854775807) then
    return sinh_khung.tao_loi(duong, 'kieu_sai', 'Phải là số nguyên');
  end if;
  return '[]';
end
$$;

-- Đơn vị đã tạo bảng sinh.<bang> qua tao (dòng sổ mới nhất của bảng đó); null nếu bảng không còn
create function sinh_khung.tao_chu(bang text) returns uuid
language sql stable set search_path = pg_catalog, pg_temp
as $$
  select t.tenant_id from sinh_khung.tao_lan t
   where t.bang = $1 and to_regclass('sinh.' || quote_ident($1)) is not null
   order by t.id desc limit 1
$$;

-- Số bảng đơn vị đã tạo trong 24 giờ (hạn mức toi_da_moi_ngay)
create function sinh_khung.tao_dem(don_vi uuid) returns bigint
language sql stable set search_path = pg_catalog, pg_temp
as $$ select count(*) from sinh_khung.tao_lan where tenant_id = $1 and luc > now() - interval '24 hours' $$;

-- Kiểm và dựng một cột của đặc tả (dùng chung cho tao, sua). d: đường của cột trong đặc tả (cot[2]); cac_cot: {tên:
-- kiểu} mọi cột của đặc tả (cho sau_cot); don_vi: đơn vị gọi (cho lien_ket). Kiểu hay lựa chọn sai thì chỉ trả
-- {loi}; còn lại trả thêm: ten, kieu, dinh_nghia (định nghĩa cột cho create table / add column), kieu_sql, not_null,
-- mac_dinh (biểu thức default), lua_chon, khong_trung, rang_buoc {tên: mệnh đề}, them {lệnh trên bảng khác: thao
-- tác}, chu_thich, p (JSON Schema cho xem_truoc), khoang ([cột trước, cột này] cho x-moc-range).
create function sinh_khung.tao_cot(bang text, d text, c jsonb, cac_cot jsonb, don_vi uuid) returns jsonb
language plpgsql stable set search_path = pg_catalog, pg_temp
as $$
declare
  loi jsonb;
  e jsonb;
  ten text := coalesce(c ->> 'ten', '');
  kieu text := c ->> 'kieu';
  bat boolean := coalesce(c -> 'bat_buoc' = 'true'::jsonb, false);
  n integer := 200;
  k integer;
  so integer;
  r jsonb;                                    -- lua_chon
  v jsonb := c -> 'mac_dinh';
  x text;
  kieu_sql text;
  mac_dinh text;
  p jsonb;
  luat jsonb := '{}';
  rb jsonb := '{}';
  them jsonb := '{}';
  khoang jsonb;
  dich regclass;
  chu_thich text;
begin
  if jsonb_typeof(c) is distinct from 'object' then
    return jsonb_build_object('loi', sinh_khung.tao_loi(d, 'kieu_sai', 'Mỗi cột là một đối tượng'));
  end if;
  loi := sinh_khung.tao_kiem_ten(d || '.ten', c -> 'ten', array['id', 'tenant_id', 'created_by', 'created_at']);
  if jsonb_typeof(c -> 'nhan') is distinct from 'object' then
    loi := loi || sinh_khung.tao_loi(d || '.nhan', 'thieu', 'Chưa có nhãn {vi, en}');
  else
    loi := loi || sinh_khung.tao_kiem_chu(d || '.nhan.vi', c #> '{nhan,vi}', 1, 80)
               || sinh_khung.tao_kiem_chu(d || '.nhan.en', c #> '{nhan,en}', 0, 80);
  end if;
  loi := loi || sinh_khung.tao_kiem_chu(d || '.goi_y', c -> 'goi_y', 0, 300);
  if kieu in ('mot_lua_chon', 'nhieu_lua_chon') then
    r := c -> 'lua_chon';
    if jsonb_typeof(r) is distinct from 'array' or jsonb_array_length(r) not between 2 and 30 then
      loi := loi || sinh_khung.tao_loi(d || '.lua_chon', 'lua_chon_sai', 'Cần từ 2 đến 30 lựa chọn');
      r := null;
    else
      select count(*), count(distinct y) into k, so from jsonb_array_elements(r) as u(y);
      if k <> so then
        loi := loi || sinh_khung.tao_loi(d || '.lua_chon', 'lua_chon_sai', 'Có lựa chọn trùng nhau');
      end if;
      for k in 0 .. jsonb_array_length(r) - 1 loop
        loi := loi || sinh_khung.tao_kiem_chu(format('%s.lua_chon[%s]', d, k), r -> k, 1, 60);
        if octet_length(r ->> k) > 63 then           -- giới hạn nhãn enum của PostgreSQL
          loi := loi || sinh_khung.tao_loi(format('%s.lua_chon[%s]', d, k), 'qua_dai',
                                           'Mỗi lựa chọn tối đa 63 byte (khoảng 20–30 chữ có dấu)');
        end if;
      end loop;
    end if;
  end if;

  case kieu
    when 'chu_ngan' then
      if c ? 'do_dai_toi_da' then
        if jsonb_typeof(c -> 'do_dai_toi_da') <> 'number' or (c ->> 'do_dai_toi_da')::numeric not between 1 and 200
           or (c ->> 'do_dai_toi_da')::numeric <> trunc((c ->> 'do_dai_toi_da')::numeric) then
          loi := loi || sinh_khung.tao_loi(d || '.do_dai_toi_da', 'kieu_sai', 'Độ dài tối đa là số nguyên 1–200');
        else
          n := (c ->> 'do_dai_toi_da')::integer;
        end if;
      end if;
      kieu_sql := format('varchar(%s)', n);
      p := jsonb_build_object('format', 'character varying', 'type', 'string', 'maxLength', n);
    when 'chu_dai' then             -- maxLength > 200 thì schema-form.js vẽ ô nhiều dòng
      n := 4000;
      kieu_sql := 'varchar(4000)';
      p := jsonb_build_object('format', 'character varying', 'type', 'string', 'maxLength', 4000);
    when 'so_nguyen' then
      kieu_sql := 'bigint';
      p := jsonb_build_object('format', 'int64', 'type', 'integer');     -- PostgREST ghi bigint là int64
    when 'so_thuc' then
      kieu_sql := 'numeric';
      p := jsonb_build_object('format', 'numeric', 'type', 'number');
    when 'dung_sai' then
      kieu_sql := 'boolean';
      bat := true;
      mac_dinh := 'false';
      p := jsonb_build_object('default', false, 'format', 'boolean', 'type', 'boolean');
    when 'ngay' then
      kieu_sql := 'date';
      p := jsonb_build_object('format', 'date', 'type', 'string');
    when 'ngay_gio' then
      kieu_sql := 'timestamptz';
      p := jsonb_build_object('format', 'timestamp with time zone', 'type', 'string');
    when 'mot_lua_chon' then
      if r is not null then
        kieu_sql := format('sinh.%I', bang || '_' || ten);
        p := jsonb_build_object('enum', r, 'format', 'sinh.' || bang || '_' || ten, 'type', 'string');
      end if;
    when 'nhieu_lua_chon' then      -- text[]: thêm lựa chọn chỉ đổi CHECK, không cần kiểu riêng
      if r is not null then
        kieu_sql := 'text[]';
        p := jsonb_build_object('format', 'text[]', 'items', jsonb_build_object('enum', r, 'type', 'string'),
                                'type', 'array', 'uniqueItems', true)
             || case when bat then '{"minItems": 1}'::jsonb else '{}' end;
        luat := jsonb_build_object('kieu', kieu, 'lua_chon', r);
        rb := jsonb_build_object(ten || '_lua_chon', format(
                'check (%I <@ array[%s]::text[] and sinh_khung.khong_trung(%I)%s)', ten,
                (select string_agg(format('%L', y), ', ' order by o)
                   from jsonb_array_elements_text(r) with ordinality as u(y, o)),
                ten, case when bat then format(' and cardinality(%I) > 0', ten) else '' end));
      end if;
    when 'lien_ket' then
      -- khóa ngoại kép (tenant_id, cột) → (tenant_id, id): cot_chuan ép tenant_id theo token, nên dòng chỉ trỏ được
      -- tới dòng cùng đơn vị dù kiểm khóa ngoại chạy bằng chủ bảng (vượt RLS)
      x := c ->> 'bang_lien_ket';
      kieu_sql := 'bigint';
      p := jsonb_build_object('format', 'int64', 'type', 'integer');
      luat := jsonb_build_object('kieu', kieu, 'bang_lien_ket', x);
      if jsonb_typeof(c -> 'bang_lien_ket') is distinct from 'string' then
        loi := loi || sinh_khung.tao_loi(d || '.bang_lien_ket', 'thieu', 'Chưa chọn ứng dụng để liên kết');
      elsif x = bang or sinh_khung.tao_chu(x) is distinct from don_vi then
        loi := loi || sinh_khung.tao_loi(d || '.bang_lien_ket', 'bang_khong_co',
                                         format('Không có ứng dụng "%s" khác do đơn vị tạo để liên kết', x));
      else
        dich := format('sinh.%I', x)::regclass;
        if not exists (select 1 from pg_index i where i.indrelid = dich and i.indisunique and i.indpred is null
                          and i.indexprs is null and i.indnkeyatts = 2
                          and (select array_agg(a.attname::text order by a.attname) from pg_attribute a
                                where a.attrelid = dich and a.attnum = any(i.indkey)) = array['id', 'tenant_id']) then
          them := jsonb_build_object(format('alter table sinh.%I add unique (tenant_id, id)', x),
                                     format('Thêm khóa (tenant_id, id) cho sinh.%s để liên kết', x));
        end if;
        rb := jsonb_build_object(ten || '_lien_ket',
                                 format('foreign key (tenant_id, %I) references sinh.%I (tenant_id, id)', ten, x));
      end if;
    else
      loi := loi || sinh_khung.tao_loi(d || '.kieu', 'kieu_sai', format('Kiểu "%s" chưa hỗ trợ', coalesce(kieu, '')));
  end case;
  if p is null then
    return jsonb_build_object('loi', loi);
  end if;

  if v is not null then
    x := v #>> '{}';
    e := case
      when kieu in ('nhieu_lua_chon', 'lien_ket') then
        sinh_khung.tao_loi(d || '.mac_dinh', 'khong_ap_dung', 'Ô chọn nhiều, ô liên kết không có giá trị mặc định')
      when kieu in ('chu_ngan', 'chu_dai') then sinh_khung.tao_kiem_chu(d || '.mac_dinh', v, 0, n, kieu = 'chu_dai')
      when kieu in ('so_nguyen', 'so_thuc') then sinh_khung.tao_kiem_so(d || '.mac_dinh', v, kieu = 'so_nguyen')
      when kieu = 'dung_sai' and jsonb_typeof(v) = 'boolean' then '[]'
      when kieu = 'dung_sai' then sinh_khung.tao_loi(d || '.mac_dinh', 'kieu_sai', 'Phải là đúng hoặc sai')
      when kieu = 'ngay' and jsonb_typeof(v) = 'string'
           and (x = 'hom_nay' or (x ~ '^\d{4}-\d{2}-\d{2}$' and pg_input_is_valid(x, 'date'))) then '[]'
      when kieu = 'ngay' then sinh_khung.tao_loi(d || '.mac_dinh', 'kieu_sai', 'Ngày dạng YYYY-MM-DD hoặc "hom_nay"')
      when kieu = 'ngay_gio' and v = '"bay_gio"' then '[]'
      when kieu = 'ngay_gio' then sinh_khung.tao_loi(d || '.mac_dinh', 'kieu_sai', 'Ngày giờ chỉ nhận "bay_gio"')
      when jsonb_typeof(v) = 'string' and r @> jsonb_build_array(v) then '[]'
      else sinh_khung.tao_loi(d || '.mac_dinh', 'lua_chon_sai', 'Mặc định phải là một trong các lựa chọn')
    end;
    loi := loi || e;
    if e = '[]' then
      mac_dinh := case
        -- hôm nay theo giờ Việt Nam: múi giờ của CSDL là UTC, current_date lệch ngày từ 0 giờ tới 7 giờ sáng
        when x = 'hom_nay' and kieu = 'ngay' then '((now() at time zone ''Asia/Ho_Chi_Minh'')::date)'
        when kieu = 'ngay' then format('%L::date', x)
        when kieu = 'ngay_gio' then 'now()'
        when kieu in ('so_nguyen', 'so_thuc', 'dung_sai') then format('(%s)', x)   -- đã kiểm là số, đúng/sai JSON
        else format('%L', x) end;
      p := p || jsonb_build_object('default', v);
      luat := luat || jsonb_build_object('mac_dinh', v);
    end if;
  end if;

  if c ? 'toi_thieu' or c ? 'toi_da' then
    if kieu not in ('so_nguyen', 'so_thuc') then
      loi := loi || sinh_khung.tao_loi(d || case when c ? 'toi_thieu' then '.toi_thieu' else '.toi_da' end,
                                       'khong_ap_dung', 'Giới hạn nhỏ nhất, lớn nhất chỉ cho ô số');
    else
      e := case when c ? 'toi_thieu'
                then sinh_khung.tao_kiem_so(d || '.toi_thieu', c -> 'toi_thieu', kieu = 'so_nguyen') else '[]' end
           || case when c ? 'toi_da'
                   then sinh_khung.tao_kiem_so(d || '.toi_da', c -> 'toi_da', kieu = 'so_nguyen') else '[]' end;
      if e <> '[]' then
        loi := loi || e;
      elsif (c ->> 'toi_thieu')::numeric > (c ->> 'toi_da')::numeric then
        loi := loi || sinh_khung.tao_loi(d || '.toi_da', 'ngoai_khoang', 'Giới hạn lớn nhất nhỏ hơn giới hạn nhỏ nhất');
      else
        rb := rb || jsonb_build_object(ten || '_gioi_han', format('check (%s)', array_to_string(array[
                case when c ? 'toi_thieu' then format('%I >= (%s)', ten, c ->> 'toi_thieu') end,
                case when c ? 'toi_da' then format('%I <= (%s)', ten, c ->> 'toi_da') end], ' and ')));
        p := p || jsonb_strip_nulls(jsonb_build_object('minimum', c -> 'toi_thieu', 'maximum', c -> 'toi_da'));
        luat := luat || jsonb_strip_nulls(jsonb_build_object('toi_thieu', c -> 'toi_thieu', 'toi_da', c -> 'toi_da'));
        if mac_dinh is not null and ((c ->> 'mac_dinh')::numeric < (c ->> 'toi_thieu')::numeric
                                     or (c ->> 'mac_dinh')::numeric > (c ->> 'toi_da')::numeric) then
          loi := loi || sinh_khung.tao_loi(d || '.mac_dinh', 'ngoai_khoang', 'Giá trị mặc định nằm ngoài giới hạn');
        end if;
      end if;
    end if;
  end if;

  if c ? 'sau_cot' then
    x := c ->> 'sau_cot';
    if kieu not in ('ngay', 'ngay_gio') then
      loi := loi || sinh_khung.tao_loi(d || '.sau_cot', 'khong_ap_dung', 'Chỉ ô ngày, ngày giờ có luật "sau ô khác"');
    elsif jsonb_typeof(c -> 'sau_cot') <> 'string' or x = ten or coalesce(cac_cot ->> x, '') not in ('ngay', 'ngay_gio')
    then
      loi := loi || sinh_khung.tao_loi(d || '.sau_cot', 'cot_khong_co',
                                       'Chọn một ô ngày hay ngày giờ khác của ứng dụng');
    else
      rb := rb || jsonb_build_object(ten || '_sau_cot',
                                     format('check (%I is null or %I is null or %I >= %I)', ten, x, ten, x));
      khoang := jsonb_build_array(x, ten);
      luat := luat || jsonb_build_object('sau_cot', x);
    end if;
  end if;

  if c -> 'khong_trung' = 'true'::jsonb and kieu in ('dung_sai', 'chu_dai', 'nhieu_lua_chon') then
    loi := loi || sinh_khung.tao_loi(d || '.khong_trung', 'kieu_sai',
                                     'Ô đúng/sai, chữ dài, chọn nhiều không đặt không trùng');
  end if;
  if jsonb_typeof(c -> 'nhan') = 'object' then
    chu_thich := sinh_khung.tao_chu_thich(c -> 'nhan', c -> 'goi_y',
                                         case when luat <> '{}' then 'luat: ' || luat::text end);
    p := p || jsonb_build_object('description', chu_thich);
  end if;
  return jsonb_build_object(
    'loi', loi, 'ten', ten, 'kieu', kieu, 'kieu_sql', kieu_sql, 'not_null', bat, 'mac_dinh', mac_dinh,
    'dinh_nghia', format('%I %s%s%s', ten, kieu_sql, case when bat then ' not null' else '' end,
                         coalesce(' default ' || mac_dinh, '')),
    'lua_chon', r, 'khong_trung', coalesce(c -> 'khong_trung' = 'true'::jsonb, false), 'rang_buoc', rb,
    'them', them, 'chu_thich', chu_thich, 'p', p, 'khoang', khoang);
end
$$;

-- Báo cáo, mẫu in của đặc tả (dùng chung cho tao, sua). kieu_cot: {tên cột: kiểu}. Trả {loi, bao_cao: [lệnh],
-- mau_in: [lệnh], thao_tac}
create function sinh_khung.tao_phu(bang text, dac_ta jsonb, kieu_cot jsonb) returns jsonb
language plpgsql stable set search_path = pg_catalog, pg_temp
as $$
declare
  loi jsonb := '[]';
  bao_cao text[] := '{}';
  mau_in text[] := '{}';
  thao_tac text[] := '{}';
  r jsonb;
  c jsonb;
  d text;
  v text;
  i integer;
begin
  -- Báo cáo: nhóm theo cột lựa chọn hay ngày, đếm hoặc tổng, trung bình một cột số
  r := coalesce(dac_ta -> 'bao_cao', '[]');
  if jsonb_typeof(r) <> 'array' or jsonb_array_length(r) > 5 then
    loi := loi || sinh_khung.tao_loi('bao_cao', 'kieu_sai', 'Tối đa 5 báo cáo');
    r := '[]';
  end if;
  for i in 0 .. jsonb_array_length(r) - 1 loop
    c := r -> i;
    d := format('bao_cao[%s]', i);
    if jsonb_typeof(c) <> 'object' then
      loi := loi || sinh_khung.tao_loi(d, 'kieu_sai', 'Mỗi báo cáo là một đối tượng');
      continue;
    end if;
    loi := loi || sinh_khung.tao_kiem_chu(d || '.ten', c -> 'ten', 1, 80);
    if coalesce(kieu_cot ->> (c ->> 'nhom'), '') not in ('mot_lua_chon', 'ngay', 'ngay_gio') then
      loi := loi || sinh_khung.tao_loi(d || '.nhom', 'cot_khong_co', 'Nhóm theo một cột lựa chọn, ngày hay ngày giờ');
    end if;
    v := coalesce(c ->> 'phep_tinh', 'đếm');
    if v not in ('đếm', 'tổng', 'trung bình') then
      loi := loi || sinh_khung.tao_loi(d || '.phep_tinh', 'kieu_sai', 'Phép tính là đếm, tổng hay trung bình');
    elsif v <> 'đếm' and coalesce(kieu_cot ->> (c ->> 'cot_so'), '') not in ('so_nguyen', 'so_thuc') then
      loi := loi || sinh_khung.tao_loi(d || '.cot_so', 'cot_khong_co', 'Tổng, trung bình cần một cột số');
    end if;
    if coalesce(c ->> 'kieu_hien', 'cột') not in ('bảng', 'cột', 'tròn') then
      loi := loi || sinh_khung.tao_loi(d || '.kieu_hien', 'kieu_sai', 'Kiểu hiện là bảng, cột hay tròn');
    end if;
    bao_cao := bao_cao || format('insert into sinh.bao_cao (ten, bang, nhom, phep_tinh, cot_so, kieu_hien)'
                                 ' values (%L, %L, %L, %L, %L, %L)', c ->> 'ten', bang, c ->> 'nhom', v,
                                 case when v = 'đếm' then null else c ->> 'cot_so' end,
                                 coalesce(c ->> 'kieu_hien', 'cột'));
    thao_tac := thao_tac || format('Thêm báo cáo «%s»', c ->> 'ten');
  end loop;

  -- Mẫu in: chữ thuần, {{cot}} phải là cột có thật (sinh_print.py)
  r := coalesce(dac_ta -> 'mau_in', '[]');
  if jsonb_typeof(r) <> 'array' or jsonb_array_length(r) > 3 then
    loi := loi || sinh_khung.tao_loi('mau_in', 'kieu_sai', 'Tối đa 3 mẫu in');
    r := '[]';
  end if;
  for i in 0 .. jsonb_array_length(r) - 1 loop
    c := r -> i;
    d := format('mau_in[%s]', i);
    if jsonb_typeof(c) <> 'object' then
      loi := loi || sinh_khung.tao_loi(d, 'kieu_sai', 'Mỗi mẫu in là một đối tượng');
      continue;
    end if;
    loi := loi || sinh_khung.tao_kiem_chu(d || '.ten', c -> 'ten', 1, 80)
               || sinh_khung.tao_kiem_chu(d || '.noi_dung', c -> 'noi_dung', 1, 20000, true);
    for v in select m[1] from regexp_matches(coalesce(c ->> 'noi_dung', ''), '\{\{\s*([a-z_][a-z0-9_]*)\s*\}\}', 'g') m
    loop
      if not (kieu_cot ? v or v in ('id', 'created_at')) then
        loi := loi || sinh_khung.tao_loi(d || '.noi_dung', 'cot_khong_co',
                                         format('Không có cột "%s" cho {{%s}}', v, v));
      end if;
    end loop;
    mau_in := mau_in || format('insert into sinh.mau_in (ten, bang, noi_dung) values (%L, %L, %L)',
                               c ->> 'ten', bang, c ->> 'noi_dung');
    thao_tac := thao_tac || format('Thêm mẫu in «%s»', c ->> 'ten');
  end loop;
  return jsonb_build_object('loi', loi, 'bao_cao', to_jsonb(bao_cao), 'mau_in', to_jsonb(mau_in),
                            'thao_tac', to_jsonb(thao_tac));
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

  phu := sinh_khung.tao_phu(bang, dac_ta, kieu_cot);
  loi := loi || (phu -> 'loi');
  if jsonb_array_length(loi) > 0 then
    return json_build_object('ok', false, 'loi', loi);
  end if;

  -- unique (tenant_id, id): đích của liên kết từ bảng khác (#663)
  lenh := lenh || format('create table sinh.%I (%s)', bang, array_to_string(cot_sql, ', '))
               || format('comment on table sinh.%I is %L', bang,
                         sinh_khung.tao_chu_thich(dac_ta -> 'nhan', dac_ta -> 'gioi_thieu'))
               || format('alter table sinh.%I add unique (tenant_id, id)', bang);
  thao_tac := thao_tac || format('Tạo bảng sinh.%s (%s cột)', bang, array_length(khoa, 1) - 1) || thao_tac_sau
              || array(select jsonb_array_elements_text(phu -> 'thao_tac'));
  tat_ca := lenh || sau || array(select jsonb_array_elements_text(phu -> 'bao_cao'))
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
      'description', sinh_khung.tao_chu_thich(dac_ta -> 'nhan', dac_ta -> 'gioi_thieu'),
      'required', to_json(bat_buoc),
      'properties', (select json_object_agg(k, g::json order by o)
                       from unnest(khoa, gia_tri) with ordinality as u(k, g, o)),
      'type', 'object',
      'x-moc-range', case when khoang <> '[]' then khoang::json end),
    'loi', '[]'::json));
end
$$;

revoke all on function sinh_khung.tao_chu_thich(jsonb, jsonb, text), sinh_khung.tao_kiem_so(text, jsonb, boolean),
  sinh_khung.tao_chu(text), sinh_khung.tao_dem(uuid), sinh_khung.tao_cot(text, text, jsonb, jsonb, uuid),
  sinh_khung.tao_phu(text, jsonb, jsonb) from public;
grant execute on function sinh_khung.tao_chu_thich(jsonb, jsonb, text), sinh_khung.tao_kiem_so(text, jsonb, boolean),
  sinh_khung.tao_chu(text), sinh_khung.tao_dem(uuid), sinh_khung.tao_cot(text, text, jsonb, jsonb, uuid),
  sinh_khung.tao_phu(text, jsonb, jsonb) to moc_studio;
