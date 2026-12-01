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

-- Tạo ứng dụng sinh từ đặc tả (mô tả → ứng dụng, #637). Quản trị đơn vị mô tả bằng lời, mô hình đề xuất đặc tả
-- app-spec v1; người duyệt bấm tạo thì trang gọi POST /rest/v1/rpc/tao (Content-Profile: sinh_tao) bằng chính token
-- của mình. Chỉ vai tenant_admin có EXECUTE.
--
-- Hàm SECURITY DEFINER, chủ là moc_studio như Studio, nên khung (1792281604400_sinh_khung) gắn đơn vị, RLS, sổ kiểm
-- toán vào bảng mới như mọi bảng khác. Hàm không nhận SQL: tự dựng lệnh từ đặc tả có cấu trúc (kiểu theo danh sách
-- trắng, tên theo regex, giá trị qua format %I/%L) và chỉ tạo kiểu lựa chọn, bảng, ràng buộc không trùng, chú thích,
-- dòng báo cáo, mẫu in. thu = true chạy thật trong giao dịch con rồi hủy, nên xem trước khớp đúng lúc tạo.
--
-- Công tắc (mặc định tắt), hạn mức mỗi đơn vị và sổ các lần tạo nằm ở sinh_khung, schema PostgREST không mở: người
-- dùng không đọc, không sửa được. Hàm phụ cũng ở đó, chỉ moc_studio gọi được.

create table sinh_khung.tao_cai_dat (
  mot boolean primary key default true check (mot),                   -- đúng một dòng
  bat boolean not null default false,
  toi_da_moi_ngay integer not null default 3 check (toi_da_moi_ngay between 0 and 50)
);
insert into sinh_khung.tao_cai_dat default values;
grant select on sinh_khung.tao_cai_dat to moc_studio;

create table sinh_khung.tao_lan (
  id bigint generated always as identity primary key,
  tenant_id uuid not null,
  nguoi text not null,
  luc timestamptz not null default now(),
  bang text not null,
  mo_ta text not null,
  dac_ta jsonb not null
);
create index tao_lan_don_vi on sinh_khung.tao_lan (tenant_id, luc);
grant select, insert on sinh_khung.tao_lan to moc_studio;

-- Một lỗi của đặc tả, dạng mảng để cộng dồn bằng ||
create function sinh_khung.tao_loi(duong text, ma text, thong_bao text) returns jsonb
language sql immutable set search_path = pg_catalog, pg_temp
as $$ select jsonb_build_array(jsonb_build_object('duong', duong, 'ma', ma, 'thong_bao', thong_bao)) $$;

-- Chuỗi chữ: đúng kiểu, độ dài, không ký tự điều khiển (nhiều dòng thì cho xuống dòng, tab). Đúng thì mảng rỗng
create function sinh_khung.tao_kiem_chu(duong text, x jsonb, toi_thieu integer, toi_da integer,
                                        nhieu_dong boolean default false) returns jsonb
language plpgsql immutable set search_path = pg_catalog, pg_temp
as $$
declare s text;
begin
  if x is null or jsonb_typeof(x) = 'null' then
    return case when toi_thieu > 0 then sinh_khung.tao_loi(duong, 'thieu', 'Chưa có giá trị') else '[]' end;
  end if;
  if jsonb_typeof(x) <> 'string' then
    return sinh_khung.tao_loi(duong, 'kieu_sai', 'Phải là chữ');
  end if;
  s := x #>> '{}';
  if char_length(s) < toi_thieu then
    return sinh_khung.tao_loi(duong, 'thieu', format('Cần ít nhất %s ký tự', toi_thieu));
  end if;
  if char_length(s) > toi_da then
    return sinh_khung.tao_loi(duong, 'qua_dai', format('Dài quá %s ký tự', toi_da));
  end if;
  if (case when nhieu_dong then translate(s, E'\n\r\t', '') else s end) ~ '[[:cntrl:]]' then
    return sinh_khung.tao_loi(duong, 'ky_tu_la',
                              case when nhieu_dong then 'Có ký tự điều khiển' else 'Phải nằm trên một dòng' end);
  end if;
  return '[]';
end
$$;

-- Tên bảng, cột: chữ thường không dấu, số, "_" đơn; không từ khóa dành riêng, không tên trong `cam`
create function sinh_khung.tao_kiem_ten(duong text, x jsonb, cam text[]) returns jsonb
language plpgsql stable set search_path = pg_catalog, pg_temp
as $$
declare s text;
begin
  if x is null or jsonb_typeof(x) <> 'string' then
    return sinh_khung.tao_loi(duong, 'thieu', 'Chưa có tên');
  end if;
  s := x #>> '{}';
  if s !~ '^[a-z][a-z0-9]*(_[a-z0-9]+)*$' or char_length(s) not between 2 and 30 then
    return sinh_khung.tao_loi(duong, 'ten_sai',
                              'Tên gồm chữ thường không dấu, số và dấu _, bắt đầu bằng chữ, 2–30 ký tự');
  end if;
  if s = any(cam) or s like 'pg\_%'
     or exists (select 1 from pg_get_keywords() where word = s and catcode in ('R', 'T')) then
    return sinh_khung.tao_loi(duong, 'ten_danh_rieng', format('"%s" là tên dành riêng', s));
  end if;
  return '[]';
end
$$;

-- Chú thích theo cách /sinh đọc (apps/sinh/public/openapi.js note()): dòng đầu nhãn tiếng Việt, dòng "en: …", còn lại
-- là gợi ý
create function sinh_khung.tao_chu_thich(nhan jsonb, goi_y jsonb) returns text
language sql immutable set search_path = pg_catalog, pg_temp
as $$
  select (nhan ->> 'vi')
         || case when coalesce(nhan ->> 'en', '') <> '' then E'\nen: ' || (nhan ->> 'en') else '' end
         || case when jsonb_typeof(goi_y) = 'string' and goi_y #>> '{}' <> '' then E'\n' || (goi_y #>> '{}') else '' end
$$;

create schema sinh_tao;                       -- PostgREST mở sau sinh: /rest/v1/rpc/tao với Content-Profile: sinh_tao
grant usage on schema sinh_tao to tenant_admin;
alter default privileges in schema sinh_tao revoke execute on functions from public;

create function sinh_tao.tao(dac_ta jsonb, mo_ta text default '', thu boolean default true) returns json
language plpgsql security definer set search_path = pg_catalog, pg_temp
as $$
declare
  don_vi uuid := nullif(sinh_khung.claim('x-hasura-tenant-id'), '')::uuid;
  nguoi text := coalesce(sinh_khung.claim('x-hasura-user-id'), '?');
  cai_dat sinh_khung.tao_cai_dat;
  loi jsonb := '[]';
  bang text;
  cot jsonb;
  c jsonb;
  d text;
  ten text;
  kieu text;
  kieu_cot jsonb := '{}';                     -- tên cột → kiểu, để kiểm báo cáo, mẫu in
  n integer;
  v text;
  lenh text[] := '{}';                        -- create type, create table
  sau text[] := '{}';                         -- unique, comment, báo cáo, mẫu in: chạy sau khi khung gắn cột chuẩn
  cot_sql text[] := array['id bigint generated by default as identity primary key'];
  thao_tac text[] := '{}';                   -- kiểu lựa chọn
  thao_tac_sau text[] := '{}';               -- báo cáo, mẫu in
  khoa text[] := array['id'];
  gia_tri json[] := array[json_build_object('description', E'Note:\nThis is a Primary Key.<pk/>',
                                            'format', 'int64', 'type', 'integer')];
  bat_buoc text[] := array['id'];
  p json;
  kieu_sql text;
  i integer;
  r jsonb;
  so_lua_chon integer;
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
  if (select count(*) from sinh_khung.tao_lan where tenant_id = don_vi and luc > now() - interval '24 hours')
     >= cai_dat.toi_da_moi_ngay then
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
  for i in 0 .. jsonb_array_length(cot) - 1 loop
    c := cot -> i;
    d := format('cot[%s]', i);
    if jsonb_typeof(c) <> 'object' then
      loi := loi || sinh_khung.tao_loi(d, 'kieu_sai', 'Mỗi cột là một đối tượng');
      continue;
    end if;
    ten := coalesce(c ->> 'ten', '');
    loi := loi || sinh_khung.tao_kiem_ten(d || '.ten', c -> 'ten',
                                          array['id', 'tenant_id', 'created_by', 'created_at']);
    if kieu_cot ? ten then
      loi := loi || sinh_khung.tao_loi(d || '.ten', 'ten_trung', format('Cột "%s" đã có ở trên', ten));
    end if;
    if jsonb_typeof(c -> 'nhan') is distinct from 'object' then
      loi := loi || sinh_khung.tao_loi(d || '.nhan', 'thieu', 'Chưa có nhãn {vi, en}');
    else
      loi := loi || sinh_khung.tao_kiem_chu(d || '.nhan.vi', c #> '{nhan,vi}', 1, 80)
                 || sinh_khung.tao_kiem_chu(d || '.nhan.en', c #> '{nhan,en}', 0, 80);
    end if;
    loi := loi || sinh_khung.tao_kiem_chu(d || '.goi_y', c -> 'goi_y', 0, 300);
    kieu := c ->> 'kieu';
    p := null;
    case kieu
      when 'chu_ngan' then
        n := 200;
        if c ? 'do_dai_toi_da' then
          if jsonb_typeof(c -> 'do_dai_toi_da') <> 'number' or (c ->> 'do_dai_toi_da')::numeric not between 1 and 200
             or (c ->> 'do_dai_toi_da')::numeric <> trunc((c ->> 'do_dai_toi_da')::numeric) then
            loi := loi || sinh_khung.tao_loi(d || '.do_dai_toi_da', 'kieu_sai', 'Độ dài tối đa là số nguyên 1–200');
          else
            n := (c ->> 'do_dai_toi_da')::integer;
          end if;
        end if;
        kieu_sql := format('varchar(%s)', n);
        p := json_build_object('format', 'character varying', 'type', 'string', 'maxLength', n);
      when 'chu_dai' then           -- maxLength > 200 thì schema-form.js vẽ ô nhiều dòng
        kieu_sql := 'varchar(4000)';
        p := json_build_object('format', 'character varying', 'type', 'string', 'maxLength', 4000);
      when 'so_nguyen' then
        kieu_sql := 'bigint';
        p := json_build_object('format', 'int64', 'type', 'integer');     -- PostgREST ghi bigint là int64
      when 'so_thuc' then
        kieu_sql := 'numeric';
        p := json_build_object('format', 'numeric', 'type', 'number');
      when 'dung_sai' then
        kieu_sql := 'boolean not null default false';
        p := json_build_object('default', false, 'format', 'boolean', 'type', 'boolean');
      when 'ngay' then
        kieu_sql := 'date';
        p := json_build_object('format', 'date', 'type', 'string');
      when 'ngay_gio' then
        kieu_sql := 'timestamptz';
        p := json_build_object('format', 'timestamp with time zone', 'type', 'string');
      when 'mot_lua_chon' then
        r := c -> 'lua_chon';
        if jsonb_typeof(r) is distinct from 'array' or jsonb_array_length(r) not between 2 and 30 then
          loi := loi || sinh_khung.tao_loi(d || '.lua_chon', 'lua_chon_sai', 'Cần từ 2 đến 30 lựa chọn');
        else
          select count(*), count(distinct x) into n, so_lua_chon from jsonb_array_elements(r) as e(x);
          if n <> so_lua_chon then
            loi := loi || sinh_khung.tao_loi(d || '.lua_chon', 'lua_chon_sai', 'Có lựa chọn trùng nhau');
          end if;
          for n in 0 .. jsonb_array_length(r) - 1 loop
            loi := loi || sinh_khung.tao_kiem_chu(format('%s.lua_chon[%s]', d, n), r -> n, 1, 60);
            if octet_length(r ->> n) > 63 then       -- giới hạn nhãn enum của PostgreSQL
              loi := loi || sinh_khung.tao_loi(format('%s.lua_chon[%s]', d, n), 'qua_dai',
                                               'Mỗi lựa chọn tối đa 63 byte (khoảng 20–30 chữ có dấu)');
            end if;
          end loop;
          if jsonb_typeof(dac_ta -> 'bang') = 'string' and jsonb_typeof(c -> 'ten') = 'string'
             and to_regtype(format('sinh.%I', bang || '_' || ten)) is not null then
            loi := loi || sinh_khung.tao_loi(d || '.ten', 'bang_da_co',
                                             format('Đã có kiểu hay bảng sinh.%s_%s; đổi tên cột', bang, ten));
          end if;
          lenh := lenh || format('create type sinh.%I as enum (%s)', bang || '_' || ten,
                                 (select string_agg(format('%L', x), ', ' order by o)
                                    from jsonb_array_elements_text(r) with ordinality as e(x, o)));
          thao_tac := thao_tac || format('Tạo kiểu lựa chọn sinh.%s (%s giá trị)', bang || '_' || ten,
                                         jsonb_array_length(r));
          kieu_sql := format('sinh.%I', bang || '_' || ten);
          p := json_build_object('enum', r, 'format', 'sinh.' || bang || '_' || ten, 'type', 'string');
        end if;
      else
        loi := loi || sinh_khung.tao_loi(d || '.kieu', 'kieu_sai', format('Kiểu "%s" chưa hỗ trợ', coalesce(kieu, '')));
    end case;
    if p is null or ten = '' or kieu_cot ? ten then continue; end if;
    kieu_cot := kieu_cot || jsonb_build_object(ten, kieu);
    if c -> 'bat_buoc' = 'true'::jsonb and kieu <> 'dung_sai' then
      kieu_sql := kieu_sql || ' not null';
    end if;
    if kieu = 'dung_sai' or c -> 'bat_buoc' = 'true'::jsonb then bat_buoc := bat_buoc || ten; end if;
    cot_sql := cot_sql || format('%I %s', ten, kieu_sql);
    if c -> 'khong_trung' = 'true'::jsonb then
      if kieu in ('dung_sai', 'chu_dai') then
        loi := loi || sinh_khung.tao_loi(d || '.khong_trung', 'kieu_sai',
                                         'Cột đúng/sai, chữ dài không đặt không trùng');
      else
        sau := sau || format('alter table sinh.%I add unique (tenant_id, %I)', bang, ten);
      end if;
    end if;
    if jsonb_typeof(c -> 'nhan') = 'object' then
      sau := sau || format('comment on column sinh.%I.%I is %L', bang, ten,
                           sinh_khung.tao_chu_thich(c -> 'nhan', c -> 'goi_y'));
      p := (p::jsonb || jsonb_build_object('description', sinh_khung.tao_chu_thich(c -> 'nhan', c -> 'goi_y')))::json;
    end if;
    khoa := khoa || ten;
    gia_tri := gia_tri || p;
  end loop;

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
    sau := sau || format('insert into sinh.bao_cao (ten, bang, nhom, phep_tinh, cot_so, kieu_hien)'
                         ' values (%L, %L, %L, %L, %L, %L)', c ->> 'ten', bang, c ->> 'nhom', v,
                         case when v = 'đếm' then null else c ->> 'cot_so' end, coalesce(c ->> 'kieu_hien', 'cột'));
    thao_tac_sau := thao_tac_sau || format('Thêm báo cáo «%s»', c ->> 'ten');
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
    sau := sau || format('insert into sinh.mau_in (ten, bang, noi_dung) values (%L, %L, %L)',
                         c ->> 'ten', bang, c ->> 'noi_dung');
    thao_tac_sau := thao_tac_sau || format('Thêm mẫu in «%s»', c ->> 'ten');
  end loop;

  if jsonb_array_length(loi) > 0 then
    return json_build_object('ok', false, 'loi', loi);
  end if;

  lenh := lenh || format('create table sinh.%I (%s)', bang, array_to_string(cot_sql, ', '))
               || format('comment on table sinh.%I is %L', bang,
                         sinh_khung.tao_chu_thich(dac_ta -> 'nhan', dac_ta -> 'gioi_thieu'));
  thao_tac := thao_tac || format('Tạo bảng sinh.%s (%s cột)', bang, array_length(khoa, 1) - 1) || thao_tac_sau;
  tat_ca := lenh || sau;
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
  return json_build_object(
    'ok', true, 'bang', bang, 'duong_dan', '/sinh/#/' || bang, 'thao_tac', to_json(thao_tac),
    'sql', array_to_string(tat_ca, E';\n') || ';',
    'xem_truoc', json_build_object(
      'description', sinh_khung.tao_chu_thich(dac_ta -> 'nhan', dac_ta -> 'gioi_thieu'),
      'required', to_json(bat_buoc),
      'properties', (select json_object_agg(k, g order by o) from unnest(khoa, gia_tri) with ordinality as u(k, g, o)),
      'type', 'object'),
    'loi', '[]'::json);
end
$$;

revoke all on function sinh_khung.tao_loi(text, text, text),
  sinh_khung.tao_kiem_chu(text, jsonb, integer, integer, boolean), sinh_khung.tao_kiem_ten(text, jsonb, text[]),
  sinh_khung.tao_chu_thich(jsonb, jsonb), sinh_tao.tao(jsonb, text, boolean) from public;
grant execute on function sinh_khung.tao_loi(text, text, text),
  sinh_khung.tao_kiem_chu(text, jsonb, integer, integer, boolean), sinh_khung.tao_kiem_ten(text, jsonb, text[]),
  sinh_khung.tao_chu_thich(jsonb, jsonb) to moc_studio;
alter function sinh_tao.tao(jsonb, text, boolean) owner to moc_studio;
grant execute on function sinh_tao.tao(jsonb, text, boolean) to tenant_admin;

-- Ứng dụng cài bằng `moc app` không được lấy schema này
alter table core.apps drop constraint apps_schema_name_check,
  add constraint apps_schema_name_check check (schema_name ~ '^[a-z][a-z0-9_]*$' and char_length(schema_name) <= 50
                                               and schema_name not in ('core', 'office', 'personal', 'public',
                                                                       'moc_app', 'sinh', 'sinh_khung', 'sinh_tao'));
