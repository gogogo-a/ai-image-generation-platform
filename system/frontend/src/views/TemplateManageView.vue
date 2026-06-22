<script setup>
import { computed, inject, onMounted, reactive, ref } from 'vue'
import { Check, Pencil, Plus, Trash2 } from 'lucide-vue-next'
import { api } from '../api/client'

const showToast = inject('showToast')
const confirmDialog = inject('confirmDialog')

const templateTypes = [
  { value: 'image', label: '图片生成模板', hint: '用于图片生成页' },
  { value: 'title', label: '标题生成模板', hint: '用于标题生成页' },
]

const activeType = ref('image')
const items = ref([])
const assignUsers = ref([])
const editingKey = ref(null)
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
  name: '',
  description: '',
  prompt: '',
  is_active: true,
})

const isEditing = computed(() => editingKey.value !== null)
const hasNextPage = computed(() => page.value * pageSize < total.value)
const activeMeta = computed(() => templateTypes.find((item) => item.value === activeType.value) || templateTypes[0])
const apiSet = computed(() => (
  activeType.value === 'title'
    ? {
        list: api.listTitleTemplates,
        create: api.createTitleTemplate,
        update: api.updateTitleTemplate,
        delete: api.deleteTitleTemplate,
      }
    : {
        list: api.listTemplates,
        create: api.createTemplate,
        update: api.updateTemplate,
        delete: api.deleteTemplate,
      }
))

function defaultPrompt() {
  if (activeType.value === 'title') {
    return '根据用户输入的商品信息生成标题，突出核心关键词、产品卖点和适用场景，标题要自然清晰、可直接使用。'
  }
  return '将这张真实产品图优化为高质量商品图，保持产品主体清晰，优化背景、光影、质感和整体观感。'
}

