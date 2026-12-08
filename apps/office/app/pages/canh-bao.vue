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
import { ApiError } from '~/composables/useApi'
import { MAX_REASON, SILENCE_HOURS, candidates, silenceProblem } from '~/utils/alerts'
import type { AlertBoard, DirectoryUser } from '~/utils/alerts'

// Cảnh báo vận hành (F3.13, #660), chỉ quản trị đơn vị. Người nhận: bảng core.alert_recipients — Hasura chỉ cho chọn
// người trong danh bạ của đơn vị mình; chưa chọn ai thì mọi quản trị đơn vị nhận. Tắt tạm: Action alertSilences,
// silenceAlert, unsilenceAlert của svc-workflow gọi API của Alertmanager. Lệnh tắt có hiệu lực với cả bản cài nên trang
// hiện cả lệnh của đơn vị khác (chỉ mã đơn vị), chỉ gỡ được lệnh của đơn vị mình. Chọn, bỏ, tắt, gỡ đều vào sổ kiểm
// toán.

const PEOPLE = `{
  core_alert_recipients { user_id }
  core_users(where: {enabled: {_eq: true}}, order_by: {full_name: asc}) { id full_name username role }
}`
const PICK = 'mutation ($u: String!) { insert_core_alert_recipients_one(object: {user_id: $u}) { user_id } }'
const DROP = 'mutation ($u: String!) { delete_core_alert_recipients(where: {user_id: {_eq: $u}}) { affected_rows } }'
const FIELDS = `silences { id matchers alertname starts_at ends_at comment unit created_by mine }
  alerts { alertname summary }`
const BOARD = `{ alertSilences { ${FIELDS} } }`
const SILENCE = `mutation ($a: String!, $h: Int!, $c: String!) {
  silenceAlert(alertname: $a, hours: $h, comment: $c) { ${FIELDS} }
}`
const UNSILENCE = `mutation ($id: String!) { unsilenceAlert(id: $id) { ${FIELDS} } }`
// mã lỗi svc-workflow trả (alerts.py) → câu trong opsAlerts.error
const CODES = new Set(['not_yours', 'not_found', 'alertmanager_unavailable'])

const { t } = useI18n()
const { gql } = useApi()
const notice = useNotice()

const users = ref<DirectoryUser[]>([])
const chosen = ref<string[]>([])
const board = ref<AlertBoard>({ silences: [], alerts: [] })
const loaded = ref(false)
const failure = ref('')
const boardFailure = ref('')
const busy = ref(false)
const pick = ref('')
const form = reactive({ alertname: '', hours: 4, reason: '' })

const names = computed(() => new Map(users.value.map((u) => [u.id, u.full_name || u.username])))
const others = computed(() => candidates(users.value, chosen.value))
const problem = computed(() => silenceProblem(form.alertname, form.hours, form.reason))
const nameOf = (id: string | null) => (id ? names.value.get(id) ?? id : '')

function failed(e: unknown) {
  notice.error(e instanceof ApiError && e.code && CODES.has(e.code) ? t(`opsAlerts.error.${e.code}`) : errorText(t, e))
}

// Alertmanager không trả lời thì phần tắt tạm báo lỗi riêng, phần người nhận vẫn dùng được
async function loadBoard() {
  try {
    board.value = (await gql<{ alertSilences: AlertBoard }>(BOARD)).alertSilences
    boardFailure.value = ''
  } catch (e) {
    boardFailure.value = e instanceof ApiError && e.code && CODES.has(e.code)
      ? t(`opsAlerts.error.${e.code}`) : errorText(t, e)
  }
}

async function load() {
  busy.value = true
  failure.value = ''
  try {
    const data = await gql<{ core_alert_recipients: { user_id: string }[], core_users: DirectoryUser[] }>(PEOPLE)
    users.value = data.core_users
    chosen.value = data.core_alert_recipients.map((r) => r.user_id)
    await loadBoard()
    loaded.value = true
  } catch (e) {
    failure.value = errorText(t, e)
  } finally {
    busy.value = false
  }
}

async function run(job: () => Promise<void>) {
  busy.value = true
  try {
    await job()
  } catch (e) {
    failed(e)
  } finally {
    busy.value = false
  }
}

const addRecipient = () => run(async () => {
  await gql(PICK, { u: pick.value })
  chosen.value = [...chosen.value, pick.value]
  pick.value = ''
})
const removeRecipient = (id: string) => run(async () => {
  await gql(DROP, { u: id })
  chosen.value = chosen.value.filter((u) => u !== id)
})
const silence = () => run(async () => {
  board.value = (await gql<{ silenceAlert: AlertBoard }>(SILENCE,
    { a: form.alertname.trim(), h: form.hours, c: form.reason.trim() })).silenceAlert
  form.alertname = ''
  form.reason = ''
  notice.ok(t('opsAlerts.silenced'))
})
const unsilence = (id: string) => run(async () => {
  board.value = (await gql<{ unsilenceAlert: AlertBoard }>(UNSILENCE, { id })).unsilenceAlert
})

onMounted(load)
</script>

