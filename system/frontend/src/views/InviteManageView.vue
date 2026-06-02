<script setup>
import { inject, onMounted, reactive, ref } from 'vue'
import { api } from '../api/client'

const showToast = inject('showToast')
const items = ref([])
const form = reactive({ email: '' })

function inviteUrl(item) {
  return `${location.origin}${item.invite_path}`
}

async function load() {
  try {
    const data = await api.listInvites()
    items.value = data.items || []
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function create() {
  try {
    await api.createInvite({ email: form.email })
    form.email = ''
    showToast('邀请链接已生成。')
    await load()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function copy(item) {
  await navigator.clipboard.writeText(inviteUrl(item))
  showToast('邀请链接已复制。')
}

async function remove(item) {
  if (item.is_used) {
    showToast('已使用的邀请不能删除。', 'error')
    return
  }
  try {
    await api.deleteInvite(item.id)
    showToast('邀请已删除。')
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
      <div><h1>邀请管理</h1></div>
    </header>

    <form class="settings-form narrow-form" @submit.prevent="create">
      <div class="section-heading">
        <h2>生成邀请链接</h2>
        <p>填写对方邮箱后复制链接发给对方</p>
      </div>
      <label>
        <span>邮箱</span>
        <input v-model="form.email" type="email" required />
      </label>
      <button type="submit" class="primary-action">生成邀请</button>
    </form>

    <section class="history-grid">
      <article v-for="item in items" :key="item.id" class="history-card">
        <div class="history-main">
          <div>
            <h2>{{ item.email }}</h2>
            <p>{{ inviteUrl(item) }}</p>
          </div>
          <span class="status-pill" :class="{ ready: !item.is_used, failed: item.is_used }">
            {{ item.is_used ? '已使用' : '待注册' }}
          </span>
        </div>
        <div class="task-actions">
          <button type="button" class="secondary-action compact" @click="copy(item)">复制链接</button>
          <button type="button" class="secondary-action compact" :disabled="item.is_used" @click="remove(item)">
            {{ item.is_used ? '不可删除' : '删除' }}
          </button>
        </div>
      </article>
    </section>
  </div>
</template>
