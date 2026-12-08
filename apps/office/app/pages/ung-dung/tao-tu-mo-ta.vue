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
import {
  canCreateSinh, createSinhBuilder, createSummary, newSinhBuilder, parseSpec, sampleReports, sinhHttpError, sinhPath,
  specColumns,
} from '~/utils/sinhBuilder'
import type { Choice, DraftItem } from '~/utils/sinhBuilder'

const { t, locale } = useI18n()
const auth = useAuth()
const allowed = computed(() => canCreateSinh(auth.claims.value?.role))
const state = reactive(newSinhBuilder())
const message = ref('')
const preview = ref<HTMLElement | null>(null)
const previewFailed = ref(false)
const tried = ref(false)
const conversation = ref<HTMLElement | null>(null)
const composer = ref<HTMLTextAreaElement | null>(null)
const confirmText = ref<HTMLElement | null>(null)
const removeName = ref('')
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
  let data: unknown = null
  let json = true
  try { data = await response.json() } catch { json = false }
  if (!response.ok) throw new Error(sinhHttpError(response.status, data, json))
  if (!json) throw new Error('network')
  return data
})
const locked = computed(() => !!state.busy || !!state.created || state.uncertain || !!state.removed)
const editing = computed(() => !!state.editing)
const hasPreview = computed(() => !!state.plan?.ok && !!state.plan.xem_truoc)
const canAccept = computed(() => hasPreview.value && !previewFailed.value && !locked.value)
// Phần thêm (lựa chọn, bước, ứng dụng đã có) chỉ gắn với lời trợ lý mới nhất
const lastReply = computed(() => state.history.map((turn) => turn.vai).lastIndexOf('tro_ly'))
const spec = computed(() => { try { return state.draft ? parseSpec(state.draft) : null } catch { return null } })
const columns = computed(() => specColumns(spec.value, locale.value))
const samples = computed(() => state.advice?.du_lieu_mau ?? [])
const reports = computed(() => sampleReports(spec.value, samples.value, locale.value))
const card = computed(() => {
  const s = state.advice?.tom_tat
  if (!s) return []
  return ([['purpose', s.muc_dich], ['enters', s.ai_nhap], ['views', s.ai_xem], ['fields', s.thong_tin],
    ['reports', s.bao_cao], ['prints', s.mau_in]] as const).filter(([, value]) => value.length)
})
const planError = (code: string) => t(`sinhBuilder.planError.${[
  'tat', 'qua_han_muc', 'bang_da_co', 'thieu_don_vi', 'ten_sai', 'ten_danh_rieng', 'kieu_sai', 'thieu',
  'qua_dai', 'lua_chon_sai', 'cot_khong_co', 'csdl_tu_choi', 'ten_trung', 'ky_tu_la', 'khong_sua_duoc',
  'khong_xoa_duoc', 'khong_ap_dung', 'ngoai_khoang', 'bang_khong_co', 'vai_trung', 'xac_nhan_sai', 'khong_co',
].includes(code) ? code : 'other'}`)
const cell = (value: unknown) => typeof value === 'boolean' ? t(value ? 'sinhBuilder.yes' : 'sinhBuilder.no')
  : value === null || value === undefined ? '' : Array.isArray(value) ? value.join(', ') : String(value)
const createdLink = (item: DraftItem) => item.bang ? sinhPath(`/sinh/#/${item.bang}`, item.bang) : ''

