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

-- Hạn giải quyết của văn bản đi: người soạn đặt lúc soạn, sửa được tới lúc trình (quyền staff ở office_documents.yaml);
-- svc-workflow chép vào biến dueOn của quy trình để Hộp việc hiện hạn ở mọi bước.
--
-- documents_due_after_registered chỉ đúng với văn bản đến (hạn tính từ ngày vào sổ). Văn bản đi vào sổ lúc cấp số
-- (office.number_outgoing ghi registered_at = now()), nên giữ nguyên thì dự thảo trễ hạn không cấp số được.
alter table office.documents
  drop constraint documents_due_after_registered,
  add constraint documents_due_after_registered
    check (direction <> 'in' or due_on is null or registered_at is null or due_on >= registered_at::date);

-- Đặt hoặc đổi hạn của văn bản đi: không trước hôm nay (giờ Việt Nam), không quá năm 2099. Bỏ hạn lúc nào cũng được;
-- dự thảo đã quá hạn vẫn sửa phần khác và trình được (hạn cũ giữ nguyên, không kiểm lại).
create function office.documents_out_due() returns trigger
language plpgsql set search_path = pg_catalog, pg_temp
as $$
begin
  if new.direction <> 'out' or new.due_on is null then
    return new;
  end if;
  if tg_op = 'UPDATE' then
    if new.due_on is not distinct from old.due_on then
      return new;
    end if;
  end if;
  if new.due_on < (now() at time zone 'Asia/Ho_Chi_Minh')::date then
    raise exception 'documents_out_due: hạn giải quyết không được trước hôm nay' using errcode = 'check_violation';
  end if;
  if new.due_on > date '2099-12-31' then
    raise exception 'documents_out_due: hạn giải quyết quá năm 2099' using errcode = 'check_violation';
  end if;
  return new;
end
$$;

create trigger documents_out_due before insert or update of due_on on office.documents
  for each row execute function office.documents_out_due();
