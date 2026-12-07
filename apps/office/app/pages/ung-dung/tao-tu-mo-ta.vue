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

<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { setLocale } from '~/lib/i18n.js'
import { mountForm } from '~/lib/schema-form.js'
import { formSchema } from '~/lib/sinh-openapi.js'
import { canCreateSinh, createSinhBuilder, newSinhBuilder } from '~/utils/sinhBuilder'

const { t, locale } = useI18n()
const auth = useAuth()
const allowed = computed(() => canCreateSinh(auth.claims.value?.role))
const state = reactive(newSinhBuilder())
const message = ref('')
const preview = ref<HTMLElement | null>(null)
const previewFailed = ref(false)
const tried = ref(false)
const conversation = ref<HTMLElement | null>(null)
const crumb = useState<string>('sg-crumb', () => '')

const builder = createSinhBuilder(state, async (path, body, signal) => {
  if (!allowed.value) throw new Error('forbidden')
  const token = await auth.accessToken()
  if (signal.aborted) throw new DOMException('Aborted', 'AbortError')
  let response: Response
  try {
    response = await fetch(path, {
      method: 'POST', signal,
      headers: {
        Authorization: `Bearer ${token}`, 'Content-Type': 'application/json',
        ...(path.startsWith('/rest/') ? { 'Content-Profile': 'sinh_tao' } : {}),
      },
      body: JSON.stringify(body),
    })
  } catch (e) {
    if (signal.aborted) throw e
    throw new Error('network')
  }
  let data: unknown
  try { data = await response.json() } catch { throw new Error(response.status === 403 ? 'blocked' : 'network') }
  if (!response.ok) {
    const fallback = response.status === 401 ? 'session' : response.status === 403 ? 'forbidden'
      : response.status === 429 ? 'rate_limited' : response.status === 422 ? 'invalid_request' : 'unavailable'
    const detail = (data as { detail?: { code?: string } })?.detail
    throw new Error(detail?.code === 'invalid_token' ? 'session' : detail?.code || fallback)
  }
  return data
})
const locked = computed(() => !!state.busy || !!state.created || state.uncertain)
const latest = computed(() => state.history.filter((turn) => turn.vai === 'nguoi').at(-1))
const hasPreview = computed(() => !!state.plan?.ok && !!state.plan.xem_truoc)
const canAccept = computed(() => hasPreview.value && !previewFailed.value && !locked.value)
const planError = (code: string) => t(`sinhBuilder.planError.${[
  'tat', 'qua_han_muc', 'bang_da_co', 'thieu_don_vi', 'ten_sai', 'ten_danh_rieng', 'kieu_sai', 'thieu',
  'qua_dai', 'lua_chon_sai', 'cot_khong_co', 'csdl_tu_choi', 'ten_trung',
].includes(code) ? code : 'other'}`)

async function send() {
  const text = message.value
  await builder.consult(text)
  if (!state.error) message.value = ''
}
function renderPreview() {
  const el = preview.value
  if (!el) return
  el.replaceChildren()
  previewFailed.value = false
  tried.value = false
  if (!hasPreview.value || !state.plan?.bang) return
  try {
    const generated = formSchema({ definitions: { [state.plan.bang]: state.plan.xem_truoc } }, state.plan.bang)
    if (!generated) throw new Error('invalid_response')
    setLocale(locale.value)
    mountForm(el, generated.schema, {
      lang: locale.value, idPrefix: 'sinh-preview-', submitLabel: t('sinhBuilder.tryForm'),
      onSubmit: () => { tried.value = true },
    })
  } catch { previewFailed.value = true; el.replaceChildren() }
}
watch([preview, () => state.plan, locale], renderPreview, { flush: 'post' })
watch(locale, () => { crumb.value = t('sinhBuilder.title') })
watch(() => state.history.length, async () => {
  await nextTick()
  conversation.value?.scrollTo({ top: conversation.value.scrollHeight, behavior: 'instant' })
})
watch(() => `${auth.claims.value?.userId}:${auth.claims.value?.tenantId}:${auth.claims.value?.role}`, () => {
  builder.cancel(true)
  Object.assign(state, newSinhBuilder())
  message.value = ''
})
onMounted(() => { crumb.value = t('sinhBuilder.title') })
onBeforeUnmount(() => builder.cancel(true))
</script>

