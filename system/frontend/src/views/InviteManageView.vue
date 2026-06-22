<script setup>
import { inject, onMounted, reactive, ref } from 'vue'
import { api } from '../api/client'

const showToast = inject('showToast')
const items = ref([])
const page = ref(1)
const total = ref(0)
const keyword = ref('')
const pageSize = 12
const options = reactive({ api_channels: [], image_templates: [], title_templates: [] })
const navOptions = [
  { key: 'generate', label: '图片生成' },
  { key: 'batch-image', label: '批量改图' },
  { key: 'titles', label: '标题生成' },
  { key: 'history', label: '作品记录' },
  { key: 'templates', label: '风格模板' },
  { key: 'api', label: 'API 配置' },
  { key: 'profile', label: '个人信息' },
]
const form = reactive({
  email: '',
  phone: '',
  nav_items: ['generate', 'batch-image', 'titles', 'history', 'profile'],
  api_channel_ids: [],
  image_template_keys: [],
  title_template_keys: [],
})

function inviteUrl(item) {
  return `${location.origin}${item.invite_path}`
}

function inviteAccount(item) {
  return item.email || item.phone || item.account || '未绑定账号'
}

async function load() {
  try {
    const [inviteData, optionData] = await Promise.all([
      api.listInvites({ page: page.value, page_size: pageSize, keyword: keyword.value.trim() }),
      api.getGrantOptions(),
    ])
    items.value = inviteData.items || []
    total.value = inviteData.total || 0
    page.value = inviteData.page || page.value
    if (!items.value.length && page.value > 1) {
      page.value -= 1
      await load()
      return
    }
    options.api_channels = optionData.api_channels || []
    options.image_templates = optionData.image_templates || []
    options.title_templates = optionData.title_templates || []
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function applySearch() {
  page.value = 1
  load()
}

async function create() {
  try {
    await api.createInvite({
      email: form.email,
      phone: form.phone,
      nav_items: form.nav_items,
      api_channel_ids: form.api_channel_ids.map(Number),
      image_template_keys: form.image_template_keys,
      title_template_keys: form.title_template_keys,
    })
    form.email = ''
    form.phone = ''
    form.nav_items = ['generate', 'batch-image', 'titles', 'history', 'profile']
    form.api_channel_ids = []
    form.image_template_keys = []
    form.title_template_keys = []
    page.value = 1
    showToast('邀请链接已生成。')
    await load()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function writeClipboardText(value) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(value)
      return
    } catch {
    }
  }
  const textarea = document.createElement('textarea')
  textarea.value = value
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.top = '-9999px'
  document.body.appendChild(textarea)
  textarea.select()
  try {
    const copied = document.execCommand('copy')
    if (!copied) throw new Error('copy failed')
  } finally {
    document.body.removeChild(textarea)
  }
}

async function copy(item) {
  try {
    await writeClipboardText(inviteUrl(item))
    showToast('邀请链接已复制。')
  } catch (error) {
    showToast('复制失败，请手动复制链接。', 'error')
  }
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
      </div>
      <label>
        <span>邮箱</span>
        <input v-model="form.email" type="email" autocomplete="email" />
      </label>
      <label>
        <span>手机号</span>
        <input v-model="form.phone" type="tel" autocomplete="tel" />
      </label>
      <div class="grant-panel">
        <div class="grant-group">
          <span>可见导航</span>
          <label v-for="item in navOptions" :key="item.key" class="switch-row">
            <input v-model="form.nav_items" type="checkbox" :value="item.key" />
            <span>{{ item.label }}</span>
          </label>
        </div>
        <div class="grant-group">
          <span>可用 API 配置</span>
          <label v-for="item in options.api_channels" :key="item.id" class="switch-row">
            <input v-model="form.api_channel_ids" type="checkbox" :value="item.id" />
            <span>{{ item.name }}</span>
          </label>
        </div>
        <div class="grant-group">
          <span>可用图片模板</span>
          <label v-for="item in options.image_templates" :key="item.key" class="switch-row">
            <input v-model="form.image_template_keys" type="checkbox" :value="item.key" />
            <span>{{ item.name }}</span>
          </label>
        </div>
        <div class="grant-group">
          <span>可用标题模板</span>
          <label v-for="item in options.title_templates" :key="item.key" class="switch-row">
            <input v-model="form.title_template_keys" type="checkbox" :value="item.key" />
            <span>{{ item.name }}</span>
          </label>
        </div>
      </div>
      <button type="submit" class="primary-action">生成邀请</button>
    </form>

    <section class="control-panel management-search-panel">
      <label class="select-field history-search-field">
        <span>搜索邀请</span>
        <input v-model="keyword" type="search" autocomplete="off" placeholder="搜索邮箱、手机号或邀请码" @keyup.enter="applySearch" />
      </label>
      <button type="button" class="secondary-action compact" @click="applySearch">
        <span>搜索</span>
      </button>
    </section>

    <section class="history-grid">
      <article v-for="item in items" :key="item.id" class="history-card">
        <div class="history-main">
          <div>
            <h2>{{ inviteAccount(item) }}</h2>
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

    <div v-if="total > pageSize" class="pager-row wide">
      <button class="pager-button" :disabled="page <= 1" @click="page--; load()">上一页</button>
      <span>第 {{ page }} 页 · 共 {{ total }} 个邀请</span>
      <button class="pager-button" :disabled="page * pageSize >= total" @click="page++; load()">下一页</button>
    </div>
  </div>
</template>
