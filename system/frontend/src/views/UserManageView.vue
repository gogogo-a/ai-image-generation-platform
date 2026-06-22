<script setup>
import { inject, onMounted, reactive, ref } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import { api } from '../api/client'

const showToast = inject('showToast')
const items = ref([])
const page = ref(1)
const total = ref(0)
const keyword = ref('')
const pageSize = 12
const editingUser = ref(null)
const passwordUser = ref(null)
const navOptions = [
  { key: 'generate', label: '图片生成' },
  { key: 'batch-image', label: '批量改图' },
  { key: 'titles', label: '标题生成' },
  { key: 'history', label: '作品记录' },
  { key: 'templates', label: '风格模板' },
  { key: 'api', label: 'API 配置' },
  { key: 'profile', label: '个人信息' },
]
const editForm = reactive({
  role: 'user',
  phone: '',
  is_active: true,
  can_view_all: false,
  nav_items: [],
})
const passwordForm = reactive({
  password: '',
  confirm_password: '',
  loading: false,
})

async function load() {
  try {
    const userData = await api.listUsers({ page: page.value, page_size: pageSize, keyword: keyword.value.trim() })
    items.value = userData.items || []
    total.value = userData.total || 0
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function applySearch() {
  page.value = 1
  load()
}

function openEdit(item) {
  editingUser.value = item
  editForm.role = item.role
  editForm.phone = item.phone || ''
  editForm.is_active = Boolean(item.is_active)
  editForm.can_view_all = Boolean(item.can_view_all)
  editForm.nav_items = [...(item.nav_items || [])]
}

function closeEdit() {
  editingUser.value = null
}

async function saveEdit() {
  if (!editingUser.value) return
  try {
    const payload = {
      role: editForm.role,
      phone: editForm.phone.trim(),
      is_active: editForm.is_active,
      can_view_all: editForm.can_view_all,
    }
    if (editForm.role !== 'admin') payload.nav_items = editForm.nav_items
    await api.updateUser(editingUser.value.id, payload)
    showToast('已保存。')
    closeEdit()
    await load()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function openPassword(item) {
  passwordUser.value = item
  passwordForm.password = ''
  passwordForm.confirm_password = ''
}

function closePassword() {
  passwordUser.value = null
  passwordForm.password = ''
  passwordForm.confirm_password = ''
  passwordForm.loading = false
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

async function submitPassword() {
  if (!passwordUser.value) return
  if (passwordForm.password !== passwordForm.confirm_password) {
    showToast('两次密码不一致。', 'error')
    return
  }
  passwordForm.loading = true
  try {
    await api.updateUser(passwordUser.value.id, { password: passwordForm.password })
    closePassword()
    showToast('密码已重置。')
  } catch (error) {
    showToast(error.message, 'error')
  } finally {
    passwordForm.loading = false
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

    <section class="control-panel management-search-panel">
      <label class="select-field history-search-field">
        <span>搜索账号</span>
        <input v-model="keyword" type="search" autocomplete="off" placeholder="搜索邮箱或手机号" @keyup.enter="applySearch" />
      </label>
      <button type="button" class="secondary-action compact" @click="applySearch">
        <span>搜索</span>
      </button>
    </section>

    <section class="history-grid">
      <article v-for="item in items" :key="item.id" class="history-card">
        <div class="history-main">
          <div>
            <h2>{{ item.email || '未绑定邮箱' }}</h2>
            <p>{{ item.phone || '未绑定手机号' }} · {{ item.role === 'admin' ? '管理员' : '用户' }}</p>
          </div>
          <span class="status-pill" :class="{ ready: item.is_active, failed: !item.is_active }">
            {{ item.is_active ? '正常' : '已停用' }}
          </span>
        </div>
        <div class="task-actions">
          <button type="button" class="secondary-action compact" @click="openEdit(item)">
            编辑
          </button>
          <button type="button" class="secondary-action compact" @click="openPassword(item)">
            修改密码
          </button>
          <button type="button" class="secondary-action compact" :disabled="item.role === 'admin'" @click="disable(item)">
            停用用户
          </button>
        </div>
      </article>
    </section>

    <div class="pager-row wide">
      <button class="pager-button" :disabled="page <= 1" @click="page--; load()">上一页</button>
      <span>第 {{ page }} 页 · 共 {{ total }} 个用户</span>
      <button class="pager-button" :disabled="page * pageSize >= total" @click="page++; load()">下一页</button>
    </div>

    <div v-if="editingUser" class="assignment-backdrop" role="presentation" @click.self="closeEdit">
      <section class="assignment-modal edit-resource-modal" role="dialog" aria-modal="true" aria-label="编辑用户">
        <header class="assignment-header">
          <div>
            <h2>编辑用户</h2>
            <p>{{ editingUser.email || editingUser.phone || '未绑定账号' }}</p>
          </div>
          <button type="button" class="icon-button" aria-label="关闭" @click="closeEdit">×</button>
        </header>

        <form class="settings-form modal-resource-form" @submit.prevent="saveEdit">
          <label>
            <span>用户角色</span>
            <select v-model="editForm.role">
              <option value="user">用户</option>
              <option value="admin">管理员</option>
            </select>
          </label>
          <label>
            <span>手机号</span>
            <input v-model="editForm.phone" type="tel" autocomplete="tel" placeholder="未绑定手机号" />
          </label>
          <label class="switch-row">
            <input v-model="editForm.is_active" type="checkbox" />
            <span>允许登录</span>
          </label>
          <label class="switch-row">
            <input v-model="editForm.can_view_all" type="checkbox" />
            <span>可查看全部记录</span>
          </label>
          <div v-if="editForm.role !== 'admin'" class="grant-panel">
            <div class="grant-group">
              <span>可见导航</span>
              <label v-for="nav in navOptions" :key="nav.key" class="switch-row">
                <input v-model="editForm.nav_items" type="checkbox" :value="nav.key" />
                <span>{{ nav.label }}</span>
              </label>
            </div>
          </div>
          <button type="submit" class="primary-action">
            保存用户
          </button>
        </form>
      </section>
    </div>

    <div v-if="passwordUser" class="assignment-backdrop" role="presentation" @click.self="closePassword">
      <section class="assignment-modal" role="dialog" aria-modal="true" aria-label="修改密码">
        <header class="assignment-header">
          <div>
            <h2>修改密码</h2>
            <p>{{ passwordUser.email || passwordUser.phone || '未绑定账号' }}</p>
          </div>
          <button type="button" class="icon-button" aria-label="关闭" @click="closePassword">×</button>
        </header>

        <form class="settings-form modal-resource-form" @submit.prevent="submitPassword">
          <label>
            <span>新密码</span>
            <input v-model="passwordForm.password" type="password" autocomplete="new-password" required />
          </label>
          <label>
            <span>确认密码</span>
            <input v-model="passwordForm.confirm_password" type="password" autocomplete="new-password" required />
          </label>
          <button type="submit" class="primary-action" :disabled="passwordForm.loading">
            {{ passwordForm.loading ? '保存中' : '保存密码' }}
          </button>
        </form>
      </section>
    </div>
  </div>
</template>
