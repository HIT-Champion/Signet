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

-- Trợ lý tạo ứng dụng (#661): nháp hội thoại để quản trị đơn vị mai quay lại làm tiếp, và danh sách bảng đơn vị đã
-- tạo (công cụ ung_dung_da_co của svc-files). Trang gọi POST /rest/v1/rpc/nhap_* (Content-Profile: sinh_tao) bằng
-- chính token của mình, như rpc/tao.
--
-- Cùng mô hình tin cậy với sinh_tao.tao (1792281604800_sinh_tao): bảng nháp ở sinh_khung, schema PostgREST không mở,
-- chỉ moc_studio đọc ghi; hàm SECURITY DEFINER chủ moc_studio, EXECUTE chỉ cho tenant_admin. Mọi hàm lấy đơn vị và
-- người từ claim của token, chỉ thấy nháp của đúng (đơn vị, người) đó; lỗi trả {ok: false, loi: [{duong, ma,
-- thong_bao}]} như tao.

create table sinh_khung.tro_ly_nhap (
  id uuid primary key default gen_random_uuid(),
  tenant_id uuid not null,
  nguoi text not null,
  tao_luc timestamptz not null default now(),
  cap_nhat timestamptz not null default now(),
  tieu_de text not null check (char_length(tieu_de) between 1 and 120),
  lich_su jsonb not null,
  dac_ta jsonb,
  bang text
);
create index tro_ly_nhap_nguoi on sinh_khung.tro_ly_nhap (tenant_id, nguoi, cap_nhat desc);
grant select, insert, update, delete on sinh_khung.tro_ly_nhap to moc_studio;

-- Lưu nháp: id null thì thêm (tối đa 20 nháp mỗi người), có id thì ghi đè nháp đó của chính người gọi. Kiểm như
-- POST /api/sinh/tu-van nhận: lich_su 1–40 lượt {vai: nguoi|tro_ly, noi_dung: 1–4000 ký tự}; dac_ta là đối tượng tới
-- 80 000 ký tự; bang là tên bảng đã tạo từ nháp. Tham số đều có mặc định vì PostgreSQL bắt mọi tham số sau một tham số
-- có mặc định cũng phải có; thiếu tiêu đề, lịch sử thì báo lỗi như sai dạng.
create function sinh_tao.nhap_luu(id uuid default null, tieu_de text default null, lich_su jsonb default null,
                                  dac_ta jsonb default null, bang text default null) returns json
language plpgsql security definer set search_path = pg_catalog, pg_temp
as $$
#variable_conflict use_column
declare
  don_vi uuid := nullif(sinh_khung.claim('x-hasura-tenant-id'), '')::uuid;
  ai text := nullif(sinh_khung.claim('x-hasura-user-id'), '');
  tieu text := regexp_replace(btrim(coalesce(nhap_luu.tieu_de, '')), '\s+', ' ', 'g');   -- một dòng
  loi jsonb := '[]';
  t jsonb;
  i integer;
  ma uuid;
begin
  if don_vi is null or ai is null then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('', 'thieu_don_vi',
                             'Token không có đơn vị hay người dùng'));
  end if;
  loi := loi || sinh_khung.tao_kiem_chu('tieu_de', to_jsonb(tieu), 1, 120);
  if jsonb_typeof(nhap_luu.lich_su) is distinct from 'array'
     or jsonb_array_length(nhap_luu.lich_su) not between 1 and 40 then
    loi := loi || sinh_khung.tao_loi('lich_su', 'kieu_sai', 'Lịch sử là mảng 1–40 lượt');
  else
    for i in 0 .. jsonb_array_length(nhap_luu.lich_su) - 1 loop
      t := nhap_luu.lich_su -> i;
      if jsonb_typeof(t) <> 'object' then          -- jsonb_object_keys báo lỗi với giá trị không phải đối tượng
        loi := loi || sinh_khung.tao_loi(format('lich_su[%s]', i), 'kieu_sai',
                                         'Mỗi lượt là {vai: nguoi hay tro_ly, noi_dung}');
      elsif coalesce(t ->> 'vai', '') not in ('nguoi', 'tro_ly')
            or exists (select 1 from jsonb_object_keys(t) k where k not in ('vai', 'noi_dung')) then
        loi := loi || sinh_khung.tao_loi(format('lich_su[%s]', i), 'kieu_sai',
                                         'Mỗi lượt là {vai: nguoi hay tro_ly, noi_dung}');
      else
        loi := loi || sinh_khung.tao_kiem_chu(format('lich_su[%s].noi_dung', i), t -> 'noi_dung', 1, 4000, true);
      end if;
    end loop;
  end if;
  if nhap_luu.dac_ta is not null and jsonb_typeof(nhap_luu.dac_ta) <> 'null' then
    if jsonb_typeof(nhap_luu.dac_ta) <> 'object' then
      loi := loi || sinh_khung.tao_loi('dac_ta', 'kieu_sai', 'Đặc tả là một đối tượng');
    elsif char_length(nhap_luu.dac_ta::text) > 80000 then
      loi := loi || sinh_khung.tao_loi('dac_ta', 'qua_dai', 'Đặc tả dài quá 80 000 ký tự');
    end if;
  end if;
  if nhap_luu.bang is not null then
    loi := loi || sinh_khung.tao_kiem_ten('bang', to_jsonb(nhap_luu.bang), '{}');
  end if;
  if jsonb_array_length(loi) > 0 then
    return json_build_object('ok', false, 'loi', loi);
  end if;

  -- hai lần lưu cùng lúc của một người không cùng lọt hạn mức
  perform pg_advisory_xact_lock(hashtextextended('sinh_nhap:' || don_vi::text || ':' || ai, 0));
  if nhap_luu.id is null then
    if (select count(*) from sinh_khung.tro_ly_nhap n where n.tenant_id = don_vi and n.nguoi = ai) >= 20 then
      return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('', 'qua_han_muc',
                               'Mỗi người giữ tối đa 20 nháp; xóa bớt nháp cũ'));
    end if;
    insert into sinh_khung.tro_ly_nhap (tenant_id, nguoi, tieu_de, lich_su, dac_ta, bang)
      values (don_vi, ai, tieu, nhap_luu.lich_su, nullif(nhap_luu.dac_ta, 'null'::jsonb), nhap_luu.bang)
      returning id into ma;
  else
    update sinh_khung.tro_ly_nhap n
       set tieu_de = tieu, lich_su = nhap_luu.lich_su, dac_ta = nullif(nhap_luu.dac_ta, 'null'::jsonb),
           bang = nhap_luu.bang, cap_nhat = now()
     where n.id = nhap_luu.id and n.tenant_id = don_vi and n.nguoi = ai
     returning n.id into ma;
    if ma is null then             -- không có, hay của người khác: như nhau
      return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('id', 'khong_co', 'Không có nháp này'));
    end if;
  end if;
  return json_build_object('ok', true, 'id', ma, 'loi', '[]'::json);
