<script setup>
import { computed, inject, onMounted, ref, watch } from 'vue'
import { LoaderCircle, WandSparkles } from 'lucide-vue-next'
import { api } from '../api/client'
import ImageUploader from '../components/ImageUploader.vue'

const showToast = inject('showToast')
const images = ref([])
const apiChannels = ref([])
const selectedChannelId = ref('')
const selectedModel = ref('')
const mode = ref('optimize')
const targetLanguage = ref('英文')
const customPrompt = ref('')
const quality = ref('auto')
const aspectRatio = ref('1:1')
const resolution = ref('1024')
const qualityOptions = ref([])
const aspectRatioOptions = ref([])
const resolutionOptions = ref([])
const loading = ref(false)

const selectedChannel = computed(() => (
  apiChannels.value.find((item) => String(item.id) === selectedChannelId.value) || null
))
const imageModelOptions = computed(() => {
  const channel = selectedChannel.value
  if (!channel) return []
  const models = (channel.models || []).filter((item) => item.type === 'image').map((item) => item.id)
  return models.length ? models : (channel.model ? [channel.model] : [])
})
const canSubmit = computed(() => images.value.length > 0 && selectedChannelId.value && selectedModel.value)

function syncSelectedModel() {
  if (!selectedChannel.value) {
    selectedModel.value = ''
    return
  }
  const saved = localStorage.getItem(`selected_image_model_${selectedChannelId.value}`) || ''
  const preferred = saved || selectedChannel.value.model || ''
  selectedModel.value = imageModelOptions.value.includes(preferred)
    ? preferred
    : imageModelOptions.value[0] || ''
}

async function loadConfig() {
  try {
    const [config, channels] = await Promise.all([api.getConfig(), api.listApiKeys()])
    apiChannels.value = channels.items || []
    qualityOptions.value = config.quality_options || []
    aspectRatioOptions.value = config.aspect_ratio_options || []
    resolutionOptions.value = config.resolution_options || []
    const savedChannel = localStorage.getItem('selected_api_channel')
    selectedChannelId.value = apiChannels.value.some((item) => String(item.id) === savedChannel)
      ? savedChannel
      : String(config.active_channel?.id || apiChannels.value[0]?.id || '')
    syncSelectedModel()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function submit() {
  if (!canSubmit.value) return
  if (!selectedModel.value) {
    showToast('请选择可用图片模型。', 'error')
    return
  }
  const form = new FormData()
  images.value.forEach((file) => form.append('images', file))
  form.append('mode', mode.value)
  form.append('target_language', targetLanguage.value)
  form.append('custom_prompt', customPrompt.value.trim())
  form.append('quality', quality.value)
  form.append('aspect_ratio', aspectRatio.value)
  form.append('resolution', resolution.value)
  form.append('channel_id', selectedChannelId.value)
  form.append('model', selectedModel.value)
  localStorage.setItem('selected_api_channel', selectedChannelId.value)
  localStorage.setItem(`selected_image_model_${selectedChannelId.value}`, selectedModel.value)
  loading.value = true
  try {
    await api.createBatchImage(form)
    showToast('批量任务已创建，可在作品记录查看进度。')
    images.value = []
  } catch (error) {
    showToast(error.message, 'error')
  } finally {
    loading.value = false
  }
}

watch(selectedChannelId, syncSelectedModel)

onMounted(loadConfig)
</script>

<template>
  <div class="page-stack">
    <header class="page-header">
      <div>
        <h1>批量改图</h1>
        <p>每张图片独立处理，按 API 并发数执行</p>
      </div>
    </header>

    <div class="generate-layout">
      <div class="left-column">
        <ImageUploader v-model="images" title="上传图片" hint="支持一次上传多张待处理图片" multiple />
        <section class="control-panel compact-panel">
          <div class="section-heading">
            <h2>处理要求</h2>
          </div>
          <textarea v-model="customPrompt" class="prompt-input" rows="4" placeholder="例如：保留商品主体，增强清晰度，背景更干净" />
        </section>
      </div>

      <div class="right-column">
        <section class="control-panel generate-settings-panel">
          <div class="section-heading">
            <h2>处理设置</h2>
          </div>

          <div class="generate-settings-grid">
            <label class="select-field wide-field">
              <span>使用密钥</span>
              <select v-model="selectedChannelId">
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
                <option v-for="item in imageModelOptions" :key="item" :value="item">{{ item }}</option>
              </select>
            </label>

            <label class="select-field">
              <span>处理类型</span>
              <select v-model="mode">
                <option value="optimize">图片优化</option>
                <option value="translate">图片翻译</option>
              </select>
            </label>

            <label class="select-field">
              <span>目标语言</span>
              <select v-model="targetLanguage" :disabled="mode !== 'translate'">
                <option value="英文">英文</option>
                <option value="中文">中文</option>
                <option value="日文">日文</option>
                <option value="德文">德文</option>
                <option value="法文">法文</option>
              </select>
            </label>

            <label class="select-field">
              <span>生成质量</span>
              <select v-model="quality">
                <option v-for="item in qualityOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
              </select>
            </label>

            <label class="select-field">
              <span>画幅比例</span>
              <select v-model="aspectRatio">
                <option v-for="item in aspectRatioOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
              </select>
            </label>

            <label class="select-field">
              <span>输出像素</span>
              <select v-model="resolution">
                <option v-for="item in resolutionOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
              </select>
            </label>
          </div>

          <button type="button" class="primary-action generate-submit" :disabled="loading || !canSubmit" @click="submit">
            <LoaderCircle v-if="loading" class="spin" :size="18" aria-hidden="true" />
            <WandSparkles v-else :size="18" aria-hidden="true" />
            <span>{{ loading ? '创建中' : '开始处理' }}</span>
          </button>
        </section>
      </div>
    </div>
  </div>
</template>
