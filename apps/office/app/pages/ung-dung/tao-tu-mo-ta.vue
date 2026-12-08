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
  specColumns, specProcess,
} from '~/utils/sinhBuilder'
import type { Choice, CreatedApp, DraftItem } from '~/utils/sinhBuilder'

// Trang dựng ứng dụng kiểu trò chuyện: cột trái (cuộc mới, nháp, ứng dụng đã tạo), hội thoại giữa với ô soạn dính đáy,
// ngăn Xem trước trượt từ phải (vẫn thấy hội thoại), popup <dialog> để xác nhận tạo/lưu, gỡ, xóa nháp.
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
const confirmDialog = ref<HTMLDialogElement | null>(null)
const removeDialog = ref<HTMLDialogElement | null>(null)
const deleteDialog = ref<HTMLDialogElement | null>(null)
const drawerTitle = ref<HTMLElement | null>(null)
const removeName = ref('')
const removing = ref(false)
const askDelete = ref<DraftItem | null>(null)
const drawer = ref(false)
const side = ref(true)
const tab = ref('form')
const crumb = useState<string>('sg-crumb', () => '')
const wide = () => import.meta.client && window.matchMedia('(min-width: 1100px)').matches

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
// popup xác nhận đang mở: lỗi của lần tạo/lưu hiện trong popup; kết quả chưa rõ thì đóng popup, lỗi về hội thoại
const confirming = computed(() => state.accepted && !state.created && !state.uncertain)
// Phần thêm (lựa chọn, bước, ứng dụng đã có) chỉ gắn với lời trợ lý mới nhất
const lastReply = computed(() => state.history.map((turn) => turn.vai).lastIndexOf('tro_ly'))
const spec = computed(() => { try { return state.draft ? parseSpec(state.draft) : null } catch { return null } })
const summary = computed(() => createSummary(spec.value, locale.value))
const columns = computed(() => specColumns(spec.value, locale.value))
const samples = computed(() => state.advice?.du_lieu_mau ?? [])
const reports = computed(() => sampleReports(spec.value, samples.value, locale.value))
const flow = computed(() => specProcess(spec.value, locale.value, {
  send: t('sinhBuilder.flow.send'), yes: t('sinhBuilder.flow.yes'), no: t('sinhBuilder.flow.no'),
  rejected: t('sinhBuilder.flow.rejected'), approved: t('sinhBuilder.flow.approved'),
}, (vai) => ['manager', 'director', 'tenant_admin', 'staff', 'clerk'].includes(vai) ? t(`role.${vai}`) : vai))
const approvalSteps = computed(() => flow.value?.nodes.filter((n) => n.kind === 'userTask').length ?? 0)
const card = computed(() => {
  const s = state.advice?.tom_tat
  if (!s) return []
  return ([['purpose', s.muc_dich], ['enters', s.ai_nhap], ['views', s.ai_xem], ['fields', s.thong_tin],
    ['reports', s.bao_cao], ['prints', s.mau_in]] as const).filter(([, value]) => value.length)
})
const tabs = computed(() => [
  card.value.length && 'summary', 'form', samples.value.length && columns.value.length && 'samples',
  samples.value.length && reports.value.length && 'reports', flow.value && 'flow',
  state.advice?.thay_doi.length && 'changes', 'advanced',
].filter((x): x is string => !!x))
const planError = (code: string) => t(`sinhBuilder.planError.${[
  'tat', 'qua_han_muc', 'bang_da_co', 'thieu_don_vi', 'ten_sai', 'ten_danh_rieng', 'kieu_sai', 'thieu',
  'qua_dai', 'lua_chon_sai', 'cot_khong_co', 'csdl_tu_choi', 'ten_trung', 'ky_tu_la', 'khong_sua_duoc',
  'khong_xoa_duoc', 'khong_ap_dung', 'ngoai_khoang', 'bang_khong_co', 'vai_trung', 'xac_nhan_sai', 'khong_co',
].includes(code) ? code : 'other'}`)
const cell = (value: unknown) => typeof value === 'boolean' ? t(value ? 'sinhBuilder.yes' : 'sinhBuilder.no')
  : value === null || value === undefined ? '' : Array.isArray(value) ? value.join(', ') : String(value)
const TEMPLATES = ['room', 'trip', 'research'] as const

