<!-- Copyright 2026 Signet Team; SPDX-License-Identifier: Apache-2.0 -->
<script setup lang="ts">
import { useI18n } from 'vue-i18n'
const { t } = useI18n()
import { readApps, type CreatedApp } from '~/utils/sinhBuilder'
const { allowed, rpc } = useSinhAdmin()
const standalone = useStandaloneApps()
const route = useRoute()
const apps = ref<CreatedApp[]>([])
const table = ref('')
const error = ref('')
const notice = ref('')
const busy = ref(false)
interface Member { id: string; write: boolean; steps: number[] }
interface Access { scoped: boolean; steps: number; members: Member[]; users: { id: string; name: string; username: string }[] }
const access = ref<Access | null>(null)
const members = ref<Record<string, { read: boolean; write: boolean; steps: number[] }>>({})
async function load() {
  if (!table.value || busy.value) return
  busy.value = true; error.value = ''; notice.value = ''; access.value = null
  try {
    access.value = await rpc<Access>('phan_quyen', { bang: table.value })
    members.value = Object.fromEntries(access.value.users.map(u => {
      const m = access.value!.members.find(m => m.id === u.id)
      return [u.id, { read: !!m, write: !!m?.write, steps: [...m?.steps ?? []] }]
    }))
  } catch (e) { error.value = (e as Error).message } finally { busy.value = false }
}
async function save() {
  if (!access.value || busy.value) return
  if (!access.value.scoped && !window.confirm(t('localApps.enableseparateaccessUnselectedusersincludingdepartment'))) return
  busy.value = true; error.value = ''; notice.value = ''
  try {
    access.value = await rpc<Access>('phan_quyen', { bang: table.value,
      thanh_vien: Object.entries(members.value).filter(([,m]) => m.read).map(([id,m]) => ({ id, write: m.write, steps: m.steps })) })
    notice.value = t('localApps.accesssavedChangesalsoapplytopending')
  } catch (e) { error.value = (e as Error).message } finally { busy.value = false }
}
onMounted(async () => {
  if (!allowed.value) return
  try {
    const [extensions, independent] = await Promise.all([rpc('da_tao'), standalone.list()])
    apps.value = [
      ...independent.map(a => ({ bang: a.bang, nhan: a.title + ' · /app/' + a.code })),
      ...readApps(extensions).map(a => ({ bang: a.bang, nhan: a.nhan + ' · Office' })),
    ]
    const selected = route.query.bang
    table.value = typeof selected === 'string' && apps.value.some(a => a.bang === selected) ? selected : apps.value[0]?.bang ?? ''
    await load()
  } catch (e) { error.value = (e as Error).message }
})
</script>
<template>
  <div>
    <PageHeader :title="t('localApps.applicationaccess')"><NuxtLink to="/ung-dung" class="btn-secondary">{{ t('localApps.applicationcatalog') }}</NuxtLink><NuxtLink to="/quan-tri/tai-khoan" class="btn-secondary">{{ t('localApps.createaccounts') }}</NuxtLink></PageHeader>
    <p v-if="!allowed" role="alert">{{ t('localApps.onlyunitadministratorscanassignapplicationaccess') }}</p>
    <template v-else>
      <label class="block max-w-lg mb-6">{{ t('localApps.application') }}<select v-model="table" class="field mt-2" :disabled="busy" @change="load"><option v-for="a in apps" :key="a.bang" :value="a.bang">{{ a.nhan }}</option></select></label>
      <p v-if="error" role="alert" class="moc-state">{{ error }}</p><p v-if="notice" role="status" class="moc-state">{{ notice }}</p>
      <section v-if="access" class="card p-6">
        <h2 class="text-xl font-semibold mb-3">{{ t('localApps.membersandapprovers') }}</h2>
        <p class="mb-5">{{ access.scoped ? t('localApps.thisapplicationusesseparateaccess') : t('localApps.thisexistingapplicationusessharedrolesSave') }} {{ t('localApps.unitadministratorsmanagedataapprovalmustbe') }}</p>
        <div class="overflow-x-auto"><table class="w-full text-left"><thead><tr><th>{{ t('localApps.account') }}</th><th>{{ t('localApps.read') }}</th><th>{{ t('localApps.createeditdelete') }}</th><th v-for="step in access.steps" :key="step">{{ t('localApps.approvalStep',{step}) }}</th></tr></thead>
          <tbody><tr v-for="u in access.users" :key="u.id" class="border-t"><th class="py-4">{{ u.name }}<small class="block font-normal">{{ u.username }}</small></th>
            <td><input v-model="members[u.id]!.read" type="checkbox" :aria-label="t('localApps.allowRead',{name:u.name})" /></td>
            <td><input v-model="members[u.id]!.write" type="checkbox" :disabled="!members[u.id]!.read" :aria-label="t('localApps.allowWrite',{name:u.name})" /></td>
            <td v-for="step in access.steps" :key="step"><input v-model="members[u.id]!.steps" type="checkbox" :value="step" :disabled="!members[u.id]!.read" :aria-label="t('localApps.allowApprove',{name:u.name,step})" /></td>
          </tr></tbody></table></div>
        <button class="btn-primary mt-6" :disabled="busy" @click="save">{{ busy ? t('localApps.processing') : t('localApps.saveapplicationaccess') }}</button>
      </section>
      <p v-else-if="!apps.length && !error">{{ t('localApps.noapplicationshavebeencreatedinthis') }}</p>
    </template>
  </div>
</template>
<style scoped>.field{width:100%;border:1px solid #adc9c1;border-radius:12px;padding:14px;background:white}th,td{padding-right:24px}input[type=checkbox]{width:20px;height:20px;accent-color:#08745e}</style>
