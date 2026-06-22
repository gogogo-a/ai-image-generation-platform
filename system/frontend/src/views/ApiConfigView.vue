<script setup>
import { computed, inject, onMounted, reactive, ref } from 'vue'
import { Check, Image as ImageIcon, MessageSquareText, Pencil, Plus, RefreshCw, Trash2 } from 'lucide-vue-next'
import { api } from '../api/client'

const showToast = inject('showToast')
const confirmDialog = inject('confirmDialog')

const typeOptions = [
  { value: 'image', label: '图片模型' },
  { value: 'text', label: '文本模型' },
  { value: 'unknown', label: '未分类' },
]

const items = ref([])
const assignUsers = ref([])
const editingId = ref(null)
const fetchingModels = ref(false)
const page = ref(1)
const total = ref(0)
const keyword = ref('')
const pageSize = 8
const currentUserId = computed(() => JSON.parse(localStorage.getItem('auth_user') || '{}').id)
const assignModal = reactive({
  open: false,
  item: null,
  page: 1,
  total: 0,
  loading: false,
})
const editModal = reactive({
  open: false,
})
const assignPageSize = 8
const form = reactive({
  name: '默认中转通道',
  base_url: 'https://api.xstx.info',
  api_key: '',
  model: 'gpt-image-2',
  text_model: 'gpt-5.5',
  models: [],
  max_batch_size: 5,
  is_active: true,
})

const isEditing = computed(() => editingId.value !== null)
const hasNextPage = computed(() => page.value * pageSize < total.value)
const imageModels = computed(() => form.models.filter((item) => item.type === 'image').map((item) => item.id))
const textModels = computed(() => form.models.filter((item) => item.type === 'text').map((item) => item.id))

function normalizeModels(models = []) {
  const seen = new Set()
  return models
    .map((item) => ({
      id: String(item.id || item.name || '').trim(),
      type: ['image', 'text', 'unknown'].includes(item.type) ? item.type : 'unknown',
    }))
    .filter((item) => {
      if (!item.id || seen.has(item.id)) return false
      seen.add(item.id)
      return true
    })
}

function syncSelectedModels() {
  if (imageModels.value.length && !imageModels.value.includes(form.model)) {
    form.model = imageModels.value[0]
  }
  if (textModels.value.length && !textModels.value.includes(form.text_model)) {
    form.text_model = textModels.value[0]
  }
}

function resetForm() {
  editingId.value = null
  form.name = '默认中转通道'
  form.base_url = 'https://api.xstx.info'
  form.api_key = ''
  form.model = 'gpt-image-2'
  form.text_model = 'gpt-5.5'
  form.models = []
  form.max_batch_size = 5
  form.is_active = true
}

function openCreateModal() {
  resetForm()
  editModal.open = true
}

function closeEditModal() {
  editModal.open = false
  resetForm()
}

