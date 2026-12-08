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
definePageMeta({ layout: false })
const auth = useAuth()
const failed = ref(false)
const retrying = ref(false)
onMounted(() => { failed.value = sessionStorage.getItem('signet-session-return') === 'logout-failed' })
async function retry() {
  retrying.value = true
  try { await auth.retryLogout() } catch { /* giữ thông báo chưa đăng xuất SSO, cho thử lại */ }
  finally { retrying.value = false }
}
</script>

<template>
  <main class="flex min-h-screen items-center justify-center px-5 py-10">
    <section class="card w-full max-w-md p-8" aria-labelledby="session-title">
      <h1 id="session-title" class="text-2xl font-semibold">
        {{ $t(failed ? 'sessionSync.logoutFailedTitle' : 'sessionSync.title') }}
      </h1>
      <p class="mt-4">{{ $t(failed ? 'sessionSync.logoutFailedDetail' : 'sessionSync.detail') }}</p>
      <button v-if="failed" type="button" class="btn-primary mt-6" :disabled="retrying" @click="retry">
        {{ $t('sessionSync.retryLogout') }}
      </button>
      <NuxtLink v-else to="/" class="btn-primary mt-6 inline-flex">{{ $t('sessionSync.login') }}</NuxtLink>
    </section>
  </main>
</template>
