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

-- Văn bản đi: văn bản chính là PDF người soạn tải lên (dòng office.document_files vai trò `main`), `body` không còn
-- dựng PDF. Thay văn bản chính chỉ bằng cách chèn `main` mới: trigger đổi `main` cũ thành `draft` (lịch sử, tệp giữ
-- nguyên) và đặt `version` = phiên bản lớn nhất của văn bản + 1, nên không ai phải xóa hay sửa dòng cũ. Chỉ thay được
-- khi văn bản còn `draft`, `returned`: bản người ký đã duyệt không bị đổi sau lưng. Tệp phải là PDF theo
-- core.files.mime_type (svc-files nhận diện từ nội dung lúc tải lên). Văn bản đến không đổi. Lỗi mang tên trigger ở đầu
-- câu (như documents_recipient_units) để giao diện, svc-workflow dịch thành câu dễ hiểu.

-- Trước đây người soạn chèn thẳng `draft` (tệp dự thảo đính kèm), chưa từng là văn bản chính; từ nay `draft` trên văn
-- bản đi luôn là `main` cũ, nên đổi các dòng cũ thành `attachment`. Chỉ văn bản còn sửa được (`draft`, `returned`);
-- bản đã trình, đã phát hành giữ nguyên như lúc người ký thấy. Chạy trước khi tạo trigger dưới (trigger đó chỉ bắt
-- INSERT). UPDATE chỉ đổi `role` nên document_files_sealed (bắt UPDATE OF tenant_id, document_id, file_id) không chạy;
-- document_files_hot_only chỉ bắt INSERT nên tệp đã sang kho lạnh không chặn; trigger audit ghi người làm là migration.
set local moc.actor = 'migration:1792281605900_outgoing_main_pdf';
set local moc.actor_kind = 'system';
update office.document_files f set role = 'attachment'
  from office.documents d
 where d.tenant_id = f.tenant_id and d.id = f.document_id
   and f.role = 'draft' and d.direction = 'out' and d.status in ('draft', 'returned');

create function office.document_files_out_main() returns trigger
language plpgsql set search_path = pg_catalog, pg_temp
as $$
declare
  doc_status text;
begin
  -- khóa dòng văn bản: hai lần thay song song thì lần sau đợi lần trước, không ra hai `main` hay trùng phiên bản.
  -- Tên trigger xếp trước document_files_sealed (khóa for share) nên khóa mạnh lấy trước, không phải nâng khóa.
  select d.status into doc_status from office.documents d
   where d.tenant_id = new.tenant_id and d.id = new.document_id and d.direction = 'out'
     for update;
  if not found then
    return new;                 -- văn bản đến; không thấy văn bản thì để khóa ngoại báo lỗi
  end if;
  if doc_status not in ('draft', 'returned') then
    raise exception 'document_files_out_main: văn bản chính chỉ thay được khi dự thảo chưa trình hoặc bị trả lại'
      using errcode = 'check_violation';
  end if;
  if exists (select 1 from core.files f
              where f.tenant_id = new.tenant_id and f.id = new.file_id and f.mime_type <> 'application/pdf') then
    raise exception 'document_files_out_main: văn bản chính phải là tệp PDF'
      using errcode = 'check_violation';
  end if;
  update office.document_files set role = 'draft'
   where document_id = new.document_id and role = 'main';
  new.version := (select coalesce(max(l.version), 0) + 1 from office.document_files l
                   where l.document_id = new.document_id and l.role in ('main', 'draft'));
  return new;
end
$$;

create trigger document_files_out_main before insert on office.document_files
  for each row when (new.role = 'main') execute function office.document_files_out_main();
