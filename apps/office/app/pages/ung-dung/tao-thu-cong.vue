<!-- Copyright 2026 Signet Team; SPDX-License-Identifier: Apache-2.0 -->
<script setup lang="ts">
import { useI18n } from 'vue-i18n'
const { t, locale } = useI18n()
import { manualProblems, manualSpec, technicalName, type ManualApp } from '~/utils/manualApp'
import { readPlan, sinhPath, type Plan } from '~/utils/sinhBuilder'
import { mountForm } from '~/lib/schema-form.js'
import { formSchema } from '~/lib/sinh-openapi.js'
import { setLocale } from '~/lib/i18n.js'
const { allowed, rpc } = useSinhAdmin()
const app = reactive<ManualApp>({ name: '', title: '', description: '', fields: [], approvals: [] })
const standalone = ref(true)
const destination = computed(() => standalone.value ? '/app/' + app.name : '/sinh/#/' + app.name)
const storage = computed(() => standalone.value ? 'app_' + app.name : 'sinh.' + app.name)
const step = ref(0)
const nameEdited = ref(false)
watch(() => app.title, title => { if (!nameEdited.value) app.name = technicalName(title) })
const labels = computed(() => [t('localApps.information'),t('localApps.data'),t('localApps.approval'),t('localApps.reviewandcreate')])
const kinds = computed(() => ({ chu_ngan: t('localApps.singlelinetext'), chu_dai: t('localApps.multilinetext'), so_nguyen: t('localApps.integer'), so_thuc: t('localApps.decimal'), ngay: t('localApps.date'), ngay_gio: t('localApps.dateandtime'), dung_sai: t('localApps.yesNo'), mot_lua_chon: t('localApps.singlechoice') }))
const busy = ref(false)
const error = ref('')
const plan = ref<Plan | null>(null)
const checked = ref('')
const created = ref('')
const uncertain = ref(false)
const confirm = ref(false)
const preview = ref<HTMLElement | null>(null)
const problems = computed(() => manualProblems(app))
const spec = computed(() => manualSpec(app))
const request = computed(() => standalone.value
  ? { name: 'tao_doc_lap', body: { dac_ta: spec.value } }
  : { name: 'tao', body: { dac_ta: spec.value, mo_ta: app.description } })
