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
import type { SinhRequestDetails } from '~/utils/sinhApproval'

// Một việc trong lịch hạn của hộp việc: cả dòng là một liên kết tới văn bản. Hạn nằm ở đầu nhóm nên dòng không nhắc
// lại; dòng chỉ có dấu độ khẩn, trích yếu, số ký hiệu, nơi gửi, ngày nhận việc và bước phải làm. Việc duyệt dòng của
// ứng dụng tạo từ mô tả: xem nội dung ngay trong Hộp việc; hai nút Duyệt, Từ chối gửi completeTask.
interface QueueTask {
  id: string
  name: string
  form_key: string
  created_at: string
  due_on: string | null
  urgency: string
  generated?: SinhRequestDetails
  generatedLoading?: boolean
  document_id: string | null
  link?: string | null
  document: { symbol: string | null; summary: string; issuer_name: string | null } | null
}

const props = defineProps<{ task: QueueTask }>()
const emit = defineEmits<{ done: [] }>()
const { t } = useI18n()
const { gql } = useApi()
const notice = useNotice()
const sinh = computed(() => sinhTask(props.task.link))
const busy = ref(false)
const expanded = ref(false)
watch(() => props.task.id, () => { expanded.value = false })

async function decide(outcome: (typeof SINH_OUTCOMES)[number]) {
  if (busy.value) return
  busy.value = true
  try {
    await gql('mutation ($t: String!, $o: String!) { completeTask(taskId: $t, outcome: $o) { task_id } }',
      { t: props.task.id, o: outcome })
    notice.ok(t('form.done'))
    emit('done')
  } catch (e) {
    notice.error(errorText(t, e))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <li v-if="sinh" class="sg-task-item">
    <div class="sg-task-link sg-generated-task">
      <span class="sg-task-identity">
        <button type="button" class="sg-task-title sg-task-open" :aria-expanded="expanded"
          :aria-controls="`request-${task.id}`" @click="expanded = !expanded">
          {{ t('inbox.sinhRow', { row: sinh.row, table: task.generated?.title || t('inbox.sinhApplication') }) }}
        </button>
        <span v-if="task.generated?.summary" class="sg-task-summary">{{ task.generated.summary }}</span>
        <span class="sg-task-meta">
          <button type="button" class="sg-task-open" :aria-expanded="expanded"
            :aria-controls="`request-${task.id}`" @click="expanded = !expanded">
            {{ t(expanded ? 'inbox.sinhClose' : 'inbox.sinhOpen') }}
          </button>
          <span>{{ t('desk.received', { date: fmtDate(task.created_at).slice(0, 5) }) }}</span>
        </span>
      </span>
      <span class="sg-task-step">{{ t(`task.${task.form_key}`) }}</span>
      <span class="sg-task-actions">
        <button type="button" class="btn-primary" :disabled="busy" @click="decide('duyet')">{{ t('inbox.sinhApprove') }}</button>
        <button type="button" class="btn-secondary" :disabled="busy" @click="decide('tu_choi')">{{ t('inbox.sinhReject') }}</button>
      </span>
    </div>
    <div :hidden="!expanded" :id="`request-${task.id}`" class="sg-request-details" role="region"
      :aria-label="t('inbox.sinhRow', { row: sinh.row, table: task.generated?.title || t('inbox.sinhApplication') })">
      <p v-if="task.generatedLoading" role="status">{{ t('fe.loading') }}</p>
      <dl v-else-if="task.generated?.fields.length" class="sg-request-fields">
        <div v-for="(field, i) in task.generated.fields" :key="i">
          <dt>{{ field.label }}</dt><dd>{{ field.value }}</dd>
        </div>
      </dl>
      <div v-else role="status">
        <p>{{ t('inbox.sinhUnavailable') }}</p>
        <button type="button" class="btn-secondary" @click="emit('done')">{{ t('inbox.sinhRetry') }}</button>
      </div>
    </div>
  </li>
  <li v-else class="sg-task-item">
    <NuxtLink :to="{ path: `/van-ban/${task.document_id}`, query: { from: 'inbox' } }" class="sg-task-link">
      <span class="sg-task-identity">
        <span class="sg-task-title">{{ task.document?.summary || task.name }}</span>
        <span class="sg-task-meta">
          <UrgencyChip v-if="task.urgency && task.urgency !== 'normal'" :urgency="task.urgency" quiet />
          <strong>{{ task.document?.symbol || t('desk.draft') }}</strong>
          <span v-if="task.document?.issuer_name">{{ task.document.issuer_name }}</span>
          <span>{{ t('desk.received', { date: fmtDate(task.created_at).slice(0, 5) }) }}</span>
        </span>
      </span>
      <span class="sg-task-step">{{ t(`task.${task.form_key}`) }}</span>
      <svg
        class="sg-task-go" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        stroke-width="1.6" aria-hidden="true"
      >
        <path d="M5 12h14m-5-5l5 5-5 5" />
      </svg>
    </NuxtLink>
  </li>
</template>
