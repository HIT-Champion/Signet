// Copyright 2026 Signet Team
// SPDX-License-Identifier: Apache-2.0
export interface ManualField { name: string; label: string; kind: string; required: boolean; options: string; manualName?: boolean }
export interface ManualApp { name: string; title: string; description: string; fields: ManualField[]; approvals: string[] }
export function technicalName(text: string) {
  return text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[đĐ]/g,'d').toLowerCase()
    .replace(/[^a-z0-9]+/g,'_').replace(/^_+|_+$/g,'').slice(0,30).replace(/_+$/g,'')
}
export function manualSpec(app: ManualApp) {
  return { phien_ban: 1, bang: app.name, nhan: { vi: app.title, en: '' }, gioi_thieu: app.description,
    cot: app.fields.map(f => ({ ten: f.name, nhan: { vi: f.label, en: '' }, kieu: f.kind, bat_buoc: f.required,
      ...(f.kind === 'mot_lua_chon' ? { lua_chon: f.options.split('\n').map(s => s.trim()).filter(Boolean) } : {}) })),
    ...(app.approvals.length ? { duyet: { buoc: app.approvals.map((label,i) => ({
      vai: ['manager','director'][i], nhan: { vi: label, en: '' },
    })) } } : {}),
  }
}
export function manualProblems(app: ManualApp): string[] {
  const errors: string[] = []
  const valid = /^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/
  if (!app.title.trim() || app.title.length > 80) errors.push('invalidTitle')
  if (!valid.test(app.name) || app.name.length < 2 || app.name.length > 30) errors.push('invalidCode')
  if (!app.fields.length || app.fields.length > 30) errors.push('invalidFieldCount')
  const seen = new Set(['id','tenant_id','created_by','created_at','trang_thai','buoc_duyet','y_kien_duyet','nguoi_duyet','luc_duyet'])
  for (const f of app.fields) {
    if (!f.label.trim()) errors.push('missingFieldLabel')
    if (!valid.test(f.name) || f.name.length < 2 || f.name.length > 30 || seen.has(f.name)) errors.push('invalidFieldName')
    seen.add(f.name)
    if (f.kind === 'mot_lua_chon') {
      const options = f.options.split('\n').map(s => s.trim()).filter(Boolean)
      if (options.length < 2 || options.length > 30 || new Set(options).size !== options.length) errors.push('invalidChoices')
    }
  }
  if (app.approvals.length > 2 || app.approvals.some(s => !s.trim())) errors.push('invalidSteps')
  return errors
}