async function ask(text: string) {
  await builder.consult(text)
  if (!state.error && text === message.value) message.value = ''
}
function onKey(e: KeyboardEvent) {
  // Enter gửi, Shift+Enter xuống dòng; đang gõ dở bằng bộ gõ tiếng Việt (composition) thì Enter là của bộ gõ
  if (e.key !== 'Enter' || e.shiftKey || e.isComposing || e.keyCode === 229) return
  e.preventDefault()
  if (!locked.value && message.value.trim()) void ask(message.value)
}
async function pick(choice: Choice) {
  // nút vừa bấm sẽ mất khi có lời mới: giữ tiêu điểm ở khung trò chuyện, lời mới được đọc qua aria-live
  conversation.value?.focus({ preventScroll: true })
  await builder.consult(choice.nhan)
}
async function openPreview() {
  drawer.value = true
  if (!tabs.value.includes(tab.value)) tab.value = 'form'
  await nextTick()
  drawerTitle.value?.focus()
}
function closePreview() {
  drawer.value = false
  composer.value?.focus()
}
function moveTab(step: number) {
  const list = tabs.value
  tab.value = list[(list.indexOf(tab.value) + step + list.length) % list.length]!
  void nextTick(() => document.getElementById(`sb-tab-${tab.value}`)?.focus())
}
function accept() {
  builder.accept()
}
function startOver() {
  builder.reset()
  removeName.value = ''
  removing.value = false
  drawer.value = false
  if (!allowed.value) return
  void builder.listDrafts()
  void builder.listApps()
}
function open(item: DraftItem) {
  if (item.bang) void builder.editApp(item.bang)
  else void builder.openDraft(item.id)
}
async function removeApp(item: CreatedApp) {
  if (state.editing !== item.bang) await builder.editApp(item.bang)
  if (state.editing === item.bang) removing.value = true
}
function confirmDelete() {
  if (askDelete.value) void builder.deleteDraft(askDelete.value.id)
  askDelete.value = null
}
// popup giữ tiêu điểm (showModal); Esc khi đang tạo, đang gỡ thì không đóng được vì kết quả chưa rõ
function sync(dialog: HTMLDialogElement | null, show: boolean) {
  if (!dialog) return
  if (show && !dialog.open) dialog.showModal()
  else if (!show && dialog.open) dialog.close()
}
function holdWhileBusy(e: Event) {
  if (state.busy === 'create' || state.busy === 'remove') e.preventDefault()
}
watch(confirming, async (show) => {
  sync(confirmDialog.value, show)
  if (show) { await nextTick(); confirmText.value?.focus() }
}, { flush: 'post' })
watch(() => removing.value && !state.removed && editing.value, (show) => sync(removeDialog.value, show),
  { flush: 'post' })
watch(askDelete, (item) => sync(deleteDialog.value, !!item), { flush: 'post' })
// đề xuất mới trên màn rộng: mở sẵn ngăn xem trước như một khung bên cạnh hội thoại
watch(hasPreview, (now, before) => { if (now && !before && wide()) drawer.value = true })
watch(tabs, (list) => { if (!list.includes(tab.value)) tab.value = 'form' })
// tạo, lưu, gỡ xong: đóng ngăn xem trước, tải lại cột trái (ứng dụng mới, nháp đã gắn ứng dụng)
watch(() => !!(state.created || state.removed), (done) => {
  if (!done || !allowed.value) return
  drawer.value = false
  void builder.listDrafts()
  void builder.listApps()
})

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
watch(() => [state.history.length, state.busy, state.created, state.removed], async () => {
  await nextTick()
  conversation.value?.lastElementChild?.scrollIntoView({ block: 'end' })
})
watch(() => `${auth.claims.value?.userId}:${auth.claims.value?.tenantId}:${auth.claims.value?.role}`, () => {
  startOver()
  message.value = ''
}, { immediate: true })
onMounted(() => {
  crumb.value = t('sinhBuilder.title')
  side.value = wide()
})
onBeforeUnmount(() => builder.cancel(true))
</script>