function resetForm() {
  editingKey.value = null
  form.name = ''
  form.description = ''
  form.prompt = defaultPrompt()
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
    const templateData = await apiSet.value.list({ page: nextPage, page_size: pageSize, keyword: keyword.value.trim() })
    items.value = templateData.items || []
    total.value = templateData.total || 0
    page.value = templateData.page || nextPage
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

function userTemplateKeys(user) {
  return activeType.value === 'title' ? (user.title_template_keys || []) : (user.image_template_keys || [])
}

function isAssignedToUser(user, key) {
  return userTemplateKeys(user).includes(key)
}

async function toggleUserAssignment(user, key, checked) {
  const current = new Set(userTemplateKeys(user))
  if (checked) current.add(key)
  else current.delete(key)
  const payload = activeType.value === 'title'
    ? { title_template_keys: [...current] }
    : { image_template_keys: [...current] }
  try {
    await api.updateUser(user.id, payload)
    showToast('已保存。')
    await loadAssignUsers()
  } catch (error) {
    showToast(error.message, 'error')
  }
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

async function switchType(type) {
  if (activeType.value === type) return
  activeType.value = type
  page.value = 1
  resetForm()
  await loadItems(1)
}

function editItem(item) {
  if (item.user_id !== currentUserId.value) return
  editModal.open = true
  editingKey.value = item.key
  form.name = item.name
  form.description = item.description
  form.prompt = item.prompt
  form.is_active = item.is_active
}

async function saveItem() {
  const payload = {
    name: form.name.trim(),
    description: form.description.trim(),
    prompt: form.prompt.trim(),
    is_active: form.is_active,
  }
  if (!payload.name || !payload.prompt) {
    showToast('请填写模板名称和提示词。', 'error')
    return
  }

  try {
    if (isEditing.value) {
      await apiSet.value.update(editingKey.value, payload)
      showToast('模板已保存。')
    } else {
      await apiSet.value.create(payload)
      showToast('模板已添加。')
      page.value = 1
    }
    closeEditModal()
    await loadItems()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function toggleItem(item) {
  if (item.user_id !== currentUserId.value) return
  try {
    await apiSet.value.update(item.key, { is_active: !item.is_active })
    showToast(item.is_active ? '模板已停用。' : '模板已启用。')
    await loadItems()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function deleteItem(item) {
  if (item.user_id !== currentUserId.value) return
  confirmDialog({
    title: '删除模板',
    message: `确定删除“${item.name}”吗？`,
    confirmText: '删除',
    onConfirm: async () => {
      try {
        await apiSet.value.delete(item.key)
        showToast('模板已删除。')
        await loadItems()
        if (editingKey.value === item.key) resetForm()
      } catch (error) {
        showToast(error.message, 'error')
      }
    },
  })
}

onMounted(async () => {
  resetForm()
  await loadItems()
})
</script>

<template>
  <div class="page-stack">
    <header class="page-header">
      <div>
        <h1>模板管理</h1>
      </div>
      <button type="button" class="secondary-action" @click="openCreateModal">
        <Plus :size="16" aria-hidden="true" />
        <span>新增模板</span>
      </button>
    </header>

    <div class="title-mode-toggle" role="group" aria-label="模板分类">
      <button
        v-for="item in templateTypes"
        :key="item.value"
        type="button"
        :class="{ active: activeType === item.value }"
        @click="switchType(item.value)"
      >
        {{ item.label }}
      </button>
    </div>

    <section class="key-list">
        <div class="section-heading">
          <h2>{{ activeMeta.label }}</h2>
        </div>

        <div class="control-panel management-search-panel">
          <label class="select-field history-search-field">
            <span>搜索模板</span>
            <input v-model="keyword" type="search" autocomplete="off" placeholder="搜索模板" @keyup.enter="applySearch" />
          </label>
          <button type="button" class="secondary-action compact" @click="applySearch">
            <span>搜索</span>
          </button>
        </div>

        <article v-for="item in items" :key="item.key" class="key-card template-manage-card">
          <div>
            <div class="key-title">
              <h3>{{ item.name }}</h3>
              <span class="status-pill" :class="{ ready: item.is_active }">
                {{ item.is_active ? '启用' : '停用' }}
              </span>
            </div>
            <p>{{ item.description || '未填写说明' }}</p>
            <p class="prompt-preview">{{ item.prompt }}</p>
          </div>
          <div class="key-actions">
            <button type="button" class="secondary-action compact" :disabled="item.user_id !== currentUserId" @click="openAssignModal(item)">
              分配用户
            </button>
            <button type="button" class="icon-button" aria-label="编辑模板" :disabled="item.user_id !== currentUserId" @click="editItem(item)">
              <Pencil :size="16" aria-hidden="true" />
            </button>
            <button type="button" class="icon-button" aria-label="切换模板状态" :disabled="item.user_id !== currentUserId" @click="toggleItem(item)">
              <Check :size="16" aria-hidden="true" />
            </button>
            <button
              type="button"
              class="icon-button danger"
              aria-label="删除模板"
              :disabled="item.user_id !== currentUserId"
              @click="deleteItem(item)"
            >
              <Trash2 :size="16" aria-hidden="true" />
            </button>
          </div>
        </article>

        <div v-if="!items.length" class="empty-state">
          暂无模板
        </div>

        <div v-if="total > pageSize" class="pager-row wide">
          <button class="pager-button" :disabled="page <= 1" @click="loadItems(page - 1)">上一页</button>
          <span>第 {{ page }} 页 · 共 {{ total }} 个模板</span>
          <button class="pager-button" :disabled="!hasNextPage" @click="loadItems(page + 1)">下一页</button>
        </div>
    </section>

    <div v-if="editModal.open" class="assignment-backdrop" role="presentation" @click.self="closeEditModal">
      <section class="assignment-modal edit-resource-modal" role="dialog" aria-modal="true" :aria-label="isEditing ? '编辑模板' : '新增模板'">
        <header class="assignment-header">
          <div>
            <h2>{{ isEditing ? '编辑模板' : '新增模板' }}</h2>
            <p>{{ activeMeta.hint }}</p>
          </div>
          <button type="button" class="icon-button" aria-label="关闭" @click="closeEditModal">×</button>
        </header>

        <form class="settings-form modal-resource-form" @submit.prevent="saveItem">
          <label>
            <span>模板名称</span>
            <input
              v-model="form.name"
              type="text"
              autocomplete="off"
              :placeholder="activeType === 'title' ? '例如：Amazon 标题' : '例如：ins 高级生活感'"
              required
            />
          </label>
          <label>
            <span>简短说明</span>
            <input v-model="form.description" type="text" autocomplete="off" placeholder="用于选择模板时快速识别" />
          </label>
          <label>
            <span>模板提示词</span>
            <textarea v-model="form.prompt" rows="10" required />
          </label>
          <label class="switch-row">
            <input v-model="form.is_active" type="checkbox" />
            <span>启用模板</span>
          </label>

          <button type="submit" class="primary-action">
            <Check :size="18" aria-hidden="true" />
            <span>保存模板</span>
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
              :checked="isAssignedToUser(user, assignModal.item?.key)"
              type="checkbox"
              @change="toggleUserAssignment(user, assignModal.item.key, $event.target.checked)"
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
