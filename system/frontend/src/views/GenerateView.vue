<script setup>
import { computed, inject, onMounted, ref, watch } from 'vue'
import { LoaderCircle, Sparkles } from 'lucide-vue-next'
import { api } from '../api/client'
import ImageUploader from '../components/ImageUploader.vue'

const showToast = inject('showToast')
const CHANNEL_KEY = 'selected_generate_api_channel'
const LEGACY_CHANNEL_KEY = 'selected_api_channel'
const LEGACY_MODEL_PREFIX = 'selected_image_model_'

const productImages = ref([])
const templates = ref([])
const apiChannels = ref([])
const selectedChannelId = ref('')
const selectedModel = ref('')
const selectedTemplate = ref('')
const count = ref(1)
const quality = ref('auto')
const aspectRatio = ref('1:1')
const resolution = ref('1024')
const taskName = ref('')
const customPrompt = ref('')
const adminVisible = ref(false)
const qualityOptions = ref([
  { value: 'auto', label: '自动' },
  { value: 'low', label: '快速' },
  { value: 'medium', label: '标准' },
  { value: 'high', label: '高清' },
])
const isLoading = ref(false)
const configLoaded = ref(false)
const activeChannel = ref(null)
const aspectRatioOptions = ref([])
const resolutionOptions = ref([])

const selectedChannel = computed(() => (
  apiChannels.value.find((item) => String(item.id) === selectedChannelId.value) || null
))
const imageModelOptions = computed(() => {
  const channel = selectedChannel.value
  if (!channel) return []
  const models = (channel.models || []).filter((item) => item.type === 'image').map((item) => item.id)
  return models.length ? models : (channel.model ? [channel.model] : [])
})
const canGenerate = computed(() => productImages.value.length > 0 && selectedChannelId.value && selectedModel.value)

function modelKey(channelId) {
  return `selected_generate_image_model_${channelId}`
}

function savedModel(channelId) {
  return localStorage.getItem(modelKey(channelId)) || localStorage.getItem(`${LEGACY_MODEL_PREFIX}${channelId}`) || ''
}

function chooseChannel(activeId) {
  const available = new Set(apiChannels.value.map((item) => String(item.id)))
  return [
    localStorage.getItem(CHANNEL_KEY),
    localStorage.getItem(LEGACY_CHANNEL_KEY),
    activeId,
    apiChannels.value[0]?.id,
  ]
    .map((value) => String(value || ''))
    .find((value) => value && available.has(value)) || ''
}

function syncSelectedModel() {
  if (!selectedChannel.value) {
    selectedModel.value = ''
    return
  }
  const preferred = savedModel(selectedChannelId.value) || selectedChannel.value.model || ''
  selectedModel.value = imageModelOptions.value.includes(preferred)
    ? preferred
    : imageModelOptions.value[0] || ''
}

function persistSelection() {
  if (selectedChannelId.value) localStorage.setItem(CHANNEL_KEY, selectedChannelId.value)
  if (selectedChannelId.value && selectedModel.value) {
    localStorage.setItem(modelKey(selectedChannelId.value), selectedModel.value)
  }
}

