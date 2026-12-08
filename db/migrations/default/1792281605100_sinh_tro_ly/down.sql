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

drop function sinh_tao.da_tao(), sinh_tao.nhap_xoa(uuid), sinh_tao.nhap_doc(uuid), sinh_tao.nhap_ds(),
  sinh_tao.nhap_luu(uuid, text, jsonb, jsonb, text);
drop table sinh_khung.tro_ly_nhap;
notify pgrst, 'reload schema';