<template>
  <div>
    <PageHeader :title="t('opsAlerts.title')" :subtitle="t('opsAlerts.subtitle')">
      <button type="button" class="btn-secondary" :disabled="busy" @click="load">{{ t('app.refresh') }}</button>
    </PageHeader>
    <p v-if="failure" class="moc-state mb-6">{{ failure }}</p>
    <p v-else-if="!loaded" class="moc-loading">{{ t('app.loading') }}</p>

    <div v-if="loaded" class="moc-stack">
      <section class="moc-block" data-testid="alert-recipients">
        <h2 class="moc-block-title">{{ t('opsAlerts.recipients') }}</h2>
        <p class="moc-block-hint">
          {{ chosen.length ? t('opsAlerts.recipientsChosen') : t('opsAlerts.recipientsDefault') }}
        </p>
        <ul v-if="chosen.length" class="moc-rows mt-4">
          <li v-for="id in chosen" :key="id" class="flex items-center justify-between gap-3 text-sm">
            <span class="min-w-0 text-stone-800 wrap-anywhere">{{ nameOf(id) }}</span>
            <button
              type="button" class="btn-secondary !px-2.5 !py-1 !text-xs" :disabled="busy"
              :aria-label="t('opsAlerts.removeLabel', { name: nameOf(id) })" @click="removeRecipient(id)"
            >{{ t('opsAlerts.remove') }}</button>
          </li>
        </ul>
        <form class="mt-4 flex flex-wrap items-center gap-2" @submit.prevent="addRecipient">
          <label class="sr-only" for="alert-recipient">{{ t('opsAlerts.person') }}</label>
          <select id="alert-recipient" v-model="pick" class="input w-auto max-w-full" data-testid="alert-recipient">
            <option value="">{{ t('opsAlerts.choosePerson') }}</option>
            <option v-for="u in others" :key="u.id" :value="u.id">
              {{ u.full_name || u.username }} · {{ t(`role.${u.role}`) }}
            </option>
          </select>
          <button type="submit" class="btn-primary" :disabled="busy || !pick" data-testid="alert-recipient-add">
            {{ t('opsAlerts.add') }}
          </button>
        </form>
      </section>

      <section class="moc-block" data-testid="alert-silences">
        <h2 class="moc-block-title">{{ t('opsAlerts.silences') }}</h2>
        <p class="moc-block-hint">{{ t('opsAlerts.silencesHint') }}</p>
        <p v-if="boardFailure" class="moc-state mt-3">{{ boardFailure }}</p>
        <template v-else>
          <form class="mt-4 grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto]" @submit.prevent="silence">
            <div class="grid gap-3 sm:grid-cols-2">
              <div>
                <label class="text-[13px] text-stone-600" for="silence-alert">{{ t('opsAlerts.alertname') }}</label>
                <input
                  id="silence-alert" v-model="form.alertname" class="input mt-1" list="silence-alert-names"
                  autocomplete="off" spellcheck="false" maxlength="100" data-testid="silence-alert"
                >
                <datalist id="silence-alert-names">
                  <option v-for="a in board.alerts" :key="a.alertname" :value="a.alertname" :label="a.summary" />
                </datalist>
              </div>
              <div>
                <label class="text-[13px] text-stone-600" for="silence-hours">{{ t('opsAlerts.duration') }}</label>
                <select id="silence-hours" v-model.number="form.hours" class="input mt-1">
                  <option v-for="h in SILENCE_HOURS" :key="h" :value="h">
                    {{ t('opsAlerts.hours', { n: h }, h) }}
                  </option>
                </select>
              </div>
              <div class="sm:col-span-2">
                <label class="text-[13px] text-stone-600" for="silence-reason">{{ t('opsAlerts.reason') }}</label>
                <input
                  id="silence-reason" v-model="form.reason" class="input mt-1" :maxlength="MAX_REASON"
                  data-testid="silence-reason"
                >
              </div>
            </div>
            <div class="flex items-end">
              <button type="submit" class="btn-primary" :disabled="busy || !!problem" data-testid="silence-submit">
                {{ t('opsAlerts.silence') }}
              </button>
            </div>
          </form>

          <p v-if="!board.silences.length" class="moc-empty mt-4">{{ t('opsAlerts.noSilences') }}</p>
          <ul v-else class="moc-rows mt-4" data-testid="silence-list">
            <li v-for="s in board.silences" :key="s.id" class="text-sm">
              <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span class="font-medium text-stone-900 wrap-anywhere">{{ s.alertname ?? s.matchers }}</span>
                <span class="text-stone-600">{{ t('opsAlerts.until', { at: fmtDateTime(s.ends_at) }) }}</span>
                <span class="chip bg-stone-100 text-stone-700">
                  {{ s.mine ? nameOf(s.created_by) : s.unit ? t('opsAlerts.byUnit', { unit: s.unit })
                    : t('opsAlerts.byServer') }}
                </span>
                <button
                  v-if="s.mine" type="button" class="btn-secondary ml-auto !px-2.5 !py-1 !text-xs" :disabled="busy"
                  :aria-label="t('opsAlerts.unsilenceLabel', { name: s.alertname ?? s.matchers })"
                  @click="unsilence(s.id)"
                >{{ t('opsAlerts.unsilence') }}</button>
              </div>
              <p v-if="s.comment" class="mt-1.5 text-stone-700 wrap-anywhere">{{ s.comment }}</p>
            </li>
          </ul>
        </template>
      </section>
    </div>
  </div>
</template>