<template>
  <div>
    <NuxtLink to="/ung-dung" class="moc-back">{{ t('sinhBuilder.back') }}</NuxtLink>
    <PageHeader :title="t('sinhBuilder.title')" :subtitle="t('sinhBuilder.subtitle')" />
    <p v-if="!allowed" class="moc-state" role="alert" data-testid="sinh-builder-denied">
      {{ t('sinhBuilder.denied') }}
    </p>
    <template v-else>
      <div v-if="state.created" class="sb-success" role="status" data-testid="sinh-builder-success">
        <h2>{{ t('sinhBuilder.success') }}</h2>
        <p>{{ t('sinhBuilder.successHint') }}</p>
        <a :href="state.created" class="btn-primary">{{ t('sinhBuilder.open') }}</a>
      </div>
      <div v-else class="sb-workspace">
        <section class="sb-conversation" :aria-label="t('sinhBuilder.conversation')">
          <div ref="conversation" class="sb-messages" role="log" :aria-label="t('sinhBuilder.conversation')">
            <div v-if="!state.history.length" class="sb-start">
              <h2>{{ t('sinhBuilder.start') }}</h2>
              <p>{{ t('sinhBuilder.startHint') }}</p>
              <p class="sb-example">{{ t('sinhBuilder.example') }}</p>
            </div>
            <article v-for="(turn, index) in state.history" :key="index" class="sb-message"
                     :class="{ 'sb-message-user': turn.vai === 'nguoi' }">
              <h3>{{ t(turn.vai === 'nguoi' ? 'sinhBuilder.you' : 'sinhBuilder.assistant') }}</h3>
              <p>{{ turn.noi_dung }}</p>
            </article>
          </div>
          <form class="sb-composer" @submit.prevent="send">
            <label for="sb-message">
              {{ t(state.history.length ? 'sinhBuilder.refine' : 'sinhBuilder.describe') }}
            </label>
            <textarea id="sb-message" v-model="message" class="input" rows="3" maxlength="4000"
                      :disabled="locked" :placeholder="t('sinhBuilder.placeholder')" data-testid="sinh-message" />
            <p class="sb-privacy">{{ t('sinhBuilder.privacy') }}</p>
            <div class="sb-actions">
              <span class="sb-muted">{{ t('sinhBuilder.turns', { count: state.history.length / 2, max: 10 }) }}</span>
              <button v-if="state.busy && state.busy !== 'create'" type="button" class="btn-secondary"
                      @click="builder.cancel()">{{ t('sinhBuilder.cancel') }}</button>
              <button type="submit" class="btn-primary"
                      :disabled="locked || !message.trim() || state.history.length >= 20"
                      data-testid="sinh-consult">{{ t('sinhBuilder.send') }}</button>
            </div>
          </form>
          <p v-if="state.busy" class="sb-status" role="status" aria-live="polite" data-testid="sinh-busy">
            <WaitMark class="h-5 w-5" />
            {{ t(state.busy === 'create' ? 'sinhBuilder.creating' : 'sinhBuilder.waiting') }}
          </p>
          <div v-if="state.error" class="moc-state" role="alert" data-testid="sinh-error">
            {{ t(`sinhBuilder.error.${state.error}`) }}
            <button v-if="state.error === 'session'" class="btn-secondary" @click="auth.login()">
              {{ t('sinhBuilder.login') }}
            </button>
            <a v-if="state.uncertain" href="/sinh/" class="underline">{{ t('sinhBuilder.checkApps') }}</a>
          </div>
        </section>

        <section class="sb-preview" :aria-label="t('sinhBuilder.preview')" :aria-busy="!!state.busy">
          <div class="sb-preview-heading">
            <h2>{{ t('sinhBuilder.preview') }}</h2>
            <span class="sb-muted">{{ t(state.uncertain ? 'sinhBuilder.resultUnknown' : 'sinhBuilder.notCreated') }}</span>
          </div>
          <p v-if="!state.advice" class="sb-empty">{{ t('sinhBuilder.empty') }}</p>
          <template v-else>
            <div v-if="state.advice.cau_hoi.length" class="sb-notes">
              <h3>{{ t('sinhBuilder.questions') }}</h3>
              <ul><li v-for="item in state.advice.cau_hoi" :key="item">{{ item }}</li></ul>
            </div>
            <div v-if="state.advice.goi_y.length" class="sb-notes">
              <h3>{{ t('sinhBuilder.suggestions') }}</h3>
              <ul><li v-for="item in state.advice.goi_y" :key="item">{{ item }}</li></ul>
            </div>
            <div v-if="state.advice.chua_ho_tro.length" class="sb-notes">
              <h3>{{ t('sinhBuilder.unsupported') }}</h3>
              <ul><li v-for="item in state.advice.chua_ho_tro" :key="item">{{ item }}</li></ul>
            </div>
            <div v-if="state.plan?.loi.length" role="alert" class="moc-state" data-testid="sinh-plan-errors">
              <p>{{ t('sinhBuilder.fixPlan') }}</p>
              <ul><li v-for="(item, i) in state.plan.loi" :key="i">
                {{ planError(item.ma) }} <code v-if="item.duong">({{ item.duong }})</code>
              </li></ul>
            </div>
            <p v-if="hasPreview" class="sb-muted">{{ t('sinhBuilder.previewHint') }}</p>
            <p v-if="previewFailed" class="moc-state" role="alert">{{ t('sinhBuilder.previewFailed') }}</p>
            <div ref="preview" data-testid="sinh-form-preview" />
            <p v-if="tried" role="status" class="sb-status">{{ t('sinhBuilder.tried') }}</p>

            <details class="sb-advanced">
              <summary>{{ t('sinhBuilder.advanced') }}</summary>
              <label for="sb-spec">{{ t('sinhBuilder.spec') }}</label>
              <textarea id="sb-spec" :value="state.draft" class="input sb-code" rows="10" :disabled="locked"
                        spellcheck="false" @input="builder.edit(($event.target as HTMLTextAreaElement).value)"
                        data-testid="sinh-spec" />
              <button class="btn-secondary" :disabled="locked || !state.draft" @click="builder.preview()"
                      data-testid="sinh-preview-again">{{ t('sinhBuilder.recheck') }}</button>
            </details>
            <div class="sb-confirm">
              <button v-if="!state.accepted" class="btn-secondary" :disabled="!canAccept"
                      @click="builder.accept()" data-testid="sinh-accept">{{ t('sinhBuilder.accept') }}</button>
              <template v-else>
                <h3>{{ t('sinhBuilder.beforeCreate') }}</h3>
                <ul><li v-for="item in state.plan?.thao_tac" :key="item">{{ item }}</li></ul>
                <p>{{ t('sinhBuilder.shared') }}</p>
                <p class="sb-muted">{{ t('sinhBuilder.finalDescription') }} {{ latest?.noi_dung }}</p>
                <details v-if="state.plan?.sql" class="sb-advanced">
                  <summary>{{ t('sinhBuilder.sql') }}</summary>
                  <pre class="sb-code" tabindex="0" :aria-label="t('sinhBuilder.sql')">{{ state.plan.sql }}</pre>
                </details>
                <button class="btn-primary" :disabled="locked" @click="builder.create()" data-testid="sinh-create">
                  {{ t('sinhBuilder.create') }}
                </button>
              </template>
            </div>
          </template>
        </section>
      </div>
    </template>
  </div>
