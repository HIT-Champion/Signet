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

-- Bỏ trigger văn bản chính của văn bản đi: chèn `main` không còn tự đổi bản cũ thành `draft`. Các dòng đã đổi sang
-- `draft` và `version` đã đặt giữ nguyên. Các dòng `draft` cũ up.sql đã đổi thành `attachment` cũng giữ nguyên, không
-- khôi phục: không còn phân biệt được với tệp đính kèm thật, và để `attachment` không làm sai gì khi quay về.

drop trigger document_files_out_main on office.document_files;
drop function office.document_files_out_main();
