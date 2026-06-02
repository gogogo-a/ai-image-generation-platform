<script setup>
import { inject, onMounted, reactive, ref } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import { api } from '../api/client'

const showToast = inject('showToast')
const items = ref([])
const page = ref(1)
const total = ref(0)
const pageSize = 12
const resetForms = reactive({})

async function load() {
  try {
    const data = await api.listUsers({ page: page.value, page_size: pageSize })
    items.value = data.items || []
    total.value = data.total || 0
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function update(item, patch) {
  try {
    await api.updateUser(item.id, patch)
    showToast('已保存。')
    await load()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function disable(item) {
  try {
    await api.disableUser(item.id)
    showToast('已停用。')
    await load()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function resetForm(item) {
  if (!resetForms[item.id]) {
    resetForms[item.id] = {
      open: false,
      password: '',
      confirm_password: '',
      loading: false,
    }
  }
  return resetForms[item.id]
}

function toggleReset(item) {
  const form = resetForm(item)
  form.open = !form.open
  form.password = ''
  form.confirm_password = ''
}

async function submitReset(item) {
  const form = resetForm(item)
  if (form.password !== form.confirm_password) {
    showToast('两次密码不一致。', 'error')
    return
  }
  form.loading = true
  try {
    await api.updateUser(item.id, { password: form.password })
    form.open = false
    form.password = ''
    form.confirm_password = ''
    showToast('密码已重置。')
  } catch (error) {
    showToast(error.message, 'error')
  } finally {
    form.loading = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page-stack">
    <header class="page-header">
      <div><h1>用户管理</h1></div>
      <button type="button" class="secondary-action" @click="load">
        <RefreshCw :size="16" aria-hidden="true" />
        <span>刷新</span>
      </button>
    </header>

    <section class="history-grid">
      <article v-for="item in items" :key="item.id" class="history-card">
        <div class="history-main">
          <div>
            <h2>{{ item.email || '未绑定邮箱' }}</h2>
            <p>{{ item.role === 'admin' ? '管理员' : '用户' }}</p>
          </div>
          <span class="status-pill" :class="{ ready: item.is_active, failed: !item.is_active }">
            {{ item.is_active ? '正常' : '已停用' }}
          </span>
        </div>
        <label class="select-field">
          <span>用户角色</span>
          <select :value="item.role" @change="update(item, { role: $event.target.value })">
            <option value="user">用户</option>
            <option value="admin">管理员</option>
          </select>
        </label>
        <label class="switch-row">
          <input :checked="item.is_active" type="checkbox" @change="update(item, { is_active: $event.target.checked })" />
          <span>允许登录</span>
        </label>
        <label class="switch-row">
          <input :checked="item.can_view_all" type="checkbox" @change="update(item, { can_view_all: $event.target.checked })" />
          <span>可查看全部记录</span>
        </label>
        <button type="button" class="secondary-action compact" :disabled="item.role === 'admin'" @click="disable(item)">
          停用用户
        </button>
        <button type="button" class="secondary-action compact" @click="toggleReset(item)">
          重置密码
        </button>
        <form v-if="resetForm(item).open" class="inline-reset-form" @submit.prevent="submitReset(item)">
          <label>
            <span>新密码</span>
            <input v-model="resetForm(item).password" type="password" autocomplete="new-password" required />
          </label>
          <label>
            <span>确认密码</span>
            <input v-model="resetForm(item).confirm_password" type="password" autocomplete="new-password" required />
          </label>
          <button type="submit" class="primary-action compact" :disabled="resetForm(item).loading">
            {{ resetForm(item).loading ? '保存中' : '保存密码' }}
          </button>
        </form>
      </article>
    </section>

    <div class="pager-row wide">
      <button class="pager-button" :disabled="page <= 1" @click="page--; load()">上一页</button>
      <span>第 {{ page }} 页 · 共 {{ total }} 个用户</span>
      <button class="pager-button" :disabled="page * pageSize >= total" @click="page++; load()">下一页</button>
    </div>
  </div>
</template>
