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
import { OPTIONAL_APPS, appCatalog, appsQuery, isAppLeader, shortHash } from '~/utils/apps'
import type { CatalogEntry, InstalledApp } from '~/utils/apps'
import { canBuildForms } from '~/utils/formBuilder'

// Danh mục ứng dụng chạy trên lõi Signet: ứng dụng có sẵn trong lõi và ứng dụng cắm bằng manifest (core.app_catalog).
// Ai đăng nhập cũng xem để mở ứng dụng; lãnh đạo, quản trị đơn vị xem thêm băm manifest và ứng dụng đã gỡ — Hasura
// không cho vai trò khác đọc hai cột đó (db/metadata/.../core_app_catalog.yaml). Chỉ để xem: cài, gỡ bằng `moc app`
// trên máy chủ. Phiên bản của ứng dụng có sẵn là phiên bản lõi (GET /api/status, công khai). Ứng dụng tùy chọn (wiki
// nội bộ, profile wiki) chỉ hiện khi đường kiểm sức khỏe của nó trả lời. Quản trị đơn vị có thêm nút sang trình dựng
// form (/ung-dung/dung-form, #303).

const { t } = useI18n()
const { gql } = useApi()
const notice = useNotice()
const claims = useAuth().claims

const standalone = useStandaloneApps()
const independent = ref<StandaloneApp[]>([])
const standaloneError = ref('')
async function loadIndependent() {
  standaloneError.value = ''
  try { independent.value = await standalone.list() }
  catch (e) { independent.value = []; standaloneError.value = (e as Error).message }
}
const rows = ref<InstalledApp[]>([])
const coreVersion = ref<string | null>(null)
const optional = ref<string[]>([])
const loaded = ref(false)
const loading = ref(false)
const failure = ref('')
const leader = computed(() => isAppLeader(claims.value?.role))
const builder = computed(() => canBuildForms(claims.value?.role))
// mô hình AI riêng của đơn vị (#658): chỉ quản trị đơn vị
const unitAdmin = computed(() => claims.value?.role === 'tenant_admin')
const groups = computed(() => appCatalog(t, rows.value, coreVersion.value, optional.value))

// đường kiểm của ứng dụng tùy chọn chưa cài có thể treo tới khi cổng hết hạn (đo 31/10: /wiki/health.php > 40 giây
// trên máy chưa cài wiki): mỗi lần hỏi có hạn, và danh sách không chờ phần dò
const PROBE_TIMEOUT_MS = 3000
const STATUS_TIMEOUT_MS = 8000     // /api/status kiểm 9 dịch vụ, thường 1–2 giây

async function loadCoreVersion() {
  try {
    const res = await fetch('/api/status', { cache: 'no-store', signal: AbortSignal.timeout(STATUS_TIMEOUT_MS) })
    const version = res.ok ? (await res.json() as { version?: unknown }).version : null
    coreVersion.value = typeof version === 'string' && version ? version : null
  } catch {
    coreVersion.value = null   // không biết thì ghi "theo bản lõi"
  }
}

async function probeOptional() {
  const found = await Promise.all(OPTIONAL_APPS.map(async (a) => {
    try {
      const res = await fetch(a.probe, { cache: 'no-store', signal: AbortSignal.timeout(PROBE_TIMEOUT_MS) })
      // "ok" chứ không chỉ 200: route chưa có thì app-office trả trang của chính nó
      return res.ok && (await res.text()).trim() === 'ok' ? a.name : null
    } catch {
      return null
    }
  }))
  optional.value = found.filter((name): name is string => name !== null)
}

async function load() {
  loading.value = true
  failure.value = ''
  try {
    void probeOptional()      // ứng dụng tùy chọn hiện thêm khi đường kiểm trả lời
    const [data] = await Promise.all([
      gql<{ core_app_catalog: InstalledApp[] }>(appsQuery(claims.value?.role)),
      loadCoreVersion(),
      loadIndependent(),
    ])
    rows.value = data.core_app_catalog
    loaded.value = true
  } catch (e) {
    failure.value = errorText(t, e)
  } finally {
    loading.value = false
  }
}
onMounted(load)

