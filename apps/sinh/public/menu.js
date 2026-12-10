// Copyright 2026 Signet Team
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.
//
// SPDX-License-Identifier: Apache-2.0

import { apps } from './openapi.js'

/** Phạm vi giao diện Office. Quyền dữ liệu vẫn do DB kiểm; không xóa bảng ngoài phạm vi. */
export function officeSpec(spec, access = {}) {
  return { ...spec, definitions: Object.fromEntries(Object.entries(spec.definitions ?? {})
    .filter(([table]) => !access[table] || (access[table].parent_app ?? 'office') === 'office')) }
}

// Chỉ thu gọn menu, không đổi tập bảng được phép đọc hoặc chức năng in/báo cáo.
const AUXILIARY_TABLES = new Set(['bao_cao', 'mau_in', 'muon_phong_thiet_bi', 'yeu_cau'])
export function menuApps(spec, lang = 'vi', showAuxiliary = false) {
  return apps(spec, lang).filter((app) => showAuxiliary || !AUXILIARY_TABLES.has(app.table))
}