end
$$;

-- Nháp của người gọi, mới sửa trước
create function sinh_tao.nhap_ds() returns json
language plpgsql stable security definer set search_path = pg_catalog, pg_temp
as $$
declare
  don_vi uuid := nullif(sinh_khung.claim('x-hasura-tenant-id'), '')::uuid;
  ai text := nullif(sinh_khung.claim('x-hasura-user-id'), '');
begin
  if don_vi is null or ai is null then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('', 'thieu_don_vi',
                             'Token không có đơn vị hay người dùng'));
  end if;
  return json_build_object('ok', true, 'loi', '[]'::json, 'nhap', coalesce(
    (select json_agg(json_build_object('id', n.id, 'tieu_de', n.tieu_de, 'cap_nhat', n.cap_nhat, 'bang', n.bang)
                     order by n.cap_nhat desc)
       from sinh_khung.tro_ly_nhap n where n.tenant_id = don_vi and n.nguoi = ai), '[]'::json));
end
$$;

create function sinh_tao.nhap_doc(id uuid) returns json
language plpgsql stable security definer set search_path = pg_catalog, pg_temp
as $$
#variable_conflict use_column
declare
  don_vi uuid := nullif(sinh_khung.claim('x-hasura-tenant-id'), '')::uuid;
  ai text := nullif(sinh_khung.claim('x-hasura-user-id'), '');
  nhap json;
