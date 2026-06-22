<script setup>
import { inject, onMounted, reactive, ref } from 'vue'
import { api } from '../api/client'

const showToast = inject('showToast')
const loading = ref(false)
const user = ref(null)
const form = reactive({
  old_password: '',
  password: '',
  confirm_password: '',
})

async function load() {
  try {
    const data = await api.me()
    user.value = data.user
    localStorage.setItem('auth_user', JSON.stringify(data.user))
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function submit() {
  if (form.password !== form.confirm_password) {
    showToast('两次密码不一致。', 'error')
    return
  }
  loading.value = true
  try {
    await api.changePassword({
      old_password: form.old_password,
      password: form.password,
    })
    form.old_password = ''
    form.password = ''
    form.confirm_password = ''
    showToast('密码已修改。')
  } catch (error) {
    showToast(error.message, 'error')
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page-stack">
    <header class="page-header">
      <div><h1>个人信息</h1></div>
    </header>

    <section class="settings-form narrow-form">
      <label>
        <span>邮箱</span>
        <input :value="user?.email || '未绑定邮箱'" type="email" readonly />
      </label>
      <label>
        <span>手机号</span>
        <input :value="user?.phone || '未绑定手机号'" type="text" readonly />
      </label>
      <label>
        <span>角色</span>
        <input :value="user?.role === 'admin' ? '管理员' : '用户'" type="text" readonly />
      </label>
    </section>

    <form class="settings-form narrow-form" @submit.prevent="submit">
      <div class="section-heading">
        <h2>修改密码</h2>
      </div>
      <label>
        <span>原密码</span>
        <input v-model="form.old_password" type="password" autocomplete="current-password" required />
      </label>
      <label>
        <span>新密码</span>
        <input v-model="form.password" type="password" autocomplete="new-password" required />
      </label>
      <label>
        <span>确认密码</span>
        <input v-model="form.confirm_password" type="password" autocomplete="new-password" required />
      </label>
      <button type="submit" class="primary-action" :disabled="loading">
        <span>{{ loading ? '保存中' : '保存密码' }}</span>
      </button>
    </form>
  </div>
</template>
