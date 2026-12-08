<!--
  Copyright 2026 Signet Team

  Licensed under the Apache License, Version 2.0 (the "License");
  you may not use this file except in compliance with the License.
  You may obtain a copy of the License at

      http://www.apache.org/licenses/LICENSE-2.0

  Unless required by applicable law or agreed to in writing, software
  distributed under the License is distributed on an "AS IS" BASIS,
  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
  See the License for the specific language governing permissions and
  limitations under the License.

  SPDX-License-Identifier: Apache-2.0
-->

<!-- Mô hình AI riêng của đơn vị (#658): quản trị đơn vị đặt endpoint tương thích OpenAI, khóa, mô hình cho trợ lý
     Hỏi đáp. Khóa đã lưu không bao giờ hiện lại; máy chủ ghi sổ kiểm toán và báo lãnh đạo đơn vị mỗi lần đổi. -->
<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { UnitAiConfig, UnitAiState } from '~/composables/useApi'

const { t, locale } = useI18n()
const auth = useAuth()
const { unitAi } = useApi()
const allowed = computed(() => auth.claims.value?.role === 'tenant_admin')
const info = ref<UnitAiState | null>(null)
const form = reactive({ endpoint: '', khoa: '', model: '', noKey: false })
const models = ref<string[] | null>(null)
const busy = ref(false)
const error = ref('')
const done = ref('')
const crumb = useState<string>('sg-crumb', () => '')

function fill(c: UnitAiConfig | null) {
  Object.assign(form, { endpoint: c?.endpoint ?? '', khoa: '', model: c?.model ?? '', noKey: false })
  models.value = null
}
// khoa undefined thì JSON.stringify bỏ trường: máy chủ dùng lại khóa đã lưu (chỉ khi host không đổi, không thì
// key_required); "" chỉ khi người dùng đánh dấu endpoint không cần khóa
const body = (extra: Record<string, string> = {}) =>
  ({ endpoint: form.endpoint.trim(), khoa: form.noKey ? '' : form.khoa || undefined, ...extra })

async function run(task: () => Promise<string>) {
  busy.value = true
  error.value = ''
  done.value = ''
  try { done.value = await task() } catch (e) { error.value = errorText(t, e) } finally { busy.value = false }
}
const load = () => run(async () => {
  info.value = await unitAi<UnitAiState>()
  fill(info.value.cau_hinh)
  return ''
})
const listModels = () => run(async () => {
  models.value = (await unitAi<{ mo_hinh: string[] }>('mo-hinh', body())).mo_hinh
  return models.value.length ? '' : t('unitAi.noModels')
})
const test = () => run(async () => {
  const r = await unitAi<{ ok: boolean; json_schema: boolean; ms: number }>('thu', body({ model: form.model.trim() }))
  if (!r.ok) return t('unitAi.testFailed')
  return t(r.json_schema ? 'unitAi.testOk' : 'unitAi.testNoSchema', { ms: r.ms })
})
const save = () => run(async () => {
  const r = await unitAi<{ cau_hinh: UnitAiConfig }>('', body({ model: form.model.trim() }))
  info.value!.cau_hinh = r.cau_hinh
  fill(r.cau_hinh)
  return t('unitAi.saved')
})
const reset = () => run(async () => {
  await unitAi('xoa', {})
  info.value!.cau_hinh = null
  fill(null)
  return t('unitAi.resetDone')
})

watch(() => `${auth.claims.value?.userId}:${auth.claims.value?.tenantId}:${auth.claims.value?.role}`, () => {
  info.value = null
  if (allowed.value) load()
})
watch(locale, () => { crumb.value = t('unitAi.title') })
onMounted(() => {
  crumb.value = t('unitAi.title')
  if (allowed.value) load()
})
</script>

<template>
  <div>
    <NuxtLink to="/ung-dung" class="moc-back">{{ t('sinhBuilder.back') }}</NuxtLink>
    <PageHeader :title="t('unitAi.title')" :subtitle="t('unitAi.subtitle')" />
    <p v-if="!allowed" class="moc-state" role="alert" data-testid="unit-ai-denied">{{ t('unitAi.denied') }}</p>
    <template v-else>
      <p v-if="!info && !error" class="moc-loading">{{ t('app.loading') }}</p>
      <div v-if="info" class="ua-page">
        <p v-if="info.cau_hinh" data-testid="unit-ai-current">
          {{ t('unitAi.current', { host: info.cau_hinh.host, model: info.cau_hinh.model }) }}
          <span class="ua-muted">
            · {{ info.cau_hinh.cap_nhat_boi
              ? t('unitAi.updatedBy', { at: fmtDateTime(info.cau_hinh.cap_nhat_luc), name: info.cau_hinh.cap_nhat_boi })
              : t('unitAi.updated', { at: fmtDateTime(info.cau_hinh.cap_nhat_luc) }) }}
          </span>
        </p>
        <p v-else>
          {{ info.mac_dinh.co
            ? t('unitAi.defaultModel', { model: info.mac_dinh.model ?? '' }) : t('unitAi.noDefault') }}
        </p>

        <p v-if="!info.bat" class="moc-state" role="status" data-testid="unit-ai-off">{{ t('unitAi.off') }}</p>
        <template v-else>
          <section class="ua-warn" :aria-label="t('unitAi.warnTitle')">
            <h2>{{ t('unitAi.warnTitle') }}</h2>
            <ul>
              <li>{{ t('unitAi.warnSend') }}</li>
              <li>{{ t('unitAi.warnMask') }}</li>
              <li>{{ t('unitAi.warnRestricted') }}</li>
              <li>{{ t('unitAi.warnAudit') }}</li>
            </ul>
          </section>

          <form class="ua-form" @submit.prevent="save">
            <label for="ua-endpoint">{{ t('unitAi.endpoint') }}</label>
            <input id="ua-endpoint" v-model="form.endpoint" class="input" type="url" required
                   :placeholder="t('unitAi.endpointPlaceholder')" data-testid="unit-ai-endpoint">

            <label for="ua-key">{{ t('unitAi.key') }}</label>
            <input id="ua-key" v-model="form.khoa" class="input" type="password" autocomplete="off"
                   :disabled="form.noKey" aria-describedby="ua-key-hint" data-testid="unit-ai-key">
            <p id="ua-key-hint" class="ua-muted">
              <strong v-if="info.cau_hinh?.co_khoa">{{ t('unitAi.keySaved') }}.</strong> {{ t('unitAi.keyHint') }}
            </p>
            <label class="ua-check">
              <input v-model="form.noKey" type="checkbox" data-testid="unit-ai-no-key"> {{ t('unitAi.noKey') }}
            </label>

            <label for="ua-model">{{ t('unitAi.model') }}</label>
            <div class="ua-row">
              <input id="ua-model" v-model="form.model" class="input" required data-testid="unit-ai-model">
              <button type="button" class="btn-secondary" :disabled="busy || !form.endpoint.trim()"
                      data-testid="unit-ai-list" @click="listModels">{{ t('unitAi.fetchModels') }}</button>
            </div>
            <select v-if="models?.length" v-model="form.model" class="input" :aria-label="t('unitAi.pickModel')"
                    data-testid="unit-ai-models">
              <option v-for="m in models" :key="m" :value="m">{{ m }}</option>
            </select>

            <div class="ua-actions">
              <button type="button" class="btn-secondary"
                      :disabled="busy || !form.endpoint.trim() || !form.model.trim()"
                      data-testid="unit-ai-test" @click="test">{{ t('unitAi.test') }}</button>
              <button type="submit" class="btn-primary" :disabled="busy" data-testid="unit-ai-save">
                {{ t('unitAi.save') }}
              </button>
              <button v-if="info.cau_hinh" type="button" class="btn-secondary" :disabled="busy"
                      data-testid="unit-ai-reset" @click="reset">{{ t('unitAi.reset') }}</button>
            </div>
          </form>
        </template>
      </div>
      <p v-if="busy" class="ua-status" role="status" aria-live="polite">
        <WaitMark class="h-5 w-5" /> {{ t('unitAi.busy') }}
      </p>
      <p v-if="done" class="ua-status" role="status" data-testid="unit-ai-done">{{ done }}</p>
      <p v-if="error" class="moc-state" role="alert" data-testid="unit-ai-error">{{ error }}</p>
    </template>
  </div>
</template>

<style scoped>
.ua-page { max-width: 680px; }
.ua-page > p { line-height: 1.7; margin-bottom: 16px; }
.ua-muted { color: var(--muted); font-size: 13px; line-height: 1.6; }
.ua-warn { border-left: 3px solid var(--edge); padding: 4px 0 4px 16px; margin: 8px 0 24px; }
.ua-warn h2 { font-size: 14px; font-weight: 600; margin-bottom: 8px; }
.ua-warn ul { padding-left: 20px; list-style: disc; line-height: 1.75; }
.ua-form label { display: block; font-weight: 500; margin: 16px 0 8px; }
.ua-form .ua-check { display: flex; align-items: center; gap: 8px; font-weight: 400; margin-top: 8px; }
.ua-form .ua-muted { margin-top: 6px; }
.ua-form select { margin-top: 8px; }
.ua-row { display: flex; gap: 12px; }
.ua-row .input { flex: 1; min-width: 0; }
.ua-actions { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 24px; }
.ua-status { display: flex; align-items: center; gap: 8px; margin-top: 16px; color: var(--muted); max-width: 680px; }
</style>