<template>
  <div class="sb" :class="{ 'has-drawer': drawer, 'has-side': side }">
    <p v-if="!allowed" class="moc-state" role="alert" data-testid="sinh-builder-denied">
      {{ t('sinhBuilder.denied') }}
    </p>
    <template v-else>
      <nav id="sb-side" class="sb-side" :aria-label="t('sinhBuilder.history')">
        <button type="button" class="btn-secondary sb-new" :disabled="!!state.busy" data-testid="sinh-new"
                @click="startOver">
          {{ t('sinhBuilder.newChat') }}
        </button>
        <section v-if="state.drafts.length" data-testid="sinh-drafts">
          <h2>{{ t('sinhBuilder.drafts') }}</h2>
          <ul>
            <li v-for="item in state.drafts" :key="item.id" :class="{ 'is-current': item.id === state.draftId }">
              <button type="button" class="sb-side-item" :disabled="locked"
                      :data-testid="item.bang ? 'sinh-edit' : 'sinh-resume'" @click="open(item)">
                <span>{{ item.tieu_de }}</span>
                <small v-if="item.bang">{{ t('sinhBuilder.createdTag') }}</small>
              </button>
              <details class="sb-more">
                <summary :aria-label="t('sinhBuilder.more', { name: item.tieu_de })">⋯</summary>
                <div>
                  <button type="button" :disabled="locked" data-testid="sinh-draft-delete"
                          @click="askDelete = item">{{ t('sinhBuilder.delete') }}</button>
                </div>
              </details>
            </li>
          </ul>
        </section>
        <section v-if="state.apps.length" data-testid="sinh-apps">
          <h2>{{ t('sinhBuilder.apps') }}</h2>
          <ul>
            <li v-for="item in state.apps" :key="item.bang" :class="{ 'is-current': item.bang === state.editing }">
              <button type="button" class="sb-side-item" :disabled="locked" data-testid="sinh-edit"
                      :aria-label="t('sinhBuilder.editNamed', { name: item.nhan })" @click="builder.editApp(item.bang)">
                <span>{{ item.nhan }}</span>
              </button>
              <details class="sb-more">
                <summary :aria-label="t('sinhBuilder.more', { name: item.nhan })">⋯</summary>
                <div>
                  <a :href="`/sinh/#/${item.bang}`">{{ t('sinhBuilder.open') }}</a>
                  <button type="button" :disabled="locked" @click="removeApp(item)">
                    {{ t('sinhBuilder.remove.title') }}
                  </button>
                </div>
              </details>
            </li>
          </ul>
        </section>
        <p v-if="state.draftError === 'list'" class="sb-muted" role="status">{{ t('sinhBuilder.draftError.list') }}</p>
      </nav>

      <section class="sb-chat" :aria-label="t('sinhBuilder.conversation')">
        <header class="sb-head">
          <button type="button" class="btn-ghost sb-toggle" aria-controls="sb-side" :aria-expanded="side"
                  :aria-label="t('sinhBuilder.history')" @click="side = !side">
            <svg viewBox="0 0 24 24" class="h-5 w-5" aria-hidden="true" fill="none" stroke="currentColor"
                 stroke-width="1.8">
              <rect x="3.5" y="4.5" width="17" height="15" rx="2.5" /><path d="M9.5 4.5v15" />
            </svg>
          </button>
          <h1>{{ t('sinhBuilder.title') }}</h1>
          <p v-if="editing && !state.removed" class="sb-editing" data-testid="sinh-editing">
            <span>{{ t('sinhBuilder.editing', { name: state.editName || state.editing }) }}</span>
            <button type="button" :disabled="!!state.busy" :aria-label="t('sinhBuilder.leaveEdit')"
                    data-testid="sinh-leave-edit" @click="startOver">×</button>
          </p>
          <button v-if="editing && !state.removed" type="button" class="btn-ghost sb-danger-text" :disabled="locked"
                  data-testid="sinh-remove" @click="removing = true">{{ t('sinhBuilder.remove.title') }}</button>
        </header>

        <div v-if="!state.history.length && !state.draft && !state.busy" class="sg-ask-empty">
          <h2>{{ t('sinhBuilder.start') }}</h2>
          <ul class="sg-turn-chips sb-templates" :aria-label="t('sinhBuilder.templates')">
            <li v-for="key in TEMPLATES" :key="key">
              <button type="button" :disabled="locked" :data-testid="`sinh-template-${key}`"
                      @click="ask(t(`sinhBuilder.template.${key}.ask`))">
                {{ t(`sinhBuilder.template.${key}.label`) }}
              </button>
            </li>
          </ul>
        </div>

        <div ref="conversation" class="sb-thread" role="log" aria-live="polite" tabindex="-1"
             :aria-label="t('sinhBuilder.conversation')">
          <article v-for="(turn, index) in state.history" :key="index" class="sg-turn"
                   :class="turn.vai === 'nguoi' ? 'sg-turn-q' : 'sg-turn-a'">
            <h3 class="sr-only">{{ t(turn.vai === 'nguoi' ? 'sinhBuilder.you' : 'sinhBuilder.assistant') }}</h3>
            <p v-if="index === lastReply && state.advice?.buoc.length" class="sb-trace" data-testid="sinh-steps">
              {{ state.advice.buoc.map((step) => step.tom_tat).join(' · ') }}
            </p>
            <p :class="turn.vai === 'nguoi' ? 'sg-turn-bubble' : 'sb-reply'">{{ turn.noi_dung }}</p>
            <div v-if="index === lastReply && state.advice" class="sb-extra">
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
              <div v-if="state.advice.lua_chon.length" class="sg-turn-chips" role="group"
                   :aria-label="t('sinhBuilder.choices')">
                <button v-for="choice in state.advice.lua_chon" :key="choice.nhan" type="button" :disabled="locked"
                        data-testid="sinh-choice" @click="pick(choice)">{{ choice.nhan }}</button>
                <button type="button" :disabled="locked" data-testid="sinh-choice-other"
                        @click="composer?.focus()">{{ t('sinhBuilder.other') }}</button>
              </div>
            </div>
          </article>

          <article v-if="state.draft && !state.created && !state.removed" class="sg-turn sg-turn-a">
            <div class="sb-proposal" data-testid="sinh-proposal">
              <h3>{{ summary.name }}</h3>
              <p class="sb-muted">
                {{ t('sinhBuilder.count', { fields: summary.fields, reports: summary.reports }) }}<template
                  v-if="approvalSteps"> · {{ t('sinhBuilder.steps', { n: approvalSteps }) }}</template>
              </p>
              <div v-if="state.plan?.loi.length" role="alert" class="moc-state" data-testid="sinh-plan-errors">
                <p>{{ t('sinhBuilder.fixPlan') }}</p>
                <ul><li v-for="(item, i) in state.plan.loi" :key="i">
                  {{ planError(item.ma) }} <code v-if="item.duong">({{ item.duong }})</code>
                </li></ul>
              </div>
              <div class="sg-turn-chips">
                <button type="button" :disabled="!hasPreview" aria-controls="sb-drawer" :aria-expanded="drawer"
                        data-testid="sinh-open-preview" @click="openPreview">{{ t('sinhBuilder.preview') }}</button>
                <button type="button" class="sb-chip-primary" :disabled="!canAccept" data-testid="sinh-accept"
                        @click="accept">{{ t(editing ? 'sinhBuilder.save' : 'sinhBuilder.accept') }}</button>
                <button type="button" :disabled="locked" @click="composer?.focus()">
                  {{ t('sinhBuilder.keepEditing') }}
                </button>
              </div>
            </div>
          </article>

          <article v-if="state.created" class="sg-turn sg-turn-a" role="status" data-testid="sinh-builder-success">
            <p class="sb-reply sb-done">
              {{ t(editing ? 'sinhBuilder.saved' : 'sinhBuilder.success', { name: summary.name }) }}
            </p>
            <div class="sg-turn-chips">
              <a :href="state.created" class="btn-primary">{{ t('sinhBuilder.open') }}</a>
              <button type="button" @click="startOver">{{ t('sinhBuilder.another') }}</button>
            </div>
          </article>
          <article v-if="state.removed" class="sg-turn sg-turn-a" role="status" data-testid="sinh-removed">
            <p class="sb-reply sb-done">{{ t('sinhBuilder.remove.done', { name: state.removed }) }}</p>
            <div class="sg-turn-chips">
              <button type="button" @click="startOver">{{ t('sinhBuilder.another') }}</button>
              <NuxtLink to="/ung-dung" class="btn-secondary">{{ t('sinhBuilder.back') }}</NuxtLink>
            </div>
          </article>

          <div v-if="state.busy && state.busy !== 'create' && state.busy !== 'remove'" class="sg-turn sg-turn-a">
            <p class="sb-typing" role="status" data-testid="sinh-busy">
              <span aria-hidden="true"><i /><i /><i /></span>
              {{ t('sinhBuilder.waiting') }}
              <button type="button" class="btn-ghost" @click="builder.cancel()">{{ t('sinhBuilder.cancel') }}</button>
            </p>
          </div>
          <div v-if="state.error && !confirming" class="moc-state" role="alert" data-testid="sinh-error">
            {{ t(`sinhBuilder.error.${state.error}`) }}
            <button v-if="state.error === 'session'" class="btn-secondary" @click="auth.login()">
              {{ t('sinhBuilder.login') }}
            </button>
            <a v-if="state.uncertain" href="/sinh/" class="underline">{{ t('sinhBuilder.checkApps') }}</a>
          </div>
          <p v-if="state.draftError && state.draftError !== 'list'" class="sb-muted" role="status"
             data-testid="sinh-draft-error">{{ t(`sinhBuilder.draftError.${state.draftError}`) }}</p>
        </div>

        <form class="sg-ask-dock" @submit.prevent="ask(message)">
          <div class="sg-composer">
            <label class="sr-only" for="sb-message">{{ t('sinhBuilder.placeholder') }}</label>
            <textarea id="sb-message" ref="composer" v-model="message" class="sg-composer-input" rows="1"
                      maxlength="4000" :disabled="locked" :placeholder="t('sinhBuilder.placeholder')"
                      data-testid="sinh-message" @keydown="onKey" />
            <div class="sg-composer-bar">
              <button type="submit" class="btn-primary sg-composer-send" :disabled="locked || !message.trim()"
                      data-testid="sinh-consult">{{ t('sinhBuilder.send') }}</button>
            </div>
          </div>
          <p class="sg-composer-hint">{{ t('sinhBuilder.privacy') }}</p>
        </form>
      </section>

      <aside v-show="drawer" id="sb-drawer" class="sb-drawer" aria-labelledby="sb-drawer-title"
             :aria-busy="!!state.busy" @keydown.esc="closePreview">
        <div class="sb-drawer-head">
          <h2 id="sb-drawer-title" ref="drawerTitle" tabindex="-1">{{ t('sinhBuilder.preview') }}</h2>
          <button type="button" class="btn-ghost" :aria-label="t('sinhBuilder.closePreview')"
                  data-testid="sinh-close-preview" @click="closePreview">×</button>
        </div>
        <div class="sb-tabs" role="tablist" :aria-label="t('sinhBuilder.preview')"
             @keydown.right.prevent="moveTab(1)" @keydown.left.prevent="moveTab(-1)">
          <button v-for="key in tabs" :id="`sb-tab-${key}`" :key="key" type="button" role="tab"
                  :aria-selected="tab === key" :aria-controls="`sb-panel-${key}`" :tabindex="tab === key ? 0 : -1"
                  :data-testid="`sinh-tab-${key}`" @click="tab = key">{{ t(`sinhBuilder.tab.${key}`) }}</button>
        </div>

        <div v-if="tabs.includes('summary')" v-show="tab === 'summary'" id="sb-panel-summary" role="tabpanel"
             aria-labelledby="sb-tab-summary" class="sb-panel" data-testid="sinh-summary">
          <dl class="sb-card">
            <div v-for="[key, value] in card" :key="key">
              <dt>{{ t(`sinhBuilder.card.${key}`) }}</dt>
              <dd>
                <ul v-if="Array.isArray(value)"><li v-for="item in value" :key="item">{{ item }}</li></ul>
                <template v-else>{{ value }}</template>
              </dd>
            </div>
          </dl>
        </div>
        <div v-show="tab === 'form'" id="sb-panel-form" role="tabpanel" aria-labelledby="sb-tab-form"
             class="sb-panel">
          <p v-if="previewFailed" class="moc-state" role="alert">{{ t('sinhBuilder.previewFailed') }}</p>
          <div ref="preview" data-testid="sinh-form-preview" />
          <p v-if="tried" role="status" class="sb-muted">{{ t('sinhBuilder.tried') }}</p>
        </div>
        <div v-if="tabs.includes('samples')" v-show="tab === 'samples'" id="sb-panel-samples" role="tabpanel"
             aria-labelledby="sb-tab-samples" class="sb-panel">
          <div class="sb-table" role="region" tabindex="0" :aria-label="t('sinhBuilder.tab.samples')"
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
        </div>
        <div v-if="tabs.includes('reports')" v-show="tab === 'reports'" id="sb-panel-reports" role="tabpanel"
             aria-labelledby="sb-tab-reports" class="sb-panel">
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
        </div>
        <div v-if="flow" v-show="tab === 'flow'" id="sb-panel-flow" role="tabpanel" aria-labelledby="sb-tab-flow"
             class="sb-panel" data-testid="sinh-flow">
          <ProcessDiagram :diagram="flow" title-id="sb-tab-flow" :label="t('sinhBuilder.flow.label')" plain />
        </div>
        <div v-if="tabs.includes('changes')" v-show="tab === 'changes'" id="sb-panel-changes" role="tabpanel"
             aria-labelledby="sb-tab-changes" class="sb-panel" data-testid="sinh-changes">
          <ul class="sb-list"><li v-for="item in state.advice?.thay_doi" :key="item">{{ item }}</li></ul>
        </div>
        <div v-show="tab === 'advanced'" id="sb-panel-advanced" role="tabpanel" aria-labelledby="sb-tab-advanced"
             class="sb-panel">
          <label for="sb-spec">{{ t('sinhBuilder.spec') }}</label>
          <textarea id="sb-spec" :value="state.draft" class="input sb-code" rows="12" :disabled="locked"
                    spellcheck="false" data-testid="sinh-spec"
                    @input="builder.edit(($event.target as HTMLTextAreaElement).value)" />
          <button class="btn-secondary" :disabled="locked || !state.draft" data-testid="sinh-preview-again"
                  @click="builder.preview()">{{ t('sinhBuilder.recheck') }}</button>
          <template v-if="state.plan?.thao_tac?.length">
            <h3>{{ t('sinhBuilder.beforeCreate') }}</h3>
            <ul class="sb-list"><li v-for="item in state.plan.thao_tac" :key="item">{{ item }}</li></ul>
          </template>
          <template v-if="state.plan?.sql">
            <h3>{{ t('sinhBuilder.sql') }}</h3>
            <pre class="sb-code" role="region" tabindex="0"
                 :aria-label="t('sinhBuilder.sql')">{{ state.plan.sql }}</pre>
          </template>
        </div>
      </aside>

      <dialog ref="confirmDialog" class="sb-dialog" aria-labelledby="sb-confirm-text" @cancel="holdWhileBusy"
              @close="state.busy !== 'create' && (state.accepted = false)">
        <p id="sb-confirm-text" ref="confirmText" tabindex="-1" class="sb-question" data-testid="sinh-confirm">
          {{ t(editing ? 'sinhBuilder.confirmSave' : 'sinhBuilder.confirmCreate', createSummary(spec, locale)) }}
        </p>
        <p class="sb-muted">{{ t(editing ? 'sinhBuilder.sharedEdit' : 'sinhBuilder.shared') }}</p>
        <p v-if="state.busy === 'create'" class="sb-typing" role="status">
          <WaitMark class="h-5 w-5" />{{ t(editing ? 'sinhBuilder.saving' : 'sinhBuilder.creating') }}
        </p>
        <p v-if="state.error" class="moc-state" role="alert">
          {{ t(`sinhBuilder.error.${state.error}`) }}
          <button v-if="state.error === 'session'" class="btn-secondary" @click="auth.login()">
            {{ t('sinhBuilder.login') }}
          </button>
        </p>
        <div class="sb-actions">
          <button type="button" class="btn-secondary" :disabled="!!state.busy" @click="state.accepted = false">
            {{ t('sinhBuilder.notYet') }}
          </button>
          <button type="button" class="btn-primary" :disabled="locked" data-testid="sinh-create"
                  @click="builder.create()">
            {{ t(editing ? 'sinhBuilder.saveNow' : 'sinhBuilder.create') }}
          </button>
        </div>
      </dialog>

      <dialog ref="removeDialog" class="sb-dialog sb-dialog-danger" aria-labelledby="sb-remove-title"
              @cancel="holdWhileBusy" @close="removing = false">
        <h2 id="sb-remove-title">{{ t('sinhBuilder.remove.title') }}</h2>
        <p>{{ t('sinhBuilder.remove.hint') }}</p>
        <label for="sb-remove-name">{{ t('sinhBuilder.remove.label', { name: state.editName }) }}</label>
        <input id="sb-remove-name" v-model="removeName" class="input" autocomplete="off" :disabled="!!state.busy"
               data-testid="sinh-remove-name">
        <p v-if="state.removeError" class="moc-state" role="alert" data-testid="sinh-remove-error">
          {{ planError(state.removeError) }}
        </p>
        <p v-if="state.error && removing" class="moc-state" role="alert">{{ t(`sinhBuilder.error.${state.error}`) }}</p>
        <div class="sb-actions">
          <button type="button" class="btn-secondary" :disabled="!!state.busy" @click="removing = false">
            {{ t('sinhBuilder.dismiss') }}
          </button>
          <button type="button" class="btn-primary sb-danger" data-testid="sinh-remove-confirm"
                  :disabled="!!state.busy || removeName.trim() !== state.editName" @click="builder.remove(removeName)">
            {{ state.busy === 'remove' ? t('sinhBuilder.removing') : t('sinhBuilder.remove.button') }}
          </button>
        </div>
      </dialog>

      <dialog ref="deleteDialog" class="sb-dialog" aria-labelledby="sb-delete-text" @close="askDelete = null">
        <p id="sb-delete-text" class="sb-question">
          {{ t('sinhBuilder.deleteConfirm', { title: askDelete?.tieu_de ?? '' }) }}
        </p>
        <div class="sb-actions">
          <button type="button" class="btn-secondary" @click="askDelete = null">{{ t('sinhBuilder.dismiss') }}</button>
          <button type="button" class="btn-primary sb-danger" data-testid="sinh-draft-delete-confirm"
                  @click="confirmDelete">{{ t('sinhBuilder.delete') }}</button>
        </div>
      </dialog>
    </template>
  </div>