async function loadConfig() {
  try {
    const [data, channelData] = await Promise.all([api.getConfig(), api.listApiKeys()])
    templates.value = data.templates || []
    qualityOptions.value = data.quality_options || qualityOptions.value
    aspectRatioOptions.value = data.aspect_ratio_options || []
    resolutionOptions.value = data.resolution_options || []
    activeChannel.value = data.active_channel
    apiChannels.value = channelData.items || []
    selectedChannelId.value = chooseChannel(data.active_channel?.id)
    syncSelectedModel()
    configLoaded.value = true
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function startGenerate() {
  if (!selectedChannelId.value) {
    showToast('请先完成 API 配置。', 'error')
    return
  }
  if (!productImages.value.length) {
    showToast('请先上传产品图片。', 'error')
    return
  }
  if (!selectedModel.value) {
    showToast('请选择可用图片模型。', 'error')
    return
  }
  const formData = new FormData()
  productImages.value.forEach((file) => formData.append('product_images', file))
  formData.append('task_name', taskName.value.trim())
  formData.append('template_key', selectedTemplate.value)
  formData.append('count', String(Math.max(1, Math.min(100, Number(count.value) || 1))))
  formData.append('quality', quality.value)
  formData.append('aspect_ratio', aspectRatio.value)
  formData.append('resolution', resolution.value)
  formData.append('custom_prompt', customPrompt.value.trim())
  formData.append('channel_id', selectedChannelId.value)
  formData.append('model', selectedModel.value)
  formData.append('admin_visible', adminVisible.value ? 'true' : 'false')
  persistSelection()

  isLoading.value = true
  try {
    await api.createGeneration(formData)
    showToast('任务已创建，可在作品记录中查看进度。')
    productImages.value = []
    taskName.value = ''
    adminVisible.value = false
  } catch (error) {
    showToast(error.message, 'error')
  } finally {
    isLoading.value = false
  }
}

watch(selectedChannelId, () => {
  syncSelectedModel()
  if (configLoaded.value) persistSelection()
})

watch(selectedModel, () => {
  if (configLoaded.value) persistSelection()
})

onMounted(loadConfig)
</script>

<template>
  <div class="page-stack">
    <header class="page-header">
      <div>
        <h1>产品图优化生成</h1>
      </div>
      <div class="status-pill" :class="{ ready: activeChannel }">
        {{ selectedChannelId ? 'API 已配置' : '待配置 API' }}
      </div>
    </header>

    <div class="generate-layout">
      <div class="left-column">
        <ImageUploader
          v-model="productImages"
          title="上传图片"
          hint="多张图片会作为同一组输入一起生成"
          multiple
        />

        <section class="control-panel compact-panel">
          <div class="section-heading">
            <h2>补充要求</h2>
          </div>
          <textarea
            v-model="customPrompt"
            class="prompt-input"
            rows="4"
            placeholder="例如：背景偏冷白、阴影更柔和、产品边缘更清晰"
          />
        </section>
      </div>

      <div class="right-column">
        <section class="control-panel generate-settings-panel">
          <div class="section-heading">
            <h2>生成设置</h2>
          </div>

          <div class="generate-settings-grid">
            <label class="select-field wide-field">
              <span>任务名称</span>
              <input v-model="taskName" type="text" maxlength="80" autocomplete="off" placeholder="不填将自动生成" />
            </label>

            <label class="select-field wide-field">
              <span>使用密钥</span>
              <select v-model="selectedChannelId" :disabled="!apiChannels.length">
                <option value="" disabled>请选择密钥</option>
                <option v-for="item in apiChannels" :key="item.id" :value="String(item.id)">
                  {{ item.name }} · {{ item.masked_key }}
                </option>
              </select>
            </label>

            <label class="select-field wide-field">
              <span>图片模型</span>
              <select v-model="selectedModel" :disabled="!imageModelOptions.length">
                <option v-if="!imageModelOptions.length" value="">暂无图片模型</option>
                <option v-for="item in imageModelOptions" :key="item" :value="item">
                  {{ item }}
                </option>
              </select>
            </label>

            <label class="select-field wide-field">
              <span>图片模板</span>
              <select v-model="selectedTemplate">
                <option value="">不使用模板</option>
                <option v-for="item in templates" :key="item.key" :value="item.key">
                  {{ item.name }}
                </option>
              </select>
            </label>

            <label class="quantity-field">
              <span>生成数量</span>
              <input v-model.number="count" type="number" min="1" max="100" />
            </label>

            <label class="select-field">
              <span>生成质量</span>
              <select v-model="quality">
                <option v-for="item in qualityOptions" :key="item.value" :value="item.value">
                  {{ item.label }}
                </option>
              </select>
            </label>

            <label class="select-field">
              <span>画幅比例</span>
              <select v-model="aspectRatio">
                <option v-for="item in aspectRatioOptions" :key="item.value" :value="item.value">
                  {{ item.label }}
                </option>
              </select>
            </label>

            <label class="select-field">
              <span>输出像素</span>
              <select v-model="resolution">
                <option v-for="item in resolutionOptions" :key="item.value" :value="item.value">
                  {{ item.label }}
                </option>
              </select>
            </label>

            <label class="switch-row wide-field">
              <input v-model="adminVisible" type="checkbox" />
              <span>允许管理员查看</span>
            </label>
          </div>

          <button type="button" class="primary-action generate-submit" :disabled="isLoading || !canGenerate" @click="startGenerate">
            <LoaderCircle v-if="isLoading" class="spin" :size="18" aria-hidden="true" />
            <Sparkles v-else :size="18" aria-hidden="true" />
            <span>{{ isLoading ? '正在生成' : '开始生成' }}</span>
          </button>
        </section>
      </div>
    </div>
  </div>
</template>