</template>

<style scoped>
.sb-workspace { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 36px; align-items: start; }
.sb-conversation, .sb-preview { min-width: 0; }
.sb-messages { max-height: 55vh; min-height: 220px; overflow-y: auto; scrollbar-gutter: stable; }
.sb-start { padding: 24px 0; }
.sb-start h2, .sb-preview h2, .sb-success h2 { font-size: 18px; font-weight: 600; margin-bottom: 12px; }
.sb-start p, .sb-message p { max-width: 68ch; line-height: 1.75; }
.sb-example { margin-top: 24px; color: var(--muted); }
.sb-message { padding: 20px 0; border-bottom: 1px solid var(--edge); overflow-wrap: anywhere; }
.sb-message h3, .sb-notes h3, .sb-confirm h3 { font-size: 14px; font-weight: 600; margin-bottom: 8px; }
.sb-message p { white-space: pre-wrap; }
.sb-message-user { background: var(--paper); padding: 16px; border-radius: 10px; margin-top: 16px; }
.sb-composer { margin-top: 24px; }
.sb-composer label, .sb-advanced label { display: block; font-weight: 500; margin-bottom: 8px; }
.sb-composer textarea { min-height: 110px; resize: vertical; }
.sb-privacy, .sb-muted { color: var(--muted); font-size: 13px; line-height: 1.6; }
.sb-privacy { margin-top: 10px; }
.sb-actions { display: flex; align-items: center; justify-content: flex-end; gap: 12px; margin-top: 12px; }
.sb-actions > span { margin-right: auto; }
.sb-status { display: flex; align-items: center; gap: 8px; margin-top: 16px; color: var(--muted); }
.sb-preview { border-left: 1px solid var(--edge); padding-left: 36px; }
.sb-preview-heading { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 8px; }
.sb-empty { color: var(--muted); margin-top: 20px; max-width: 52ch; line-height: 1.75; }
.sb-notes { margin-bottom: 24px; }
.sb-notes ul, .sb-confirm ul { padding-left: 20px; list-style: disc; line-height: 1.75; }
.sb-advanced { margin-top: 24px; padding-block: 12px; border-top: 1px solid var(--edge); }
.sb-advanced summary { cursor: pointer; padding-block: 8px; font-size: 14px; }
.sb-code { font-family: monospace; font-size: 13px; overflow-x: auto; max-width: 100%; }
.sb-advanced button { margin-top: 12px; }
.sb-confirm { border-top: 1px solid var(--edge); margin-top: 24px; padding-top: 20px; }
.sb-confirm p { margin: 16px 0; line-height: 1.7; }
.sb-success { max-width: 680px; padding-block: 32px; }
.sb-success p { margin-bottom: 24px; line-height: 1.7; }
@media (max-width: 1100px) {
  .sb-workspace { grid-template-columns: minmax(0, 1fr); gap: 32px; }
  .sb-preview { border-left: 0; border-top: 1px solid var(--edge); padding: 24px 0 0; }
  .sb-messages { max-height: 45vh; min-height: 150px; }
}
</style>