begin
  select json_build_object('id', n.id, 'tieu_de', n.tieu_de, 'lich_su', n.lich_su, 'dac_ta', n.dac_ta,
                           'bang', n.bang, 'cap_nhat', n.cap_nhat) into nhap
    from sinh_khung.tro_ly_nhap n where n.id = nhap_doc.id and n.tenant_id = don_vi and n.nguoi = ai;
  if nhap is null then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('id', 'khong_co', 'Không có nháp này'));
  end if;
  return json_build_object('ok', true, 'nhap', nhap, 'loi', '[]'::json);
end
$$;

create function sinh_tao.nhap_xoa(id uuid) returns json
language plpgsql security definer set search_path = pg_catalog, pg_temp
as $$
#variable_conflict use_column
declare
  don_vi uuid := nullif(sinh_khung.claim('x-hasura-tenant-id'), '')::uuid;
  ai text := nullif(sinh_khung.claim('x-hasura-user-id'), '');
begin
  delete from sinh_khung.tro_ly_nhap n where n.id = nhap_xoa.id and n.tenant_id = don_vi and n.nguoi = ai;
  if not found then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('id', 'khong_co', 'Không có nháp này'));
  end if;
  return json_build_object('ok', true, 'loi', '[]'::json);
end
$$;

-- Bảng sinh đơn vị trong token đã tạo và còn tồn tại, mới tạo trước. Tên bảng là chung cả hệ thống: chỉ tính khi lần
-- tạo gần nhất của tên đó là của đơn vị này (bảng đã gỡ rồi đơn vị khác tạo lại cùng tên thì không còn là của mình)
create function sinh_tao.da_tao() returns json
language plpgsql stable security definer set search_path = pg_catalog, pg_temp
as $$
declare don_vi uuid := nullif(sinh_khung.claim('x-hasura-tenant-id'), '')::uuid;
begin
  if don_vi is null then
    return json_build_object('ok', false, 'loi', sinh_khung.tao_loi('', 'thieu_don_vi', 'Token không có đơn vị'));
  end if;
  return json_build_object('ok', true, 'loi', '[]'::json, 'bang', coalesce(
    (select json_agg(json_build_object('bang', l.bang, 'nhan', l.dac_ta #>> '{nhan,vi}',
                                       'gioi_thieu', coalesce(l.dac_ta ->> 'gioi_thieu', ''), 'luc', l.luc)
                     order by l.luc desc)
       from (select distinct on (bang) * from sinh_khung.tao_lan order by bang, luc desc) l
      where l.tenant_id = don_vi and to_regclass(format('sinh.%I', l.bang)) is not null), '[]'::json));
end
$$;

revoke all on function sinh_tao.nhap_luu(uuid, text, jsonb, jsonb, text), sinh_tao.nhap_ds(),
  sinh_tao.nhap_doc(uuid), sinh_tao.nhap_xoa(uuid), sinh_tao.da_tao() from public;
alter function sinh_tao.nhap_luu(uuid, text, jsonb, jsonb, text) owner to moc_studio;
alter function sinh_tao.nhap_ds() owner to moc_studio;
alter function sinh_tao.nhap_doc(uuid) owner to moc_studio;
alter function sinh_tao.nhap_xoa(uuid) owner to moc_studio;
alter function sinh_tao.da_tao() owner to moc_studio;
grant execute on function sinh_tao.nhap_luu(uuid, text, jsonb, jsonb, text), sinh_tao.nhap_ds(),
  sinh_tao.nhap_doc(uuid), sinh_tao.nhap_xoa(uuid), sinh_tao.da_tao() to tenant_admin;

-- PostgREST đang chạy thấy năm hàm mới ngay, không chờ khởi động lại
notify pgrst, 'reload schema';
