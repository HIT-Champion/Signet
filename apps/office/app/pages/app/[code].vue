<!-- Copyright 2026 Signet Team; SPDX-License-Identifier: Apache-2.0 -->
<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { mountForm, summary } from '~/lib/schema-form.js'
import { formSchema } from '~/lib/sinh-openapi.js'
import { setLocale } from '~/lib/i18n.js'
import type { AppRow, StandaloneApp } from '~/composables/useStandaloneApps'

definePageMeta({ layout: false, key: route => route.path + ':' + (route.query.dong ?? '') })
const { t, locale } = useI18n()
const auth = useAuth()
const api = useStandaloneApps()
const route = useRoute()
const code = String(route.params.code)
const requested = Number(route.query.dong)
const rowId = Number.isSafeInteger(requested) && requested > 0 ? requested : undefined
const app = ref<StandaloneApp>()
const records = ref<AppRow[]>([])
const form = ref<HTMLElement>()
const editing = ref<AppRow>()
const page = ref(0)
const pageSize = 15
const more = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const schema = computed(() => app.value && formSchema({
  definitions: { [app.value.bang]: app.value.definition },
}, app.value.bang)?.schema)
const states = computed(() => {
  const props = app.value?.definition?.properties as Record<string, { enum?: string[] }> | undefined
  return props?.trang_thai?.enum ?? []
})
const admin = computed(() => auth.claims.value?.role === 'tenant_admin')
useHead({ title: () => (app.value?.title || t('localApps.standalone')) + ' — Signet' })

function canDecide(row: AppRow) {
  return row.trang_thai && row.trang_thai === states.value[0] &&
    row.created_by !== auth.claims.value?.userId && app.value?.steps.includes(row.buoc_duyet ?? 0)
}
async function refresh(target = 0): Promise<void> {
  const [current] = await api.list(code)
  if (!current?.definition) throw new Error(t('localApps.noAccess'))
  const result = await api.rows(current, target, pageSize, rowId)
  if (!result.length && target > 0) return refresh(target - 1)
  app.value = current
  page.value = target
  more.value = result.length > pageSize
  records.value = result.slice(0, pageSize)
}
async function load(target = 0) {
  if (busy.value) return
  busy.value = true
  error.value = notice.value = ''
  try { await refresh(target) }
  catch (e) {
    app.value = undefined
    records.value = []
    error.value = (e as Error).message
  } finally { busy.value = false }
}
async function save(method: 'POST' | 'PATCH' | 'DELETE', id?: number, data?: unknown, step?: number) {
  if (!app.value || busy.value) return
  if (method === 'DELETE' && !window.confirm(t('localApps.confirmDelete', { id }))) return
  busy.value = true
  error.value = notice.value = ''
  try {
    await api.change(app.value, method, id, data, step)
    editing.value = undefined
    notice.value = t('localApps.saved')
    if (rowId && method !== 'PATCH') {
      await navigateTo('/app/' + code)
      return
    }
    await refresh(method === 'POST' ? 0 : page.value)
  } catch (e) {
    if (notice.value) {
      app.value = undefined
      records.value = []
    }
    error.value = (e as Error).message
  }
  finally { busy.value = false }
}
async function edit(row?: AppRow) {
  editing.value = row
  await nextTick()
  form.value?.scrollIntoView({ block: 'start' })
}
watch([form, schema, editing, locale], () => {
  if (!form.value || !schema.value) return
  setLocale(locale.value)
  const row = editing.value
  mountForm(form.value, schema.value, {
    lang: locale.value, values: row ?? {},
    submitLabel: t(row ? 'localApps.save' : 'localApps.add'),
    onSubmit: (data: unknown) => save(row ? 'PATCH' : 'POST', row?.id, data),
  })
}, { flush: 'post' })
onMounted(() => load())
</script>

