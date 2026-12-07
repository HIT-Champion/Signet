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
import {
  DETAIL_QUERY, DETAIL_REFRESH_MS, LIST_QUERY, LIST_REFRESH_MS, PAGE_SIZE, STATES, STEP_KINDS, createRequestSlot,
  pageInfo, processLabel, rowStatus,
} from '~/utils/processMonitor'
import type { MonitorState, ProcessInstanceDetail, ProcessInstanceRow } from '~/utils/processMonitor'

// Giám sát quy trình (#603), chỉ lãnh đạo: mọi phiên Flowable của đơn vị — văn bản lẫn đơn của ứng dụng cắm thêm —
// từ Action processInstances; bấm một phiên thì Action processInstance trả sơ đồ (vẽ từ BPMN của đúng bản đã deploy,
// ứng dụng mới cài vẽ được ngay) và các bước theo thời gian. Danh sách tự làm mới 15 giây, phiên đang mở 5 giây; tab
// ẩn thì thôi, hiện lại thì tải ngay. Hasura từ chối vai trò khác, nên trang chỉ gọi khi là lãnh đạo.
const { t } = useI18n()
const { gql } = useApi()
const claims = useAuth().claims
const allowed = computed(() => claims.value?.role === 'director')

const state = ref<MonitorState>('running')
const offset = ref(0)
const rows = ref<ProcessInstanceRow[]>([])
const total = ref(0)
const loaded = ref(false)
const failure = ref('')
const selected = ref<string | null>(null)
const detail = ref<ProcessInstanceDetail | null>(null)
const detailFailure = ref('')
const listRequest = createRequestSlot()
const detailRequest = createRequestSlot()
let listTimer: ReturnType<typeof setInterval> | undefined
let detailTimer: ReturnType<typeof setInterval> | undefined

async function loadList(replace = false) {
  const request = listRequest.begin(replace)
  if (!request) return
  const want = { state: state.value, offset: offset.value, limit: PAGE_SIZE }
  try {
    const data = await gql<{ processInstances: { total: number; items: ProcessInstanceRow[] } }>(LIST_QUERY, want)
    if (!request.isCurrent()) return
    rows.value = data.processInstances.items
    total.value = data.processInstances.total
    failure.value = ''
    loaded.value = true
  } catch (e) {
    if (request.isCurrent()) failure.value = errorText(t, e)
  } finally {
    request.finish()
  }
}

async function loadDetail(replace = false) {
  const want = selected.value
  if (!want) return
  const request = detailRequest.begin(replace)
  if (!request) return
  try {
    const data = await gql<{ processInstance: ProcessInstanceDetail }>(DETAIL_QUERY, { id: want })
    if (!request.isCurrent()) return
    detail.value = data.processInstance
    detailFailure.value = ''
  } catch (e) {
    if (request.isCurrent()) detailFailure.value = errorText(t, e)
  } finally {
    request.finish()
  }
}

function choose(id: string) {
  if (selected.value === id) return
  selected.value = id
  detail.value = null
  detailFailure.value = ''
  void loadDetail(true)
}
function show(next: MonitorState) {
  state.value = next
  offset.value = 0
  void loadList(true)
}
function turn(by: number) {
  offset.value = Math.max(0, offset.value + by * PAGE_SIZE)
  void loadList(true)
}
function refresh() {
  void loadList()
  void loadDetail()
}

function onVisible() {
  if (!document.hidden) refresh()
}
onMounted(() => {
  if (!allowed.value) return
  void loadList()
  listTimer = setInterval(() => { if (!document.hidden) void loadList() }, LIST_REFRESH_MS)
  detailTimer = setInterval(() => { if (!document.hidden) void loadDetail() }, DETAIL_REFRESH_MS)
  document.addEventListener('visibilitychange', onVisible)
})
onBeforeUnmount(() => {
  listRequest.invalidate()
  detailRequest.invalidate()
  clearInterval(listTimer)
  clearInterval(detailTimer)
  document.removeEventListener('visibilitychange', onVisible)
})

const paging = computed(() => pageInfo(offset.value, total.value))
const detailState = computed(() => (detail.value ? 'ready' : detailFailure.value ? 'error' : 'loading'))
function kindLabel(kind: string) {
  return (STEP_KINDS as readonly string[]).includes(kind) ? t(`monitor.kind.${kind}`) : kind
}
</script>