</template>

<style scoped>
:global(.moc-sheet:has(> .sb)) { padding-bottom: 0; }
/* Lưới: cột trái 248px (ẩn được) + hội thoại; ngăn xem trước cố định bên phải, màn rộng thì hội thoại chừa chỗ */
.sb { display: grid; grid-template-columns: minmax(0, 1fr); gap: 0 28px; min-height: calc(100dvh - 96px); }
.sb.has-side { grid-template-columns: 248px minmax(0, 1fr); }
.sb-side { display: none; }
.sb.has-side .sb-side {
  display: flex; flex-direction: column; gap: 20px; position: sticky; top: 16px; align-self: start;
  max-height: calc(100dvh - 112px); overflow-y: auto; padding-right: 4px;
}
.sb-new { width: 100%; justify-content: flex-start; }
.sb-side h2 { margin-bottom: 6px; font-size: 12px; font-weight: 600; color: var(--muted); }
.sb-side li { position: relative; display: flex; align-items: center; border-radius: 8px; }
.sb-side li:hover, .sb-side li.is-current { background: var(--active); }
.sb-side-item {
  flex: 1; min-width: 0; min-height: 40px; padding: 8px 10px; display: flex; align-items: baseline; gap: 6px;
  text-align: left; font-size: 14px;
}
.sb-side-item span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.sb-side-item small { flex: none; font-size: 12px; color: var(--muted); }
.sb-more summary {
  list-style: none; cursor: pointer; min-width: 32px; min-height: 40px; display: grid; place-items: center;
  border-radius: 8px; color: var(--muted);
}
.sb-more summary::-webkit-details-marker { display: none; }
.sb-more > div {
  position: absolute; right: 0; top: 100%; z-index: 30; min-width: 160px; display: grid; padding: 4px;
  background: #fff; border: 1px solid var(--edge); border-radius: 10px; box-shadow: 0 6px 20px #10201b1f;
}
.sb-more > div > * { min-height: 36px; padding: 6px 10px; text-align: left; font-size: 14px; border-radius: 6px; }
.sb-more > div > *:hover { background: var(--paper); }