watch(request, () => { plan.value = null; checked.value = ''; confirm.value = false; error.value = '' })
async function submit(dryRun: boolean) {
  const { name, body } = request.value
  return readPlan(await rpc(name, { ...body, thu: dryRun }))
}
function addField() { app.fields.push({ name: '', label: '', kind: 'chu_ngan', required: false, options: '' }) }
function next() { step.value = Math.min(step.value+1,3) }
async function check() {
  if (busy.value || problems.value.length) return
  busy.value = true; error.value = ''
  try {
    const snapshot = JSON.stringify(request.value)
    plan.value = await submit(true)
    checked.value = snapshot
  }
  catch (e) { error.value = (e as Error).message } finally { busy.value = false }
}
watch([plan,preview,() => locale.value], () => {
  if (!plan.value?.ok || !preview.value || !plan.value.xem_truoc) return
  try {
    const schema = formSchema({ definitions: { [app.name]: plan.value.xem_truoc } }, app.name).schema
    setLocale(locale.value)
    mountForm(preview.value, schema, { lang: locale.value, idPrefix: 'manual-preview-', submitLabel: t('localApps.trytheform'), onSubmit: () => {} })
  } catch { error.value = t('localApps.unabletorenderthepreviewCheckthe'); checked.value = '' }
}, { flush: 'post' })
async function create() {
  if (busy.value || !confirm.value || !plan.value?.ok || checked.value !== JSON.stringify(request.value)) return
  busy.value = true; error.value = ''
  try {
    const result = await submit(false)
    plan.value = result
    if (result.ok) {
      created.value = standalone.value
        ? (result.bang === 'app__' + app.name && result.duong_dan === destination.value ? destination.value : '')
        : sinhPath(result.duong_dan, result.bang)
      if (!created.value) {
        uncertain.value = true
        error.value = t('localApps.creationUncertain')
      }
    }
  } catch (e) { uncertain.value = true; error.value = `${t('localApps.creationUncertain')} ${(e as Error).message}` }
  finally { busy.value = false; confirm.value = false }
}
onMounted(() => { useState('sg-crumb').value = t('localApps.createanapplicationmanually') })
</script>
<template>
  <div>
    <PageHeader :title="t('localApps.createanapplicationmanually')"><NuxtLink to="/ung-dung" class="btn-secondary">{{ t('localApps.applicationcatalog') }}</NuxtLink></PageHeader>
    <p v-if="!allowed" role="alert">{{ t('localApps.onlyunitadministratorscancreateapplications') }}</p>
    <template v-else>
      <p class="mb-6">{{ t('localApps.defineaformdatafieldsandup') }}</p>
      <nav :aria-label="t('localApps.applicationcreationsteps')" class="flex flex-wrap gap-3 mb-6"><button v-for="(label,i) in labels" :key="label" :aria-current="step === i ? 'step' : undefined" :class="step === i ? 'btn-primary' : 'btn-secondary'" :disabled="busy || !!created || uncertain" @click="step=i">{{ i+1 }}. {{ label }}</button></nav>
      <p v-if="error" role="alert" class="moc-state mb-5">{{ error }}</p>
      <section v-if="created" class="card p-6" role="status"><p class="break-all mb-3">{{ destination }} · {{ storage }}</p><h2 class="text-xl font-semibold mb-3">{{ t('localApps.createdApplication',{name:app.title}) }}</h2><p class="mb-4">{{ t('localApps.assignmembersandapproversbeforeusingthe') }}</p><NuxtLink :to="`/ung-dung/phan-quyen?bang=${plan?.bang}`" class="btn-primary">{{ t('localApps.assignapplicationaccess') }}</NuxtLink> <a :href="created" class="btn-secondary">{{ t('localApps.openapplication') }}</a></section>
      <fieldset v-else :disabled="busy || uncertain" class="card p-6 space-y-5">
        <template v-if="step===0">
          <fieldset>
            <legend class="font-semibold mb-3">{{ t('localApps.mode') }}</legend>
            <div class="grid gap-3 md:grid-cols-2">
              <label class="mode" :class="{ selected: standalone }">
                <input v-model="standalone" type="radio" name="mode" :value="true" />
                <span>{{ t('localApps.standalone') }}<small>{{ t('localApps.standaloneHint') }}</small></span>
              </label>
              <label class="mode" :class="{ selected: !standalone }">
                <input v-model="standalone" type="radio" name="mode" :value="false" />
                <span>{{ t('localApps.extension') }}<small>{{ t('localApps.extensionHint') }}</small></span>
              </label>
            </div>
          </fieldset>
          <label>{{ t('localApps.applicationname') }}<input v-model="app.title" maxlength="80" /></label>
          <label>{{ t('localApps.applicationcode') }}<input v-model="app.name" maxlength="30" @input="nameEdited=true" /><small>{{ t('localApps.forexamplewarehouseThiscodeisused') }}</small></label>
          <p v-if="app.name && !problems.includes('invalidCode')" class="break-all text-sm text-stone-600">{{ destination }} · {{ storage }}</p>
          <label>{{ t('localApps.description') }}<textarea v-model="app.description" maxlength="300" rows="3" /></label>
        </template>
        <template v-if="step===1">
          <h2 class="text-xl font-semibold">{{ t('localApps.datafields') }}</h2>
          <article v-for="(field,i) in app.fields" :key="i" class="border rounded-xl p-5 space-y-4">
            <div class="flex justify-between"><h3>{{ t('localApps.fieldNumber',{number:i+1}) }}</h3><button type="button" class="btn-secondary" @click="app.fields.splice(i,1)">{{ t('localApps.removefield') }}</button></div>
            <div class="grid md:grid-cols-2 gap-5"><label>{{ t('localApps.label') }}<input v-model="field.label" maxlength="80" @input="!field.manualName && (field.name=technicalName(field.label))" /></label><label>{{ t('localApps.fieldname') }}<input v-model="field.name" maxlength="30" @input="field.manualName=true" /></label><label>{{ t('localApps.datatype') }}<select v-model="field.kind"><option v-for="(label,key) in kinds" :key="key" :value="key">{{ label }}</option></select></label><label class="check"><input v-model="field.required" type="checkbox" /> {{ t('localApps.required') }}</label></div>
            <label v-if="field.kind==='mot_lua_chon'">{{ t('localApps.choicesonevalueperline') }}<textarea v-model="field.options" rows="4" /></label>
          </article>
          <button type="button" class="btn-secondary" :disabled="app.fields.length>=30" @click="addField">{{ t('localApps.addfield') }}</button>
        </template>
        <template v-if="step===2">
          <h2 class="text-xl font-semibold">{{ t('localApps.approvalprocess') }}</h2><p>{{ t('localApps.leaveemptyfordatamanagementwithoutapproval') }}</p>
          <label v-for="(_,i) in app.approvals" :key="i">{{ t('localApps.stepName',{number:i+1}) }}<input v-model="app.approvals[i]" maxlength="80" /></label>
          <button class="btn-secondary" :disabled="app.approvals.length>=2" @click="app.approvals.push('')">{{ t('localApps.addapprovalstep') }}</button> <button v-if="app.approvals.length" class="btn-secondary" @click="app.approvals.pop()">{{ t('localApps.removelaststep') }}</button>
        </template>
        <template v-if="step===3">
          <h2 class="text-xl font-semibold">{{ app.title || t('localApps.untitledapplication') }}</h2><p>{{ t('localApps.configurationSummary',{fields:app.fields.length,steps:app.approvals.length}) }}</p>
          <p class="break-all">{{ t(standalone ? 'localApps.standalone' : 'localApps.extension') }} · {{ destination }} · {{ storage }}</p>
          <ul v-if="problems.length" role="alert" class="list-disc pl-5"><li v-for="p in problems" :key="p">{{ t(`localApps.${p}`) }}</li></ul>
          <button class="btn-secondary" :disabled="!!problems.length" @click="check">{{ busy ? t('localApps.checking') : t('localApps.checkandpreview') }}</button>
          <ul v-if="plan && !plan.ok" role="alert"><li v-for="e in plan.loi" :key="`${e.duong}:${e.ma}`">{{ e.duong }}: {{ e.thong_bao }}</li></ul>
          <section v-if="plan?.ok"><h3 class="text-lg font-semibold mb-4">{{ t('localApps.formpreviewdataisnotsaved') }}</h3><div ref="preview" /><label class="check mt-6"><input v-model="confirm" type="checkbox" /> {{ t('localApps.iconfirmcreationandwillassignaccess') }}</label><button class="btn-primary mt-4" :disabled="!confirm || !checked" @click="create">{{ t('localApps.createapplication') }}</button></section>
        </template>
        <div class="flex justify-between pt-5"><button v-if="step>0" class="btn-secondary" @click="step--">{{ t('localApps.back') }}</button><button v-if="step<3" class="btn-primary ml-auto" @click="next">{{ t('localApps.continue') }}</button></div>
      </fieldset>
    </template>
  </div>
</template>
<style scoped>label{display:block;font-weight:600}input:not([type=checkbox],[type=radio]),select,textarea{display:block;width:100%;border:1px solid #adc9c1;border-radius:12px;padding:14px;background:white;margin-top:8px;font-weight:400}.check{display:flex;align-items:center;gap:10px}.check input{width:20px;height:20px;accent-color:#08745e}small{display:block;font-weight:400;margin-top:8px}fieldset:disabled{opacity:.7}
.mode { display:flex; align-items:flex-start; gap:12px; border:1px solid #adc9c1; padding:18px; border-radius:12px; cursor:pointer }
.mode.selected { background:#f0f8f5; border-color:#08745e }
.mode input { margin-top:3px; width:18px; height:18px; flex:none; accent-color:#08745e }
fieldset { min-width:0 }
</style>
