<script setup>
import { inject, onMounted, ref } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import { api } from '../api/client'

const showToast = inject('showToast')
const items = ref([])
const page = ref(1)
const total = ref(0)
const pageSize = 12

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
            <h2>{{ item.username }}</h2>
            <p>{{ item.email || '未绑定邮箱' }} · {{ item.role === 'admin' ? '管理员' : '用户' }}</p>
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
          停用账号
        </button>
      </article>
    </section>

    <div class="pager-row wide">
      <button class="pager-button" :disabled="page <= 1" @click="page--; load()">上一页</button>
      <span>第 {{ page }} 页 · 共 {{ total }} 个用户</span>
      <button class="pager-button" :disabled="page * pageSize >= total" @click="page++; load()">下一页</button>
    </div>
  </div>
</template>