async function send() {
  const text = message.value
  await builder.consult(text)
  if (!state.error) message.value = ''
}
async function pick(choice: Choice) {
  // nút vừa bấm sẽ mất khi có lời mới: giữ tiêu điểm ở khung trò chuyện, lời mới được đọc qua aria-live
  conversation.value?.focus({ preventScroll: true })
  await builder.consult(choice.nhan)
}
async function accept() {
  builder.accept()
  await nextTick()
  confirmText.value?.focus()
}
function startOver() {
  builder.reset()
  removeName.value = ''
  void builder.listDrafts()
  void builder.listApps()
}
function remove(item: DraftItem) {
  if (confirm(t('sinhBuilder.deleteConfirm', { title: item.tieu_de }))) void builder.deleteDraft(item.id)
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
  builder.reset()
  message.value = ''
  removeName.value = ''
  if (allowed.value) {
    void builder.listDrafts()
    void builder.listApps()
  }
}, { immediate: true })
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
        <h2>{{ t(editing ? 'sinhBuilder.saved' : 'sinhBuilder.success') }}</h2>
        <p>{{ t(editing ? 'sinhBuilder.savedHint' : 'sinhBuilder.successHint') }}</p>
        <a :href="state.created" class="btn-primary">{{ t('sinhBuilder.open') }}</a>
      </div>
      <div v-else-if="state.removed" class="sb-success" role="status" data-testid="sinh-removed">
        <h2>{{ t('sinhBuilder.remove.done', { name: state.removed }) }}</h2>
        <p>{{ t('sinhBuilder.remove.doneHint') }}</p>
        <NuxtLink to="/ung-dung" class="btn-primary">{{ t('sinhBuilder.back') }}</NuxtLink>
      </div>
      <div v-else class="sb-workspace">
        <section class="sb-conversation" :aria-label="t('sinhBuilder.conversation')">
          <div ref="conversation" class="sb-messages" role="log" aria-live="polite" tabindex="0"
               :aria-label="t('sinhBuilder.conversation')">
            <div v-if="!state.history.length && editing" class="sb-start" data-testid="sinh-editing">
              <h2>{{ t('sinhBuilder.editing', { name: state.editName || state.editing }) }}</h2>
              <p>{{ t('sinhBuilder.editHint') }}</p>
            </div>
            <div v-else-if="!state.history.length" class="sb-start">
              <h2>{{ t('sinhBuilder.start') }}</h2>
              <p>{{ t('sinhBuilder.startHint') }}</p>
              <p class="sb-example">{{ t('sinhBuilder.example') }}</p>
              <div v-if="state.drafts.length" class="sb-drafts" data-testid="sinh-drafts">
                <h3>{{ t('sinhBuilder.drafts') }}</h3>
                <ul>
                  <li v-for="item in state.drafts" :key="item.id">
                    <span v-if="createdLink(item)" class="sb-app-links">
                      <a :href="createdLink(item)">{{ t('sinhBuilder.openCreated', { title: item.tieu_de }) }}</a>
                      <button type="button" class="sb-link" :disabled="locked" data-testid="sinh-edit"
                              :aria-label="t('sinhBuilder.editNamed', { name: item.tieu_de })"
                              @click="builder.editApp(item.bang!)">{{ t('sinhBuilder.edit') }}</button>
                    </span>
                    <button v-else type="button" class="sb-link" :disabled="locked" data-testid="sinh-resume"
                            @click="builder.openDraft(item.id)">
                      {{ t('sinhBuilder.resume', { title: item.tieu_de }) }}
                    </button>
                    <button type="button" class="sb-link sb-muted" :disabled="locked"
                            :aria-label="t('sinhBuilder.deleteDraft', { title: item.tieu_de })"
                            data-testid="sinh-draft-delete" @click="remove(item)">
                      {{ t('sinhBuilder.delete') }}
                    </button>
                  </li>
                </ul>
              </div>
              <div v-if="state.apps.length" class="sb-drafts" data-testid="sinh-apps">
                <h3>{{ t('sinhBuilder.apps') }}</h3>
                <ul>
                  <li v-for="item in state.apps" :key="item.bang">
                    <a :href="`/sinh/#/${item.bang}`">{{ t('sinhBuilder.openExisting', { name: item.nhan }) }}</a>
                    <button type="button" class="sb-link" :disabled="locked" data-testid="sinh-edit"
                            :aria-label="t('sinhBuilder.editNamed', { name: item.nhan })"
                            @click="builder.editApp(item.bang)">{{ t('sinhBuilder.edit') }}</button>
                  </li>
                </ul>
              </div>
            </div>
            <article v-for="(turn, index) in state.history" :key="index" class="sb-message"
                     :class="{ 'sb-message-user': turn.vai === 'nguoi' }">
              <h3>{{ t(turn.vai === 'nguoi' ? 'sinhBuilder.you' : 'sinhBuilder.assistant') }}</h3>
              <p>{{ turn.noi_dung }}</p>
              <div v-if="index === lastReply && state.advice" class="sb-extra">
                <p v-if="state.advice.buoc.length" class="sb-trace" data-testid="sinh-steps">
                  {{ state.advice.buoc.map((step) => step.tom_tat).join(' · ') }}
                </p>
                <ul v-if="state.advice.da_co.length" class="sb-existing" data-testid="sinh-existing">
                  <li v-for="item in state.advice.da_co" :key="item.duong_dan">
                    {{ t('sinhBuilder.existing') }}
                    <a :href="item.duong_dan" class="underline">
                      {{ t('sinhBuilder.openExisting', { name: item.nhan }) }}
                    </a>
                  </li>
                </ul>
                <div v-if="state.advice.chua_ho_tro.length" class="sb-notes" data-testid="sinh-unsupported">
                  <h4>{{ t('sinhBuilder.unsupported') }}</h4>
                  <ul><li v-for="item in state.advice.chua_ho_tro" :key="item">{{ item }}</li></ul>
                </div>
                <div v-if="state.advice.cau_hoi.length" class="sb-notes">
                  <h4>{{ t('sinhBuilder.questions') }}</h4>
                  <ul><li v-for="item in state.advice.cau_hoi" :key="item">{{ item }}</li></ul>
                </div>
                <div v-if="state.advice.goi_y.length" class="sb-notes">
                  <h4>{{ t('sinhBuilder.suggestions') }}</h4>
                  <ul><li v-for="item in state.advice.goi_y" :key="item">{{ item }}</li></ul>
                </div>
                <div v-if="state.advice.lua_chon.length" class="sg-turn-chips sb-choices" role="group"
                     :aria-label="t('sinhBuilder.choices')">
                  <button v-for="choice in state.advice.lua_chon" :key="choice.nhan" type="button" :disabled="locked"
                          data-testid="sinh-choice" @click="pick(choice)">{{ choice.nhan }}</button>
                  <button type="button" :disabled="locked" data-testid="sinh-choice-other" @click="composer?.focus()">
                    {{ t('sinhBuilder.other') }}
                  </button>
                </div>
              </div>
            </article>
          </div>
          <form class="sb-composer" @submit.prevent="send">
            <label for="sb-message">
              {{ t(state.history.length ? 'sinhBuilder.refine' : 'sinhBuilder.describe') }}
            </label>
            <textarea id="sb-message" ref="composer" v-model="message" class="input" rows="3" maxlength="4000"
                      :disabled="locked" :placeholder="t('sinhBuilder.placeholder')" data-testid="sinh-message" />
            <p class="sb-privacy">{{ t('sinhBuilder.privacy') }}</p>
            <div class="sb-actions">
              <button v-if="editing" type="button" class="btn-secondary" :disabled="!!state.busy"
                      data-testid="sinh-leave-edit" @click="startOver">{{ t('sinhBuilder.leaveEdit') }}</button>
              <button v-if="state.busy && state.busy !== 'create' && state.busy !== 'remove'" type="button"
                      class="btn-secondary" @click="builder.cancel()">{{ t('sinhBuilder.cancel') }}</button>
              <button type="submit" class="btn-primary" :disabled="locked || !message.trim()"
                      data-testid="sinh-consult">{{ t('sinhBuilder.send') }}</button>
            </div>
          </form>
          <p v-if="state.busy" class="sb-status" role="status" aria-live="polite" data-testid="sinh-busy">
            <WaitMark class="h-5 w-5" />
            {{ t(state.busy === 'remove' ? 'sinhBuilder.removing' : state.busy !== 'create' ? 'sinhBuilder.waiting'
              : editing ? 'sinhBuilder.saving' : 'sinhBuilder.creating') }}
          </p>
          <div v-if="state.error" class="moc-state" role="alert" data-testid="sinh-error">
            {{ t(`sinhBuilder.error.${state.error}`) }}
            <button v-if="state.error === 'session'" class="btn-secondary" @click="auth.login()">
              {{ t('sinhBuilder.login') }}
            </button>
            <a v-if="state.uncertain" href="/sinh/" class="underline">{{ t('sinhBuilder.checkApps') }}</a>
          </div>
          <p v-if="state.draftError" class="sb-muted sb-draft-note" role="status" data-testid="sinh-draft-error">
            {{ t(`sinhBuilder.draftError.${state.draftError}`) }}
          </p>
        </section>

        <section class="sb-preview" :aria-label="t('sinhBuilder.preview')" :aria-busy="!!state.busy">
          <div class="sb-preview-heading">
            <h2>{{ t('sinhBuilder.preview') }}</h2>
            <span class="sb-muted">
              {{ t(state.uncertain ? 'sinhBuilder.resultUnknown' : editing ? 'sinhBuilder.notSaved'
                : 'sinhBuilder.notCreated') }}
            </span>
          </div>
          <p v-if="!state.draft" class="sb-empty">{{ t('sinhBuilder.empty') }}</p>
          <template v-else>
            <div v-if="card.length" class="sb-card" data-testid="sinh-summary">
              <h3>{{ t('sinhBuilder.card.title') }}</h3>
              <dl>
                <div v-for="[key, value] in card" :key="key">
                  <dt>{{ t(`sinhBuilder.card.${key}`) }}</dt>
                  <dd>
                    <ul v-if="Array.isArray(value)"><li v-for="item in value" :key="item">{{ item }}</li></ul>
                    <template v-else>{{ value }}</template>
                  </dd>
                </div>
              </dl>
            </div>
            <div v-if="state.advice?.thay_doi.length" class="sb-notes sb-changes" data-testid="sinh-changes">
              <h3>{{ t('sinhBuilder.changed') }}</h3>
              <ul><li v-for="item in state.advice.thay_doi" :key="item">{{ item }}</li></ul>
            </div>
            <div v-if="state.plan?.loi.length" role="alert" class="moc-state" data-testid="sinh-plan-errors">
              <p>{{ t('sinhBuilder.fixPlan') }}</p>
              <ul><li v-for="(item, i) in state.plan.loi" :key="i">
                {{ planError(item.ma) }} <code v-if="item.duong">({{ item.duong }})</code>
              </li></ul>
            </div>

            <h3 class="sb-part">{{ t('sinhBuilder.formPreview') }}</h3>
            <p v-if="hasPreview" class="sb-muted">{{ t('sinhBuilder.previewHint') }}</p>
            <p v-if="previewFailed" class="moc-state" role="alert">{{ t('sinhBuilder.previewFailed') }}</p>
            <div ref="preview" data-testid="sinh-form-preview" />
            <p v-if="tried" role="status" class="sb-status">{{ t('sinhBuilder.tried') }}</p>

            <template v-if="samples.length && columns.length">
              <h3 class="sb-part">{{ t('sinhBuilder.sampleList') }}</h3>
              <p class="sb-muted">{{ t('sinhBuilder.sampleHint') }}</p>
              <div class="sb-table" role="region" tabindex="0" :aria-label="t('sinhBuilder.sampleList')"
                   data-testid="sinh-sample-list">
                <table>
                  <thead>
                    <tr><th v-for="column in columns" :key="column.ten" scope="col">{{ column.nhan }}</th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="(row, i) in samples" :key="i">
                      <td v-for="column in columns" :key="column.ten">{{ cell(row[column.ten]) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </template>
            <template v-if="samples.length && reports.length">
              <h3 class="sb-part">{{ t('sinhBuilder.sampleReports') }}</h3>
              <figure v-for="(report, i) in reports" :key="i" class="sb-report" data-testid="sinh-sample-report">
                <figcaption>{{ report.ten }}</figcaption>
                <table class="sb-bars">
                  <tbody>
                    <tr v-for="row in report.rows" :key="row.nhan">
                      <th scope="row">{{ row.nhan }}</th>
                      <td>
                        <div class="sb-bar-row">
                          <span class="sb-bar-track" aria-hidden="true">
                            <span class="sb-bar"
                                  :style="{ width: `${report.max ? row.giaTri / report.max * 100 : 0}%` }" />
                          </span>
                          <span>{{ row.giaTri }}</span>
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </figure>
            </template>

            <details class="sb-advanced">
              <summary>{{ t('sinhBuilder.advanced') }}</summary>
              <label for="sb-spec">{{ t('sinhBuilder.spec') }}</label>
              <textarea id="sb-spec" :value="state.draft" class="input sb-code" rows="10" :disabled="locked"
                        spellcheck="false" @input="builder.edit(($event.target as HTMLTextAreaElement).value)"
                        data-testid="sinh-spec" />
              <button class="btn-secondary" :disabled="locked || !state.draft" @click="builder.preview()"
                      data-testid="sinh-preview-again">{{ t('sinhBuilder.recheck') }}</button>
              <template v-if="state.plan?.thao_tac?.length">
                <h3>{{ t('sinhBuilder.beforeCreate') }}</h3>
                <ul><li v-for="item in state.plan.thao_tac" :key="item">{{ item }}</li></ul>
              </template>
              <template v-if="state.plan?.sql">
                <h3>{{ t('sinhBuilder.sql') }}</h3>
                <pre class="sb-code" role="region" tabindex="0"
                     :aria-label="t('sinhBuilder.sql')">{{ state.plan.sql }}</pre>
              </template>
            </details>
            <div class="sb-confirm">
              <template v-if="!state.accepted">
                <button type="button" class="btn-primary" :disabled="!canAccept" data-testid="sinh-accept"
                        @click="accept">{{ t(editing ? 'sinhBuilder.save' : 'sinhBuilder.accept') }}</button>
                <p v-if="!canAccept && !locked" class="sb-muted">{{ t('sinhBuilder.acceptHint') }}</p>
              </template>
              <template v-else>
                <p ref="confirmText" tabindex="-1" class="sb-question" data-testid="sinh-confirm">
                  {{ t(editing ? 'sinhBuilder.confirmSave' : 'sinhBuilder.confirmCreate',
                       createSummary(spec, locale)) }}
                </p>
                <p class="sb-muted">{{ t(editing ? 'sinhBuilder.sharedEdit' : 'sinhBuilder.shared') }}</p>
                <div class="sb-actions">
                  <button type="button" class="btn-secondary" :disabled="locked" @click="state.accepted = false">
                    {{ t('sinhBuilder.notYet') }}
                  </button>
                  <button type="button" class="btn-primary" :disabled="locked" data-testid="sinh-create"
                          @click="builder.create()">
                    {{ t(editing ? 'sinhBuilder.saveNow' : 'sinhBuilder.create') }}
                  </button>
                </div>
              </template>
            </div>
            <details v-if="editing" class="sb-advanced sb-remove" data-testid="sinh-remove">
              <summary>{{ t('sinhBuilder.remove.title') }}</summary>
              <p class="sb-muted">{{ t('sinhBuilder.remove.hint') }}</p>
              <label for="sb-remove-name">{{ t('sinhBuilder.remove.label', { name: state.editName }) }}</label>
              <input id="sb-remove-name" v-model="removeName" class="input" autocomplete="off" :disabled="locked"
                     data-testid="sinh-remove-name">
              <p v-if="state.removeError" class="moc-state" role="alert" data-testid="sinh-remove-error">
                {{ planError(state.removeError) }}
              </p>
              <button type="button" class="btn-secondary" data-testid="sinh-remove-confirm"
                      :disabled="locked || removeName.trim() !== state.editName" @click="builder.remove(removeName)">
                {{ t('sinhBuilder.remove.button') }}
              </button>
            </details>
          </template>
        </section>
      </div>
    </template>
  </div>
</template>

<style scoped>
.sb-workspace { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 36px; align-items: start; }
.sb-conversation, .sb-preview { min-width: 0; }
.sb-messages { max-height: 60vh; min-height: 220px; overflow-y: auto; scrollbar-gutter: stable; }
.sb-messages:focus:not(:focus-visible) { outline: none; }
.sb-start { padding: 24px 0; }
.sb-start h2, .sb-preview h2, .sb-success h2 { font-size: 18px; font-weight: 600; margin-bottom: 12px; }
.sb-start p, .sb-message p { max-width: 68ch; line-height: 1.75; }
.sb-example { margin-top: 24px; color: var(--muted); }
.sb-drafts { margin-top: 28px; }
.sb-drafts h3, .sb-card h3, .sb-changes h3 { font-size: 14px; font-weight: 600; margin-bottom: 8px; }
.sb-drafts li { display: flex; align-items: baseline; justify-content: space-between; gap: 16px; padding-block: 8px;
  border-bottom: 1px solid var(--rule); }
.sb-link { text-align: left; text-decoration: underline; text-underline-offset: 3px; }
.sb-app-links { display: flex; flex-wrap: wrap; gap: 16px; }
.sb-message { margin-top: 16px; max-width: 92%; padding: 14px 16px; border: 1px solid var(--edge); border-radius: 12px;
  overflow-wrap: anywhere; }
.sb-message-user { margin-left: auto; background: var(--paper); border-color: transparent; }
.sb-message h3 { font-size: 13px; font-weight: 600; color: var(--muted); margin-bottom: 4px; }
.sb-message p { white-space: pre-wrap; }
.sb-extra { margin-top: 8px; font-size: 14px; }
.sb-trace { color: var(--muted); font-size: 12px; line-height: 1.6; }
.sb-existing { margin-top: 8px; line-height: 1.75; }
.sb-notes h4 { font-size: 13px; font-weight: 600; margin: 12px 0 4px; }
.sb-choices { margin-top: 12px; }
.sb-composer { margin-top: 24px; }
.sb-composer label, .sb-advanced label { display: block; font-weight: 500; margin-bottom: 8px; }
.sb-composer textarea { min-height: 110px; resize: vertical; }
.sb-privacy, .sb-muted { color: var(--muted); font-size: 13px; line-height: 1.6; }
.sb-privacy { margin-top: 10px; }
.sb-actions { display: flex; align-items: center; justify-content: flex-end; gap: 12px; margin-top: 12px; }
.sb-status { display: flex; align-items: center; gap: 8px; margin-top: 16px; color: var(--muted); }
.sb-draft-note { margin-top: 12px; }
.sb-preview { border-left: 1px solid var(--edge); padding-left: 36px; }
.sb-preview-heading { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 8px; }
.sb-empty { color: var(--muted); margin-top: 20px; max-width: 52ch; line-height: 1.75; }
.sb-card { margin-top: 12px; padding: 16px 20px; border: 1px solid var(--edge); border-radius: 12px; }
.sb-card dl > div { display: grid; grid-template-columns: 9rem minmax(0, 1fr); gap: 12px; padding-block: 6px;
  border-top: 1px solid var(--rule); line-height: 1.6; }
.sb-card dt { color: var(--muted); font-size: 13px; }
.sb-changes { margin-top: 16px; padding: 12px 16px; background: var(--active); border-radius: 10px; }
.sb-notes ul, .sb-changes ul, .sb-card ul, .sb-advanced ul { padding-left: 20px; list-style: disc; line-height: 1.75; }
.sb-part { font-size: 15px; font-weight: 600; margin: 28px 0 8px; }
.sb-table { max-width: 100%; overflow-x: auto; margin-top: 8px; }
.sb-table table, .sb-bars { border-collapse: collapse; font-size: 13px; }
.sb-table th, .sb-table td { padding: 6px 12px 6px 0; text-align: left; white-space: nowrap;
  border-bottom: 1px solid var(--rule); }
.sb-report { margin-top: 16px; }
.sb-report figcaption { font-weight: 500; margin-bottom: 6px; }
.sb-bars { width: 100%; }
.sb-bars th { width: 35%; padding: 4px 12px 4px 0; font-weight: 400; text-align: left; }
.sb-bars td { padding: 4px 0; }
.sb-bar-row { display: flex; align-items: center; gap: 8px; }
.sb-bar-track { flex: 1; }
.sb-bar { display: block; height: 12px; min-width: 2px; border-radius: 3px; background: var(--field); }
.sb-advanced { margin-top: 28px; padding-block: 12px; border-top: 1px solid var(--edge); }
.sb-advanced summary { cursor: pointer; padding-block: 8px; font-size: 14px; }
.sb-advanced h3 { font-size: 14px; font-weight: 600; margin: 16px 0 8px; }
.sb-code { font-family: monospace; font-size: 13px; overflow-x: auto; max-width: 100%; }
.sb-advanced button { margin-top: 12px; }
.sb-confirm { border-top: 1px solid var(--edge); margin-top: 24px; padding-top: 20px; }
.sb-confirm p { margin: 12px 0; line-height: 1.7; }
.sb-question { font-weight: 500; }
.sb-success { max-width: 680px; padding-block: 32px; }
.sb-success p { margin-bottom: 24px; line-height: 1.7; }
@media (max-width: 1100px) {
  .sb-workspace { grid-template-columns: minmax(0, 1fr); gap: 32px; }
  .sb-preview { border-left: 0; border-top: 1px solid var(--edge); padding: 24px 0 0; }
  .sb-messages { max-height: 50vh; min-height: 150px; }
}
</style>
