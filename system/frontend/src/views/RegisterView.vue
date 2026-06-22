<script setup>
import { inject, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api/client'

const route = useRoute()
const showToast = inject('showToast')
const loading = ref(false)
const loadingInvite = ref(false)
const inviteError = ref('')
const form = reactive({
  invite_code: String(route.query.invite || ''),
  account: '',
  password: '',
  confirm_password: '',
})

async function loadInvite() {
  if (!form.invite_code) {
    inviteError.value = '邀请链接无效或已使用。'
    return
  }
  loadingInvite.value = true
  inviteError.value = ''
  try {
    const data = await api.getInviteInfo(form.invite_code)
    form.account = data.account || data.email || data.phone || ''
  } catch (error) {
    inviteError.value = error.message
    showToast(error.message, 'error')
  } finally {
    loadingInvite.value = false
  }
}

async function submit() {
  if (!form.account) {
    showToast('邀请链接无效或已使用。', 'error')
    return
  }
  if (form.password !== form.confirm_password) {
    showToast('两次密码不一致。', 'error')
    return
  }
  loading.value = true
  try {
    const data = await api.register({
      invite_code: form.invite_code,
      password: form.password,
    })
    localStorage.setItem('auth_token', data.token)
    localStorage.setItem('auth_user', JSON.stringify(data.user))
    location.href = '/generate'
  } catch (error) {
    showToast(error.message, 'error')
  } finally {
    loading.value = false
  }
}

onMounted(loadInvite)
</script>

<template>
  <main class="auth-page">
    <form class="auth-card" @submit.prevent="submit">
      <div class="section-heading">
        <h1>邀请码注册</h1>
      </div>
      <label>
        <span>邀请码</span>
        <input v-model="form.invite_code" type="text" autocomplete="off" required />
      </label>
      <label>
        <span>邮箱或手机号</span>
        <input v-model="form.account" type="text" autocomplete="username" readonly required />
      </label>
      <label>
        <span>密码</span>
        <input v-model="form.password" type="password" autocomplete="new-password" required />
      </label>
      <label>
        <span>确认密码</span>
        <input v-model="form.confirm_password" type="password" autocomplete="new-password" required />
      </label>
      <p v-if="inviteError" class="form-error">{{ inviteError }}</p>
      <button type="submit" class="primary-action" :disabled="loading || loadingInvite || !form.account || Boolean(inviteError)">
        <span>{{ loading || loadingInvite ? '处理中' : '注册' }}</span>
      </button>
      <RouterLink class="auth-link" to="/login">返回登录</RouterLink>
    </form>
  </main>
</template>
