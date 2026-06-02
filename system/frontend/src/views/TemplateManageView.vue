<script setup>
import { computed, inject, onMounted, reactive, ref } from 'vue'
import { Check, Pencil, Plus, Trash2 } from 'lucide-vue-next'
import { api } from '../api/client'

const showToast = inject('showToast')
const confirmDialog = inject('confirmDialog')

const items = ref([])
const editingKey = ref(null)
const form = reactive({
  name: '',
  description: '',
  prompt: '',
  is_active: true,
})

const isEditing = computed(() => editingKey.value !== null)

function defaultPrompt() {
  return '将这张真实产品图优化为高质量商品图。严格保持产品主体、颜色、比例、结构、品牌标识、材质和视角不变，不添加不存在的文字、配件、Logo 或功能。只优化背景、清晰度、光影层次和整体高级感，输出 1:1 正方形图片。'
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
    const data = await api.listTemplates()
    items.value = data.items || []
  } catch (error) {
    showToast(error.message, 'error')
  }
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
      await api.updateTemplate(editingKey.value, payload)
      showToast('模板已保存。')
    } else {
      await api.createTemplate(payload)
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
    await api.updateTemplate(item.key, { is_active: !item.is_active })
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
        await api.deleteTemplate(item.key)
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
        <h1>风格模板</h1>
      </div>
      <button type="button" class="secondary-action" @click="resetForm">
        <Plus :size="16" aria-hidden="true" />
        <span>新增模板</span>
      </button>
    </header>

    <section class="settings-grid">
      <form class="settings-form" @submit.prevent="saveItem">
        <div class="section-heading">
          <h2>{{ isEditing ? '编辑模板' : '新增模板' }}</h2>
          <p>模板会出现在生成页中</p>
        </div>

        <label>
          <span>模板名称</span>
          <input v-model="form.name" type="text" autocomplete="off" placeholder="例如：ins 高级生活感" required />
        </label>
        <label>
          <span>简短说明</span>
          <input v-model="form.description" type="text" autocomplete="off" placeholder="用于选择模板时快速识别" />
        </label>
        <label>
          <span>风格提示词</span>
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
          <h2>模板列表</h2>
          <p>系统模板可编辑和停用，自定义模板可删除</p>
        </div>

        <article v-for="item in items" :key="item.key" class="key-card template-manage-card">
          <div>
            <div class="key-title">
              <h3>{{ item.name }}</h3>
              <span v-if="item.is_system" class="status-pill">系统</span>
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
              :disabled="item.is_system"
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
