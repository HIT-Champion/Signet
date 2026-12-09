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

-- Về định nghĩa của migration 1792281600200. Thêm lại ràng buộc cũ sẽ hỏng nếu đã có văn bản đi cấp số sau hạn của nó:
-- cố ý, không xóa hạn đã ghi để lùi được.
drop trigger documents_out_due on office.documents;
drop function office.documents_out_due();

alter table office.documents
  drop constraint documents_due_after_registered,
  add constraint documents_due_after_registered
    check (due_on is null or registered_at is null or due_on >= registered_at::date);
