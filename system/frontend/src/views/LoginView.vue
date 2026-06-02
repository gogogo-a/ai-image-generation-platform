<script setup>
import { inject, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api/client'

const showToast = inject('showToast')
const route = useRoute()
const loading = ref(false)
const form = reactive({ username: 'admin', password: '123456' })

async function submit() {
  loading.value = true
  try {
    const data = await api.login(form)
    localStorage.setItem('auth_token', data.token)
    localStorage.setItem('auth_user', JSON.stringify(data.user))
    location.href = route.query.redirect || (data.user.role === 'admin' ? '/dashboard' : '/generate')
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
        <h1>登录</h1>
        <p>系统会根据账号权限自动进入对应后台</p>
      </div>
      <label>
        <span>账号</span>
        <input v-model="form.username" type="text" autocomplete="username" required />
      </label>
      <label>
        <span>密码</span>
        <input v-model="form.password" type="password" autocomplete="current-password" required />
      </label>
      <button type="submit" class="primary-action" :disabled="loading">
        <span>{{ loading ? '登录中' : '登录' }}</span>
      </button>
      <RouterLink class="auth-link" to="/register">使用邀请码注册</RouterLink>
    </form>
  </main>
</template>
