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
const editingKey = ref(null)
const form = reactive({
  name: '',
  description: '',
  prompt: '',
  is_active: true,
})

const isEditing = computed(() => editingKey.value !== null)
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

async function loadItems() {
  try {
    const data = await apiSet.value.list()
    items.value = data.items || []
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function switchType(type) {
  if (activeType.value === type) return
  activeType.value = type
  resetForm()
  await loadItems()
}

function editItem(item) {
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
    }
    resetForm()
    await loadItems()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function toggleItem(item) {
  try {
    await apiSet.value.update(item.key, { is_active: !item.is_active })
    showToast(item.is_active ? '模板已停用。' : '模板已启用。')
    await loadItems()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function deleteItem(item) {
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
      <button type="button" class="secondary-action" @click="resetForm">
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

    <section class="settings-grid">
      <form class="settings-form" @submit.prevent="saveItem">
        <div class="section-heading">
          <h2>{{ isEditing ? '编辑模板' : '新增模板' }}</h2>
          <p>{{ activeMeta.hint }}</p>
        </div>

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

      <section class="key-list">
        <div class="section-heading">
          <h2>{{ activeMeta.label }}</h2>
          <p>只显示当前账号创建的模板</p>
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
            <button type="button" class="icon-button" aria-label="编辑模板" @click="editItem(item)">
              <Pencil :size="16" aria-hidden="true" />
            </button>
            <button type="button" class="icon-button" aria-label="切换模板状态" @click="toggleItem(item)">
              <Check :size="16" aria-hidden="true" />
            </button>
            <button
              type="button"
              class="icon-button danger"
              aria-label="删除模板"
              @click="deleteItem(item)"
            >
              <Trash2 :size="16" aria-hidden="true" />
            </button>
          </div>
        </article>

        <div v-if="!items.length" class="empty-state">
          暂无模板
        </div>
      </section>
    </section>
  </div>
</template>