.sb-chat { display: flex; flex-direction: column; min-width: 0; }
.sb-chat > * { width: 100%; max-width: 760px; margin-inline: auto; }
.sb-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; padding-bottom: 12px; }
.sb-head h1 { font-size: 18px; font-weight: 600; margin-right: auto; }
.sb-toggle { min-height: 40px; padding-inline: 8px; }
.sb-editing {
  display: inline-flex; align-items: center; gap: 4px; padding: 2px 4px 2px 12px; font-size: 13px;
  background: var(--color-brand-50); border: 1px solid var(--edge); border-radius: 999px;
}
.sb-editing button { min-width: 32px; min-height: 32px; border-radius: 999px; font-size: 16px; }
.sb-danger-text { color: #b42318; }
.sb-templates { justify-content: center; margin-top: 20px; }
.sb-thread { flex: 1; display: flex; flex-direction: column; gap: 28px; padding: 8px 0 24px; }
.sb-thread:focus { outline: none; }
.sb-thread:empty { flex: 0; padding: 0; }
.sb-reply { font-size: 15px; line-height: 1.65; white-space: pre-wrap; overflow-wrap: anywhere; }
.sb-done { font-weight: 600; }
.sb-trace { margin-bottom: 6px; font-size: 12px; color: var(--muted); }
.sb-extra { margin-top: 10px; font-size: 14px; line-height: 1.6; }
.sb-notes h4 { margin: 10px 0 2px; font-size: 13px; font-weight: 600; }
.sb-notes ul, .sb-list, .sb-card ul { padding-left: 20px; list-style: disc; line-height: 1.7; }
.sb-existing { margin-top: 6px; }
.sb-proposal { padding: 14px 16px; border: 1px solid var(--edge); border-radius: 14px; background: #fff; }
.sb-proposal h3 { font-size: 16px; font-weight: 600; }
.sb-proposal .moc-state { margin-top: 10px; }
.sb-chip-primary:not(:disabled) { color: #fff !important; background: var(--color-brand-700) !important; }
.sb-typing { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 14px; color: var(--muted); }
.sb-typing > span { display: inline-flex; gap: 3px; }
.sb-typing i { width: 6px; height: 6px; border-radius: 50%; background: currentColor; animation: sb-dot 1.2s infinite; }
.sb-typing i:nth-child(2) { animation-delay: .2s; }
.sb-typing i:nth-child(3) { animation-delay: .4s; }
@keyframes sb-dot { 0%, 80%, 100% { opacity: .25 } 40% { opacity: 1 } }
@media (prefers-reduced-motion: reduce) { .sb-typing i { animation: none; } }
.sb-muted { color: var(--muted); font-size: 13px; line-height: 1.6; }

.sb-drawer {
  position: fixed; top: 0; right: 0; bottom: 0; z-index: 50; width: min(520px, 100vw); display: flex;
  flex-direction: column; background: #fff; border-left: 1px solid var(--edge); box-shadow: -8px 0 24px #10201b14;
  overflow-y: auto;
}
.sb-drawer-head {
  display: flex; align-items: center; justify-content: space-between; padding: 14px 16px 8px 20px;
}
.sb-drawer-head h2 { font-size: 16px; font-weight: 600; }
.sb-drawer-head h2:focus { outline: none; }
.sb-drawer-head button { min-width: 40px; font-size: 20px; }
.sb-tabs { display: flex; flex-wrap: wrap; gap: 0 2px; padding: 0 12px; border-bottom: 1px solid var(--edge); }
.sb-tabs button {
  flex: none; min-height: 40px; padding: 8px; font-size: 14px; color: var(--muted);
  border-bottom: 2px solid transparent;
}
.sb-tabs button[aria-selected="true"] { color: var(--text); font-weight: 600; border-color: var(--color-brand-700); }
.sb-panel { padding: 16px 20px 28px; }
.sb-panel h3 { margin: 16px 0 6px; font-size: 14px; font-weight: 600; }
.sb-panel label { display: block; margin-bottom: 6px; font-size: 14px; font-weight: 500; }
.sb-panel > button { margin-top: 10px; }
.sb-card > div { display: grid; grid-template-columns: 7rem minmax(0, 1fr); gap: 10px; padding-block: 8px;
  border-top: 1px solid var(--rule); line-height: 1.6; }
.sb-card dt { color: var(--muted); font-size: 13px; }
.sb-table { max-width: 100%; overflow-x: auto; }
.sb-table table, .sb-bars { border-collapse: collapse; font-size: 13px; }
.sb-table th, .sb-table td { padding: 6px 12px 6px 0; text-align: left; white-space: nowrap;
  border-bottom: 1px solid var(--rule); }
.sb-report + .sb-report { margin-top: 20px; }
.sb-report figcaption { font-weight: 500; margin-bottom: 6px; }
.sb-bars { width: 100%; }
.sb-bars th { width: 35%; padding: 4px 12px 4px 0; font-weight: 400; text-align: left; }
.sb-bars td { padding: 4px 0; }
.sb-bar-row { display: flex; align-items: center; gap: 8px; }
.sb-bar-track { flex: 1; }
.sb-bar { display: block; height: 12px; min-width: 2px; border-radius: 3px; background: var(--field); }
.sb-code { font-family: monospace; font-size: 13px; overflow-x: auto; max-width: 100%; }

/* preflight đặt margin 0 cho mọi phần tử: trả lại margin auto để <dialog> nằm giữa màn hình */
.sb-dialog {
  margin: auto; width: min(480px, calc(100vw - 32px)); padding: 24px;
  border: 1px solid var(--edge); border-radius: 16px;
  box-shadow: 0 20px 50px #10201b33;
}
.sb-dialog::backdrop { background: #10201b66; }
.sb-dialog h2 { font-size: 17px; font-weight: 600; margin-bottom: 8px; }
.sb-dialog p { margin-bottom: 12px; line-height: 1.6; }
.sb-dialog label { display: block; margin: 4px 0 6px; font-weight: 500; }
.sb-dialog-danger { border-top: 4px solid #b42318; }
.sb-question { font-weight: 500; }
.sb-question:focus { outline: none; }
.sb-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 10px; margin-top: 16px; }
.sb-danger:not(:disabled) { background: #b42318; }
.sb-danger:not(:disabled):hover { background: #912018; }

@media (min-width: 1100px) {
  .sb.has-drawer { padding-right: min(520px, 40vw); }
  .sb.has-drawer .sb-drawer { width: min(520px, 40vw); }
}
@media (max-width: 1099px) {
  .sb.has-side { grid-template-columns: minmax(0, 1fr); }
  .sb.has-side .sb-side {
    position: fixed; inset: 0 auto 0 0; z-index: 45; width: min(300px, 85vw); max-height: none; padding: 16px;
    background: #fff; border-right: 1px solid var(--edge); box-shadow: 8px 0 24px #10201b1f;
  }
}
</style>
