<!-- Copyright 2026 Signet Team; SPDX-License-Identifier: Apache-2.0 -->
<script setup lang="ts">
import { useI18n } from 'vue-i18n'
const { t } = useI18n()
const auth = useAuth()
const allowed = computed(() => auth.claims.value?.role === 'tenant_admin')
const users = ref<{ id: string; username: string; full_name: string; role: string; enabled: boolean }[]>([])
const data = reactive({ username: '', full_name: '', password: '', role: 'staff' })
const busy = ref(false)
const error = ref('')
const notice = ref('')
async function call(method = 'GET', body?: unknown) {
  const response = await fetch('/api/workflow/admin/accounts', { method,
    headers: { Authorization: `Bearer ${await auth.accessToken()}`, 'Content-Type': 'application/json' },
    ...(body ? { body: JSON.stringify(body) } : {}), signal: AbortSignal.timeout(30_000) })
  const result = await response.json()
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : t('localApps.httpError',{status:response.status}))
  return result
}
async function load() { try { users.value = await call() } catch (e) { error.value = (e as Error).message } }
async function create() {
  if (busy.value) return
  busy.value = true; error.value = ''; notice.value = ''
  try {
    const result = await call('POST', data)
    notice.value = t('localApps.accountCreated',{username:result.username}) + (result.synced ? '' : ' ' + t('localApps.directoryPending'))
    data.password = ''; data.username = ''; data.full_name = ''
    await load()
  } catch (e) { data.password = ''; error.value = `${(e as Error).message} ${t('localApps.checkAfterNetworkError')}` }
  finally { busy.value = false }
}
onMounted(() => { if (allowed.value) void load() })
</script>
<template>
  <div>
    <PageHeader :title="t('localApps.createaccounts')"><NuxtLink to="/ung-dung/phan-quyen" class="btn-secondary">{{ t('localApps.applicationaccess') }}</NuxtLink><NuxtLink to="/ung-dung" class="btn-secondary">{{ t('localApps.applicationcatalog') }}</NuxtLink></PageHeader>
    <p v-if="!allowed" role="alert">{{ t('localApps.onlyunitadministratorscancreateaccounts') }}</p>
    <template v-else>
      <p v-if="error" role="alert" class="moc-state mb-5">{{ error }}</p><p v-if="notice" role="status" class="moc-state mb-5">{{ notice }}</p>
      <form class="card p-6 mb-8" @submit.prevent="create"><fieldset :disabled="busy" class="grid md:grid-cols-2 gap-5">
        <legend class="text-xl font-semibold mb-4">{{ t('localApps.createanaccountinthisunit') }}</legend>
        <label>{{ t('localApps.fullname') }}<input v-model="data.full_name" required minlength="2" maxlength="150" autocomplete="off" /></label>
        <label>{{ t('localApps.username') }}<input v-model="data.username" required minlength="3" maxlength="64" pattern="[a-z][a-z0-9._\-]+" autocomplete="off" /><small>{{ t('localApps.lowercaselettersdigitsperiodshyphensorunderscores') }}</small></label>
        <label>{{ t('localApps.temporarypassword') }}<input v-model="data.password" type="password" required minlength="12" maxlength="128" autocomplete="new-password" /><small>{{ t('localApps.atleastcharactersincludinglettersanddigits') }}</small></label>
        <label>{{ t('localApps.platformrole') }}<select v-model="data.role"><option value="staff">{{ t('localApps.staff') }}</option><option value="clerk">{{ t('localApps.clerk') }}</option><option value="manager">{{ t('localApps.departmenthead') }}</option><option value="director">{{ t('localApps.unithead') }}</option><option value="tenant_admin">{{ t('localApps.unitadministrator') }}</option></select><small>{{ t('localApps.assignwarehouseapproversunderApplicationaccessno') }}</small></label>
        <button type="submit" class="btn-primary justify-self-start">{{ busy ? t('localApps.creating') : t('localApps.createaccounts') }}</button>
      </fieldset></form>
      <section class="card p-6"><h2 class="text-xl font-semibold mb-4">{{ t('localApps.unitaccounts') }}</h2><div class="overflow-x-auto"><table class="w-full text-left"><thead><tr><th>{{ t('localApps.fullname') }}</th><th>{{ t('localApps.username') }}</th><th>{{ t('localApps.role') }}</th><th>{{ t('localApps.status') }}</th></tr></thead><tbody><tr v-for="u in users" :key="u.id" class="border-t"><td>{{ u.full_name }}</td><td>{{ u.username }}</td><td>{{ u.role }}</td><td>{{ u.enabled ? t('localApps.enabled') : t('localApps.disabled') }}</td></tr></tbody></table></div></section>
    </template>
  </div>
</template>
<style scoped>label{display:block;font-weight:600}input,select{width:100%;display:block;margin-top:8px;border:1px solid #adc9c1;border-radius:12px;padding:14px;background:white;font-weight:400}small{display:block;font-weight:400;margin-top:8px}th,td{padding:14px 16px 14px 0}</style>