<template>
  <div class="workspace">
    <aside>
      <strong class="text-2xl break-words">{{ app?.title || t('localApps.standalone') }}</strong>
      <nav v-if="app" class="grid gap-2 mt-6">
        <NuxtLink :to="'/app/' + code + '#records'" class="current">{{ t('localApps.records') }}</NuxtLink>
        <a v-if="app.write && !rowId" href="#entry">{{ t('localApps.newRecord') }}</a>
        <NuxtLink v-if="admin" :to="'/ung-dung/phan-quyen?bang=' + app.bang">{{ t('localApps.applicationaccess') }}</NuxtLink>
      </nav>
      <NuxtLink class="block mt-6" to="/ung-dung">{{ t('localApps.applicationcatalog') }}</NuxtLink>
    </aside>
    <div class="min-w-0">
      <header class="bg-white flex flex-wrap gap-4 justify-end items-center border-b px-6 py-4">
        <span>{{ auth.claims.value?.name }}</span>
        <button class="btn-secondary" @click="auth.logout()">{{ t('localApps.signOut') }}</button>
      </header>
      <main class="mx-auto max-w-6xl p-5 md:p-10 space-y-6">
        <p v-if="error" role="alert" class="moc-state">{{ error }}</p>
        <p v-if="notice" role="status" class="moc-state">{{ notice }}</p>
        <button v-if="!app" class="btn-secondary" :disabled="busy" @click="load()">{{ t(busy ? 'app.loading' : 'app.refresh') }}</button>
        <template v-if="app">
          <div>
            <h1 class="text-3xl font-semibold break-words">{{ app.title }}</h1>
            <p v-if="app.description" class="mt-2 break-words">{{ app.description }}</p>
          </div>
          <section v-if="app.write && (!rowId || editing)" id="entry" class="card p-6">
            <div class="flex items-center justify-between mb-5">
              <h2 class="text-xl font-semibold">{{ t(editing ? 'localApps.edit' : 'localApps.newRecord') }}</h2>
              <button v-if="editing" class="btn-secondary" :disabled="busy" @click="edit()">{{ t('localApps.cancel') }}</button>
            </div>
            <fieldset :disabled="busy" class="min-w-0"><div ref="form" /></fieldset>
          </section>
          <section id="records" class="card">
            <div class="flex items-center justify-between gap-3 flex-wrap p-5">
              <h2 class="text-xl font-semibold">{{ t('localApps.records') }}</h2>
              <button class="btn-secondary" :disabled="busy" @click="load(page)">{{ t('app.refresh') }}</button>
            </div>
            <p v-if="!records.length" class="px-5 pb-6">{{ t(rowId ? 'localApps.rowMissing' : 'localApps.empty') }}</p>
            <article v-for="r in records" :key="r.id" class="border-t p-5 space-y-4">
              <div class="flex flex-wrap items-center gap-3">
                <strong>#{{ r.id }}</strong>
                <time>{{ fmtDateTime(r.created_at) }}</time>
                <span v-if="r.trang_thai" class="chip bg-brand-50 text-brand-800">
                  {{ r.trang_thai }}
                  <template v-if="r.trang_thai === states[0]"> · {{ app.spec?.duyet?.buoc[(r.buoc_duyet ?? 1)-1]?.nhan.vi }}</template>
                </span>
              </div>
              <dl class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <div v-for="f in summary(schema, r, locale)" :key="f.name" class="min-w-0">
                  <dt class="text-sm text-stone-600 break-words">{{ f.label }}</dt>
                  <dd class="mt-1 whitespace-pre-wrap break-words">{{ f.value }}</dd>
                </div>
              </dl>
              <div class="flex flex-wrap gap-3">
                <template v-if="canDecide(r)">
                  <button class="btn-primary" :disabled="busy" @click="save('PATCH',r.id,{ trang_thai: states[1], y_kien_duyet: null },r.buoc_duyet)">{{ t('localApps.approve') }}</button>
                  <button class="btn-secondary" :disabled="busy" @click="save('PATCH',r.id,{ trang_thai: states[2], y_kien_duyet: null },r.buoc_duyet)">{{ t('localApps.reject') }}</button>
                </template>
                <template v-if="app.write && (admin || !r.trang_thai || r.trang_thai === states[0])">
                  <button class="btn-secondary" :disabled="busy" @click="edit(r)">{{ t('localApps.edit') }}</button>
                  <button class="btn-secondary" :disabled="busy" @click="save('DELETE',r.id)">{{ t('localApps.delete') }}</button>
                </template>
              </div>
            </article>
            <div v-if="page || more" class="flex gap-4 p-5">
              <button v-if="page" class="btn-secondary" :disabled="busy" @click="load(page-1)">{{ t('localApps.back') }}</button>
              <button v-if="more" class="btn-secondary" :disabled="busy" @click="load(page+1)">{{ t('localApps.continue') }}</button>
            </div>
          </section>
        </template>
      </main>
    </div>
  </div>
</template>
<style scoped>
.workspace { min-height:100dvh; background:#f5f8f7; display:grid; grid-template-columns: minmax(225px, 18%) minmax(0,1fr) }
aside { background:#095747; color:white; padding:32px 20px }
aside a { color:inherit; padding:12px; border-radius:10px }
header, article { border-color:#d4e3de }
@media (min-width:940px) {
  #entry :deep(.sf) { grid-template-columns:repeat(2,minmax(0,1fr)); gap:20px 24px }
  #entry :deep(.sf-top), #entry :deep(.sf-actions), #entry :deep(.sf-textarea) { grid-column:1/-1 }
}
aside a:hover { text-decoration:underline }
aside .current { background:white; color:#095747; font-weight:600 }
@media (max-width:760px) {
  .workspace { display:block }
  aside { padding:16px }
  aside nav { display:flex; flex-wrap:wrap; margin-top:10px }
  aside > a { display:inline-block; margin-top:0 }
}
</style>
