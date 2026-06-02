<script setup>
import { inject, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api/client'

const route = useRoute()
const showToast = inject('showToast')
const loading = ref(false)
const form = reactive({
  invite_code: String(route.query.invite || ''),
  username: '',
  password: '',
})

async function submit() {
  loading.value = true
  try {
    const data = await api.register(form)
    localStorage.setItem('auth_token', data.token)
    localStorage.setItem('auth_user', JSON.stringify(data.user))
    location.href = '/generate'
  } catch (error) {
    showToast(error.message, 'error')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <main class="auth-page">
    <form class="auth-card" @submit.prevent="submit">
      <div class="section-heading">
        <h1>邀请码注册</h1>
        <p>注册后将进入用户端后台</p>
      </div>
      <label>
        <span>邀请码</span>
        <input v-model="form.invite_code" type="text" autocomplete="off" required />
      </label>
      <label>
        <span>账号</span>
        <input v-model="form.username" type="text" autocomplete="username" required />
      </label>
      <label>
        <span>密码</span>
        <input v-model="form.password" type="password" autocomplete="new-password" required />
      </label>
      <button type="submit" class="primary-action" :disabled="loading">
        <span>{{ loading ? '注册中' : '注册' }}</span>
      </button>
      <RouterLink class="auth-link" to="/login">返回登录</RouterLink>
    </form>
  </main>
</template>