<template>
  <div>
    <PageHeader :title="t('monitor.title')" :subtitle="t('monitor.subtitle')">
      <button v-if="allowed" class="btn-secondary" @click="refresh">{{ t('app.refresh') }}</button>
    </PageHeader>
    <p v-if="!allowed" class="moc-empty">{{ t('monitor.forbidden') }}</p>

    <div v-else class="moc-stack">
      <p class="moc-note">{{ t('monitor.hint') }}</p>
      <div class="flex flex-wrap items-center gap-2" role="group" :aria-label="t('monitor.filter')">
        <button v-for="s in STATES" :key="s" type="button" :class="s === state ? 'btn-primary' : 'btn-secondary'"
          :aria-pressed="s === state" :data-testid="`monitor-state-${s}`" @click="show(s)">
          {{ t(`monitor.state.${s}`) }}
        </button>
        <span v-if="loaded" class="text-sm text-stone-500" data-testid="monitor-total">
          {{ t('monitor.total', { n: total }) }}
        </span>
      </div>

      <p v-if="failure" class="moc-state" role="alert">{{ failure }}</p>
      <p v-else-if="!loaded" class="moc-loading">{{ t('app.loading') }}</p>
      <p v-else-if="!rows.length" class="moc-empty" data-testid="monitor-empty">{{ t('monitor.empty') }}</p>
      <section v-else class="moc-block" data-testid="monitor-list">
        <h2 id="monitor-list-title" class="moc-block-title mb-2">{{ t('monitor.list') }}</h2>
        <!-- bảng rộng cuộn ngang trong khối (vùng nhận tiêu điểm để cuộn bằng phím), trang không cuộn ngang -->
        <div class="moc-scroll" tabindex="0" role="region" aria-labelledby="monitor-list-title">
          <table class="moc-table min-w-[48rem]">
            <thead>
              <tr>
                <th scope="col">{{ t('monitor.col.process') }}</th>
                <th scope="col">{{ t('monitor.col.version') }}</th>
                <th scope="col">{{ t('monitor.col.startedBy') }}</th>
                <th scope="col">{{ t('monitor.col.startedAt') }}</th>
                <th scope="col">{{ t('monitor.col.current') }}</th>
                <th scope="col">{{ t('monitor.col.status') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in rows" :key="row.id" :data-testid="`instance-${row.id}`" :data-key="row.key"
                :class="row.id === selected ? 'bg-brand-50' : ''">
                <td>
                  <button type="button" class="text-left font-medium text-brand-800 underline-offset-2 hover:underline"
                    :aria-current="row.id === selected ? 'true' : undefined" @click="choose(row.id)">
                    {{ processLabel(row) }}
                  </button>
                  <span v-if="row.app" class="chip ml-1 bg-stone-100 text-stone-700">
                    {{ t('monitor.app', { app: row.app }) }}
                  </span>
                </td>
                <td>v{{ row.version }}</td>
                <td>{{ row.startedBy ?? '—' }}</td>
                <td class="whitespace-nowrap">{{ fmtDateTime(row.startedAt) }}</td>
                <td>
                  <span v-if="!row.current.length">—</span>
                  <ul v-else>
                    <li v-for="(c, i) in row.current" :key="i">
                      {{ c.name }} · <span class="text-stone-600">{{ c.assignee ?? t('monitor.unclaimed') }}</span>
                    </li>
                  </ul>
                </td>
                <td><StatusChip :status="rowStatus(row)" /></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="paging.pages > 1" class="mt-3 flex items-center gap-3">
          <button class="btn-secondary" :disabled="offset === 0" @click="turn(-1)">{{ t('monitor.prev') }}</button>
          <span class="text-sm">{{ t('monitor.page', paging) }}</span>
          <button class="btn-secondary" :disabled="paging.page >= paging.pages" @click="turn(1)">
            {{ t('monitor.next') }}
          </button>
        </div>
      </section>

      <section v-if="selected" class="moc-block min-w-0" data-testid="monitor-detail" :data-state="detailState"
        :aria-busy="detailState === 'loading'">
        <h2 id="monitor-detail-title" class="moc-block-title mb-1">
          {{ detail ? processLabel(detail.instance) : t('monitor.detail') }}
        </h2>
        <p v-if="detailFailure" class="moc-state" role="alert">{{ detailFailure }}</p>
        <p v-else-if="!detail" class="moc-loading">{{ t('app.loading') }}</p>
        <template v-else>
          <p class="mb-3 text-xs text-stone-500">
            {{ t('monitor.instanceId') }} <code data-testid="monitor-instance-id">{{ detail.instance.id }}</code> ·
            {{ t('monitor.deployed', { key: detail.instance.key, version: detail.instance.version }) }}
          </p>
          <ProcessDiagram v-if="detail.diagram" :diagram="detail.diagram" title-id="monitor-detail-title" />
          <p v-else class="text-sm text-stone-500">{{ t('monitor.noDiagram') }}</p>
          <h3 id="monitor-steps-title" class="mt-4 mb-2 text-sm font-semibold text-stone-900">
            {{ t('monitor.steps') }}
          </h3>
          <ol class="list-decimal space-y-1 pl-5 text-sm" aria-labelledby="monitor-steps-title"
            data-testid="monitor-steps">
            <li v-for="(s, i) in detail.steps" :key="i" :data-testid="`monitor-step-${s.id}`"
              :data-state="s.endedAt ? 'done' : 'active'">
              <span class="font-medium">{{ s.name || s.id }}</span>
              <span class="text-stone-500"> · {{ kindLabel(s.kind) }} · {{ fmtDateTime(s.startedAt) }} →
                {{ s.endedAt ? fmtDateTime(s.endedAt) : t('monitor.waiting') }}</span>
              <span v-if="s.assignee"> · {{ s.assignee }}</span>
            </li>
          </ol>
        </template>
      </section>
    </div>
  </div>
</template>