async function copy(sha256: string) {
  try {
    await navigator.clipboard.writeText(sha256)
    notice.ok(t('apps.copied'))
  } catch {
    // ngoài https trình duyệt không cho chép: hiện đủ 64 ký tự trong thông báo để chọn tay
    notice.info(t('apps.copyFailed'), { detail: sha256 })
  }
}

const tone: Record<CatalogEntry['state'], string> = {
  builtin: 'bg-brand-50 text-brand-800',
  installed: 'bg-emerald-100 text-emerald-800',
  removed: 'bg-stone-200 text-stone-600',
}
const sections = computed(() => [
  { id: 'builtin', title: t('apps.builtinTitle'), hint: t('apps.builtinHint'), entries: groups.value.builtin },
  { id: 'installed', title: t('apps.installedTitle'), hint: t('apps.installedHint'), entries: groups.value.installed },
  ...(leader.value
    ? [{ id: 'removed', title: t('apps.removedTitle'), hint: t('apps.removedHint'), entries: groups.value.removed }]
    : []),
])
</script>

<template>
  <div>
    <PageHeader :title="t('apps.title')">
      <NuxtLink v-if="unitAdmin" to="/ung-dung/tao-thu-cong" class="btn-primary">{{ t('localApps.createmanually') }}</NuxtLink>
      <NuxtLink v-if="unitAdmin" to="/ung-dung/phan-quyen" class="btn-secondary">{{ t('localApps.applicationaccess') }}</NuxtLink>
      <NuxtLink v-if="unitAdmin" to="/quan-tri/tai-khoan" class="btn-secondary">{{ t('localApps.createaccounts') }}</NuxtLink>
      <NuxtLink v-if="builder" to="/ung-dung/tao-tu-mo-ta" class="btn-primary" data-testid="open-sinh-builder">
        {{ t('sinhBuilder.openBuilder') }}
      </NuxtLink>
      <NuxtLink v-if="builder" to="/ung-dung/dung-form" class="btn-secondary" data-testid="open-form-builder">
        {{ t('formBuilder.open') }}
      </NuxtLink>
      <NuxtLink v-if="unitAdmin" to="/ung-dung/mo-hinh-ai" class="btn-secondary" data-testid="open-unit-ai">
        {{ t('unitAi.open') }}
      </NuxtLink>
      <button class="btn-secondary" :disabled="loading" @click="load">{{ t('app.refresh') }}</button>
    </PageHeader>
    <p v-if="failure" class="moc-state mb-6">{{ failure }}</p>
    <p v-if="!loaded && !failure" class="moc-loading">{{ t('app.loading') }}</p>

    <p v-if="standaloneError" role="alert" class="moc-state">{{ standaloneError }}</p>
    <section v-if="independent.length" class="mb-9">
      <h2 class="moc-block-title">{{ t('localApps.standalone') }}</h2>
      <ul class="moc-list mt-3">
        <li v-for="a in independent" :key="a.code" class="flex flex-wrap items-center justify-between gap-4 p-5">
          <div class="min-w-0 break-words">
            <h3 class="font-semibold">{{ a.title }}</h3>
            <p v-if="a.description" class="mt-1 text-sm">{{ a.description }}</p>
            <p class="mt-1 font-mono text-xs text-stone-500 break-all">/app/{{ a.code }} · app_{{ a.code }}</p>
          </div>
          <div class="flex flex-wrap gap-3">
            <NuxtLink v-if="unitAdmin" :to="'/ung-dung/phan-quyen?bang=' + a.bang" class="btn-secondary">{{ t('localApps.applicationaccess') }}</NuxtLink>
            <NuxtLink :to="'/app/' + a.code" class="btn-primary">{{ t('apps.open') }}</NuxtLink>
          </div>
        </li>
      </ul>
    </section>
    <div v-if="loaded" class="space-y-9">
      <p v-if="leader" class="moc-aside" data-testid="apps-hash-hint">
        {{ t('apps.hashHint') }}
      </p>
      <!-- mỗi nhóm một danh sách: ứng dụng là một hàng (tên, mô tả | phiên bản, băm | nút Mở), không thành lưới thẻ -->
      <section v-for="s in sections" :key="s.id" :data-testid="`apps-${s.id}`">
        <h2 class="moc-block-title">{{ s.title }}</h2>
        <p class="moc-block-hint">{{ s.hint }}</p>
        <p v-if="!s.entries.length" class="moc-empty mt-3">
          {{ t(`apps.none.${s.id}`) }}
        </p>
        <ul v-else class="moc-list mt-3">
          <li
            v-for="a in s.entries" :key="a.name" :data-testid="`app-${a.name}`"
            class="grid gap-x-8 gap-y-3 px-5 py-4 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_auto] lg:items-start"
          >
            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
                <h3 class="font-semibold" :class="a.state === 'removed' ? 'text-stone-500' : 'text-stone-900'">
                  {{ a.title }}
                </h3>
                <span class="chip" :class="tone[a.state]">{{ t(`apps.state.${a.state}`) }}</span>
              </div>
              <p class="mt-0.5 font-mono text-xs text-stone-500 wrap-anywhere">{{ a.name }} · {{ a.path }}</p>
              <p v-if="a.description" class="mt-2 max-w-[70ch] text-sm text-stone-600">{{ a.description }}</p>
            </div>
            <dl class="grid grid-cols-[auto_minmax(0,1fr)] content-start gap-x-4 gap-y-1 text-sm">
              <dt class="text-stone-500">{{ t('apps.version') }}</dt>
              <dd class="font-mono text-stone-800 wrap-anywhere">{{ a.version ?? t('apps.coreVersion') }}</dd>
              <template v-if="a.installedAt">
                <dt class="text-stone-500">{{ t('apps.installedAt') }}</dt>
                <dd class="text-stone-800 tabular-nums">{{ fmtDateTime(a.installedAt) }}</dd>
              </template>
              <template v-if="a.updatedAt">
                <dt class="text-stone-500">{{ t('apps.updatedAt') }}</dt>
                <dd class="text-stone-800 tabular-nums">{{ fmtDateTime(a.updatedAt) }}</dd>
              </template>
              <template v-if="a.removedAt">
                <dt class="text-stone-500">{{ t('apps.removedAt') }}</dt>
                <dd class="text-stone-800 tabular-nums">{{ fmtDateTime(a.removedAt) }}</dd>
              </template>
              <template v-if="a.sha256">
                <dt class="text-stone-500">{{ t('apps.manifestHash') }}</dt>
                <dd class="flex flex-wrap items-center gap-2">
                  <code class="font-mono text-xs text-stone-800" :title="a.sha256" data-testid="app-hash">
                    {{ shortHash(a.sha256) }}
                  </code>
                  <button
                    type="button" class="btn-ghost min-h-8 px-2 py-0.5 text-xs"
                    :aria-label="t('apps.copyHashOf', { app: a.title })" @click="copy(a.sha256)"
                  >
                    {{ t('apps.copy') }}
                  </button>
                </dd>
              </template>
            </dl>
            <div v-if="a.href" class="lg:justify-self-end">
              <NuxtLink v-if="a.internal" :to="a.href" class="btn-secondary" :data-testid="`open-${a.name}`">
                {{ t('apps.open') }}
              </NuxtLink>
              <a v-else :href="a.href" class="btn-primary" :data-testid="`open-${a.name}`">{{ t('apps.open') }}</a>
            </div>
          </li>
        </ul>
      </section>
    </div>
  </div>
</template>
