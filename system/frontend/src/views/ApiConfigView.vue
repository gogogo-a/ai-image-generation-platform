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
const editingId = ref(null)
const fetchingModels = ref(false)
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

async function loadItems() {
  try {
    const data = await api.listApiKeys()
    items.value = data.items || []
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function editItem(item) {
  editingId.value = item.id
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
    }
    resetForm()
    await loadItems()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function deleteItem(item) {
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
      <button type="button" class="secondary-action" @click="resetForm">
        <Plus :size="16" aria-hidden="true" />
        <span>新增配置</span>
      </button>
    </header>

    <section class="settings-grid">
      <form class="settings-form" @submit.prevent="saveItem">
        <div class="section-heading">
          <h2>{{ isEditing ? '编辑配置' : '新增配置' }}</h2>
          <p>完整 Key 只在保存时提交</p>
        </div>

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

      <section class="key-list">
        <div class="section-heading">
          <h2>配置列表</h2>
          <p>列表仅显示脱敏信息</p>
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
            <button type="button" class="icon-button" aria-label="编辑配置" @click="editItem(item)">
              <Pencil :size="16" aria-hidden="true" />
            </button>
            <button
              type="button"
              class="icon-button"
              aria-label="设为当前配置"
              :disabled="item.is_active"
              @click="activateItem(item)"
            >
              <Check :size="16" aria-hidden="true" />
            </button>
            <button type="button" class="icon-button danger" aria-label="删除配置" @click="deleteItem(item)">
              <Trash2 :size="16" aria-hidden="true" />
            </button>
          </div>
        </article>

        <div v-if="!items.length" class="empty-state">
          暂无 API 配置
        </div>
      </section>
    </section>
  </div>
</template>