async function loadItems(nextPage = page.value) {
  try {
    const keyData = await api.listApiKeys({ page: nextPage, page_size: pageSize, keyword: keyword.value.trim() })
    items.value = keyData.items || []
    total.value = keyData.total || 0
    page.value = keyData.page || nextPage
    if (!items.value.length && page.value > 1) {
      await loadItems(page.value - 1)
    }
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function applySearch() {
  page.value = 1
  loadItems(1)
}

function isAssignedToUser(user, channelId) {
  return (user.api_channel_ids || []).map(Number).includes(Number(channelId))
}

async function loadAssignUsers(page = assignModal.page) {
  if (!assignModal.item) return
  assignModal.loading = true
  try {
    const data = await api.listUsers({ page, page_size: assignPageSize })
    assignUsers.value = (data.items || []).filter((item) => item.role !== 'admin')
    assignModal.total = data.total || 0
    assignModal.page = page
  } catch (error) {
    showToast(error.message, 'error')
  } finally {
    assignModal.loading = false
  }
}

async function openAssignModal(item) {
  assignModal.open = true
  assignModal.item = item
  assignModal.page = 1
  assignUsers.value = []
  await loadAssignUsers(1)
}

function closeAssignModal() {
  assignModal.open = false
  assignModal.item = null
  assignUsers.value = []
}

async function toggleUserAssignment(user, channelId, checked) {
  const current = new Set((user.api_channel_ids || []).map(Number))
  if (checked) current.add(Number(channelId))
  else current.delete(Number(channelId))
  try {
    await api.updateUser(user.id, { api_channel_ids: [...current] })
    showToast('已保存。')
    await loadAssignUsers()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function editItem(item) {
  if (item.user_id !== currentUserId.value) return
  editingId.value = item.id
  editModal.open = true
  form.name = item.name
  form.base_url = item.base_url
  form.api_key = ''
  form.model = item.model || 'gpt-image-2'
  form.text_model = item.text_model || 'gpt-5.5'
  form.models = normalizeModels(item.models || [])
  form.max_batch_size = item.max_batch_size
  form.is_active = item.is_active
}

function applyModels(data) {
  form.models = normalizeModels(data.items || data.item?.models || [])
  if (data.model && imageModels.value.includes(data.model)) form.model = data.model
  if (data.text_model && textModels.value.includes(data.text_model)) form.text_model = data.text_model
  syncSelectedModels()
}

async function fetchModelList() {
  const baseUrl = form.base_url.trim()
  const apiKey = form.api_key.trim()
  if (!baseUrl) {
    showToast('请填写中转地址。', 'error')
    return
  }
  if (!isEditing.value && !apiKey) {
    showToast('请填写 API Key。', 'error')
    return
  }

  fetchingModels.value = true
  try {
    const payload = { base_url: baseUrl }
    if (apiKey) payload.api_key = apiKey
    const data = isEditing.value
      ? await api.refreshApiKeyModels(editingId.value, payload)
      : await api.fetchApiKeyModels(payload)
    applyModels(data)
    showToast('模型列表已更新。')
    if (isEditing.value) await loadItems()
  } catch (error) {
    showToast(error.message, 'error')
  } finally {
    fetchingModels.value = false
  }
}

async function saveItem() {
  const payload = {
    name: form.name,
    base_url: form.base_url,
    model: form.model || 'gpt-image-2',
    text_model: form.text_model || 'gpt-5.5',
    models: form.models,
    max_batch_size: Number(form.max_batch_size),
    is_active: form.is_active,
  }
  if (form.api_key.trim()) {
    payload.api_key = form.api_key.trim()
  }
  if (!isEditing.value && !payload.api_key) {
    showToast('请填写 API Key。', 'error')
    return
  }

  try {
    if (isEditing.value) {
      await api.updateApiKey(editingId.value, payload)
      showToast('配置已保存。')
    } else {
      await api.createApiKey({ ...payload, api_key: form.api_key.trim() })
      showToast('配置已添加。')
      page.value = 1
    }
    closeEditModal()
    await loadItems()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function deleteItem(item) {
  if (item.user_id !== currentUserId.value) return
  confirmDialog({
    title: '删除配置',
    message: `确定删除“${item.name}”吗？`,
    confirmText: '删除',
    onConfirm: async () => {
      try {
        await api.deleteApiKey(item.id)
        showToast('配置已删除。')
        await loadItems()
        if (editingId.value === item.id) resetForm()
      } catch (error) {
        showToast(error.message, 'error')
      }
    },
  })
}

async function activateItem(item) {
  if (item.user_id !== currentUserId.value) return
  try {
    await api.updateApiKey(item.id, { is_active: true })
    showToast('已设为当前配置。')
    await loadItems()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function modelCount(item, type) {
  return (item.models || []).filter((model) => model.type === type).length
}

onMounted(loadItems)
</script>

<template>
  <div class="page-stack">
    <header class="page-header">
      <div>
        <h1>API 配置</h1>
      </div>
      <button type="button" class="secondary-action" @click="openCreateModal">
        <Plus :size="16" aria-hidden="true" />
        <span>新增配置</span>
      </button>
    </header>

    <section class="key-list">
        <div class="section-heading">
          <h2>配置列表</h2>
          <p>列表仅显示脱敏信息</p>
        </div>

        <div class="control-panel management-search-panel">
          <label class="select-field history-search-field">
            <span>搜索配置</span>
            <input v-model="keyword" type="search" autocomplete="off" placeholder="搜索配置名称" @keyup.enter="applySearch" />
          </label>
          <button type="button" class="secondary-action compact" @click="applySearch">
            <span>搜索</span>
          </button>
        </div>

        <article v-for="item in items" :key="item.id" class="key-card">
          <div class="key-card-main">
            <div class="key-title">
              <h3>{{ item.name }}</h3>
              <span v-if="item.is_active" class="status-pill ready">当前</span>
            </div>
            <p>{{ item.base_url }}</p>
            <p>{{ item.masked_key }} · 并发 {{ item.max_batch_size }} 个</p>
            <div class="key-model-summary">
              <span><ImageIcon :size="14" aria-hidden="true" />{{ item.model || '未选择' }}</span>
              <span><MessageSquareText :size="14" aria-hidden="true" />{{ item.text_model || '未选择' }}</span>
            </div>
            <p v-if="item.models?.length">
              图片 {{ modelCount(item, 'image') }} 个 · 文本 {{ modelCount(item, 'text') }} 个
            </p>
          </div>
          <div class="key-actions">
            <button type="button" class="secondary-action compact" :disabled="item.user_id !== currentUserId" @click="openAssignModal(item)">
              分配用户
            </button>
            <button type="button" class="icon-button" aria-label="编辑配置" :disabled="item.user_id !== currentUserId" @click="editItem(item)">
              <Pencil :size="16" aria-hidden="true" />
            </button>
            <button
              type="button"
              class="icon-button"
              aria-label="设为当前配置"
              :disabled="item.is_active || item.user_id !== currentUserId"
              @click="activateItem(item)"
            >
              <Check :size="16" aria-hidden="true" />
            </button>
            <button type="button" class="icon-button danger" aria-label="删除配置" :disabled="item.user_id !== currentUserId" @click="deleteItem(item)">
              <Trash2 :size="16" aria-hidden="true" />
            </button>
          </div>
        </article>

        <div v-if="!items.length" class="empty-state">
          暂无 API 配置
        </div>

        <div v-if="total > pageSize" class="pager-row wide">
          <button class="pager-button" :disabled="page <= 1" @click="loadItems(page - 1)">上一页</button>
          <span>第 {{ page }} 页 · 共 {{ total }} 个配置</span>
          <button class="pager-button" :disabled="!hasNextPage" @click="loadItems(page + 1)">下一页</button>
        </div>
    </section>

    <div v-if="editModal.open" class="assignment-backdrop" role="presentation" @click.self="closeEditModal">
      <section class="assignment-modal edit-resource-modal" role="dialog" aria-modal="true" :aria-label="isEditing ? '编辑配置' : '新增配置'">
        <header class="assignment-header">
          <div>
            <h2>{{ isEditing ? '编辑配置' : '新增配置' }}</h2>
          </div>
          <button type="button" class="icon-button" aria-label="关闭" @click="closeEditModal">×</button>
        </header>

        <form class="settings-form modal-resource-form" @submit.prevent="saveItem">
          <label>
            <span>名称</span>
            <input v-model="form.name" type="text" autocomplete="off" required />
          </label>
          <label>
            <span>中转地址</span>
            <input v-model="form.base_url" type="url" autocomplete="off" required />
          </label>
          <label>
            <span>API Key</span>
            <input
              v-model="form.api_key"
              type="password"
              autocomplete="off"
              :required="!isEditing"
              :placeholder="isEditing ? '留空保持原值' : '请输入 API Key'"
            />
          </label>

          <div class="model-fetch-row">
            <button type="button" class="secondary-action" :disabled="fetchingModels" @click="fetchModelList">
              <RefreshCw :class="{ spin: fetchingModels }" :size="16" aria-hidden="true" />
              <span>{{ fetchingModels ? '获取中' : '获取模型列表' }}</span>
            </button>
            <span v-if="form.models.length" class="model-count-text">
              已获取 {{ form.models.length }} 个模型
            </span>
          </div>

          <div v-if="form.models.length" class="model-default-grid">
            <label>
              <span>默认图片模型</span>
              <select v-model="form.model" :disabled="!imageModels.length">
                <option v-if="!imageModels.length" value="">暂无图片模型</option>
                <option v-for="item in imageModels" :key="item" :value="item">{{ item }}</option>
              </select>
            </label>
            <label>
              <span>默认文本模型</span>
              <select v-model="form.text_model" :disabled="!textModels.length">
                <option v-if="!textModels.length" value="">暂无文本模型</option>
                <option v-for="item in textModels" :key="item" :value="item">{{ item }}</option>
              </select>
            </label>
          </div>

          <div v-if="form.models.length" class="model-list-editor">
            <div v-for="item in form.models" :key="item.id" class="model-type-row">
              <span :title="item.id">{{ item.id }}</span>
              <select v-model="item.type" @change="syncSelectedModels">
                <option v-for="option in typeOptions" :key="option.value" :value="option.value">
                  {{ option.label }}
                </option>
              </select>
            </div>
          </div>

          <label>
            <span>并发请求数</span>
            <input v-model.number="form.max_batch_size" type="number" min="1" max="10" required />
          </label>
          <label class="switch-row">
            <input v-model="form.is_active" type="checkbox" />
            <span>设为当前配置</span>
          </label>

          <button type="submit" class="primary-action">
            <Check :size="18" aria-hidden="true" />
            <span>保存配置</span>
          </button>
        </form>
      </section>
    </div>

    <div v-if="assignModal.open" class="assignment-backdrop" role="presentation" @click.self="closeAssignModal">
      <section class="assignment-modal" role="dialog" aria-modal="true" aria-label="分配用户">
        <header class="assignment-header">
          <div>
            <h2>分配用户</h2>
            <p>{{ assignModal.item?.name }}</p>
          </div>
          <button type="button" class="icon-button" aria-label="关闭" @click="closeAssignModal">×</button>
        </header>

        <div class="assignment-list">
          <label v-for="user in assignUsers" :key="user.id" class="assignment-row">
            <input
              :checked="isAssignedToUser(user, assignModal.item?.id)"
              type="checkbox"
              @change="toggleUserAssignment(user, assignModal.item.id, $event.target.checked)"
            />
            <span>{{ user.email || user.phone || '未绑定账号' }}</span>
          </label>
          <div v-if="!assignUsers.length && !assignModal.loading" class="empty-state">暂无用户</div>
        </div>

        <div class="pager-row wide">
          <button class="pager-button" :disabled="assignModal.page <= 1 || assignModal.loading" @click="loadAssignUsers(assignModal.page - 1)">上一页</button>
          <span>第 {{ assignModal.page }} 页 · 共 {{ assignModal.total }} 个用户</span>
          <button class="pager-button" :disabled="assignModal.page * assignPageSize >= assignModal.total || assignModal.loading" @click="loadAssignUsers(assignModal.page + 1)">下一页</button>
        </div>
      </section>
    </div>
  </div>
</template>
