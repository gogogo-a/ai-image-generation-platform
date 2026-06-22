<script setup>
import { computed, inject, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, Download, Eye, RefreshCw, RotateCcw, Square, X } from 'lucide-vue-next'
import { api, authenticatedAssetUrl, comparisonDownloadUrl, taskImagesDownloadUrl } from '../api/client'
import {
  hasRuntime,
  runItemMeta,
  runItemStatusClass,
  runItemStatusText,
  runtimeSummary,
} from '../utils/taskRuntime'

const route = useRoute()
const router = useRouter()
const showToast = inject('showToast')

const task = ref(null)
const isLoading = ref(false)
const nowTick = ref(Date.now())
const previewImage = ref(null)
const selectedImageIds = ref([])
const selectedPreviewInputIndexes = ref([])
let timer = null
let clockTimer = null

const currentUser = computed(() => {
  try {
    return JSON.parse(localStorage.getItem('auth_user') || 'null')
  } catch {
    return null
  }
})
const canEditVisibility = computed(() => task.value && currentUser.value?.id === task.value.user_id)
const canStop = computed(() => task.value && ['queued', 'running', 'stopping'].includes(task.value.status))
const allImages = computed(() => {
  if (!task.value) return []
  return task.value.generations.flatMap((item) => item.images)
})
const allImageIds = computed(() => allImages.value.map((item) => item.id))
const hasImages = computed(() => allImages.value.length > 0)
const isAllSelected = computed(() => hasImages.value && selectedImageIds.value.length === allImageIds.value.length)
const selectedDownloadUrl = computed(() => {
  if (!task.value || !selectedImageIds.value.length) return ''
  return taskImagesDownloadUrl(task.value.id, selectedImageIds.value)
})

function statusText(status) {
  const map = {
    queued: '排队中',
    running: '生成中',
    stopping: '停止中',
    stopped: '已停止',
    completed: '已完成',
    partial: '部分完成',
    failed: '未完成',
  }
  return map[status] || '处理中'
}

function statusClass(status) {
  return {
    ready: status === 'completed',
    failed: ['failed', 'partial', 'stopped'].includes(status),
  }
}

function qualityText(value) {
  const map = {
    auto: '自动',
    low: '快速',
    medium: '标准',
    high: '高清',
  }
  return map[value] || '自动'
}

function parseTime(value) {
  if (!value) return null
  const time = new Date(value).getTime()
  return Number.isNaN(time) ? null : time
}

function elapsedText(item) {
  if (!item) return '0s'
  const start = parseTime(item.started_at || item.created_at)
  if (!start) return '0s'
  const isFinished = ['completed', 'partial', 'failed', 'stopped'].includes(item.status)
  const end = isFinished ? parseTime(item.completed_at) || nowTick.value : nowTick.value
  const totalSeconds = Math.max(0, Math.floor((end - start) / 1000))
  if (isFinished && totalSeconds === 0) return '少于1s'
  if (totalSeconds < 60) return `${totalSeconds}s`
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  if (minutes < 60) return `${minutes}分${seconds}s`
  const hours = Math.floor(minutes / 60)
  const restMinutes = minutes % 60
  return `${hours}小时${restMinutes}分`
}

function elapsedLabel(item) {
  if (!item) return ''
  if (item.status === 'queued') return `等待 ${elapsedText(item)}`
  if (['completed', 'partial', 'failed', 'stopped'].includes(item.status)) {
    return `用时 ${elapsedText(item)}`
  }
  return `进行 ${elapsedText(item)}`
}

function durationText(startValue, endValue) {
  const start = parseTime(startValue)
  const end = parseTime(endValue)
  if (!start || !end) return ''
  const totalSeconds = Math.max(0, Math.floor((end - start) / 1000))
  if (totalSeconds === 0) return '少于1s'
  if (totalSeconds < 60) return `${totalSeconds}s`
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  if (minutes < 60) return `${minutes}分${seconds}s`
  const hours = Math.floor(minutes / 60)
  const restMinutes = minutes % 60
  return `${hours}小时${restMinutes}分`
}

function imageDurationText(generation, image, imageIndex) {
  const runItem = generation?.runtime_items?.[imageIndex]
  const duration = durationText(runItem?.started_at, runItem?.completed_at || image?.created_at)
  return duration ? `生成耗时 ${duration}` : '生成耗时 暂无'
}

function imageRunMeta(generation, imageIndex) {
  const runItem = generation?.runtime_items?.[imageIndex]
  if (!runItem) return ''
  const parts = []
  if (runItem.retry_count > 0) parts.push(`重试 ${runItem.retry_count} 次`)
  if (runItem.attempt_count > 1) parts.push(`第 ${runItem.attempt_count} 次成功`)
  return parts.join(' · ')
}

function generatedPreviewSource(image) {
  return authenticatedAssetUrl(image.thumbnail_url || image.preview_url)
}

async function loadTask(silent = false) {
  if (!silent) isLoading.value = true
  try {
    const data = await api.getTask(route.params.id)
    task.value = data.task
    selectedImageIds.value = selectedImageIds.value.filter((id) => allImageIds.value.includes(id))
  } catch (error) {
    if (!silent) showToast(error.message, 'error')
  } finally {
    isLoading.value = false
  }
}

async function stopTask() {
  if (!task.value) return
  try {
    await api.stopTask(task.value.id)
    showToast('已提交停止请求。')
    await loadTask(true)
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function retryTask() {
  if (!task.value) return
  try {
    await api.retryTask(task.value.id)
    showToast('已继续生成剩余图片。')
    await loadTask(true)
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function updateVisibility(value) {
  if (!task.value) return
  const previous = task.value.admin_visible
  task.value.admin_visible = value
  try {
    const data = await api.updateTaskVisibility(task.value.id, { admin_visible: value })
    const existingGenerations = task.value.generations || []
    task.value = {
      ...task.value,
      ...(data.task || {}),
      generations: data.task?.generations || existingGenerations,
    }
    showToast(value ? '管理员已可查看。' : '已关闭管理员查看。')
  } catch (error) {
    task.value.admin_visible = previous
    showToast(error.message, 'error')
  }
}

function openPreview(generation, image) {
  const inputs = inputPreviews(generation).map((url, index) => ({
    index,
    previewUrl: authenticatedAssetUrl(inputThumbnailUrl(generation, index)),
    originalUrl: url,
  }))
  previewImage.value = {
    imageId: image.id,
    title: generation.product_original_name,
    previewUrl: authenticatedAssetUrl(image.preview_url),
    downloadUrl: authenticatedAssetUrl(image.download_url),
    filename: image.filename,
    degraded: Boolean(image.is_degraded),
    inputs,
  }
  selectedPreviewInputIndexes.value = inputs.length ? [0] : []
}

function openInputPreview(generation, url, index) {
  previewImage.value = {
    imageId: '',
    title: generation.product_original_name,
    previewUrl: authenticatedAssetUrl(url),
    downloadUrl: '',
    filename: `输入图片 ${index + 1}`,
    inputs: [],
  }
  selectedPreviewInputIndexes.value = []
}

function inputPreviews(generation) {
  const urls = generation.input_preview_urls?.length
    ? generation.input_preview_urls
    : [generation.product_preview_url]
  return urls
}

function inputThumbnailUrl(generation, index) {
  return generation.input_thumbnail_urls?.[index] || inputPreviews(generation)[index]
}

function taskRuntime(item) {
  return runtimeSummary(item)
}

function closePreview() {
  previewImage.value = null
  selectedPreviewInputIndexes.value = []
}

function togglePreviewInput(index) {
  if (selectedPreviewInputIndexes.value.includes(index)) {
    selectedPreviewInputIndexes.value = selectedPreviewInputIndexes.value.filter((item) => item !== index)
  } else {
    selectedPreviewInputIndexes.value = [...selectedPreviewInputIndexes.value, index].sort((a, b) => a - b)
  }
}

function previewComparisonUrl() {
  if (!previewImage.value?.imageId) return ''
  return comparisonDownloadUrl(previewImage.value.imageId, selectedPreviewInputIndexes.value)
}

function toggleImage(id) {
  if (selectedImageIds.value.includes(id)) {
    selectedImageIds.value = selectedImageIds.value.filter((item) => item !== id)
  } else {
    selectedImageIds.value = [...selectedImageIds.value, id]
  }
}

function toggleAllImages() {
  selectedImageIds.value = isAllSelected.value ? [] : [...allImageIds.value]
}

function downloadAll() {
  if (!task.value || !hasImages.value) return
  window.location.href = taskImagesDownloadUrl(task.value.id)
}

function showSelectTip() {
  if (!selectedImageIds.value.length) showToast('请先选择要下载的图片。', 'error')
}

onMounted(() => {
  loadTask()
  timer = setInterval(() => loadTask(true), 3000)
  clockTimer = setInterval(() => {
    nowTick.value = Date.now()
  }, 1000)
})

onBeforeUnmount(() => {
  clearInterval(timer)
  clearInterval(clockTimer)
})
</script>

<template>
  <div class="page-stack">
    <header class="page-header">
      <div>
        <h1>任务详情</h1>
      </div>
      <div class="task-actions">
        <button type="button" class="secondary-action" @click="router.push('/history')">
          <ArrowLeft :size="16" aria-hidden="true" />
          <span>返回</span>
        </button>
        <button type="button" class="secondary-action" @click="loadTask">
          <RefreshCw :class="{ spin: isLoading }" :size="16" aria-hidden="true" />
          <span>刷新</span>
        </button>
        <button type="button" class="secondary-action compact" :disabled="!hasImages" @click="toggleAllImages">
          <span>{{ isAllSelected ? '取消全选' : '全选图片' }}</span>
        </button>
        <button type="button" class="secondary-action compact" :disabled="!hasImages" @click="downloadAll">
          <Download :size="15" aria-hidden="true" />
          <span>下载全部</span>
        </button>
        <a
          v-if="selectedImageIds.length"
          class="secondary-action compact"
          :href="selectedDownloadUrl"
          download
        >
          <Download :size="15" aria-hidden="true" />
          <span>下载选中 {{ selectedImageIds.length }}</span>
        </a>
        <button v-else type="button" class="secondary-action compact" :disabled="!hasImages" @click="showSelectTip">
          <Download :size="15" aria-hidden="true" />
          <span>下载选中</span>
        </button>
      </div>
    </header>

    <section v-if="task" class="task-summary-panel">
      <div>
        <h2>{{ task.task_name || task.template_name }}</h2>
        <p>
          {{ task.template_name }} · {{ task.total_items }} 组输入 · 共 {{ task.total_images }} 张 ·
          {{ qualityText(task.quality) }} · {{ task.aspect_ratio }} · {{ task.resolution }}px · {{ elapsedLabel(task) }}
        </p>
      </div>
      <span class="status-pill" :class="statusClass(task.status)">
        {{ statusText(task.status) }}
      </span>
      <div class="progress-track summary-progress">
        <div class="progress-fill" :style="{ width: `${task.progress}%` }"></div>
      </div>
      <p class="task-meta">已完成 {{ task.completed_images }} / {{ task.total_images }} 张</p>
      <label v-if="canEditVisibility" class="switch-row task-visibility-row">
        <input
          :checked="task.admin_visible"
          type="checkbox"
          @change="updateVisibility($event.target.checked)"
        />
        <span>允许管理员查看</span>
      </label>
      <div v-if="hasRuntime(task)" class="runtime-panel summary-runtime">
        <div class="runtime-tags">
          <span v-for="part in taskRuntime(task).parts" :key="part">{{ part }}</span>
        </div>
        <p v-if="taskRuntime(task).currentText">{{ taskRuntime(task).currentText }}</p>
      </div>
      <div v-if="task.error_message" class="task-error-box">
        <div class="compare-title">失败原因</div>
        <p>{{ task.error_message }}</p>
      </div>
      <div class="task-actions">
        <button type="button" class="secondary-action compact" :disabled="!canStop" @click="stopTask">
          <Square :size="14" aria-hidden="true" />
          <span>停止</span>
        </button>
        <button type="button" class="secondary-action compact" @click="retryTask">
          <RotateCcw :size="15" aria-hidden="true" />
          <span>重试</span>
        </button>
      </div>
      <div class="task-prompt-box">
        <div class="compare-title">本次生成要求</div>
        <p>{{ task.prompt }}</p>
      </div>
    </section>

    <section v-if="task" class="detail-grid">
      <article v-for="item in task.generations" :key="item.id" class="detail-card">
        <div class="history-main">
          <div>
            <h2>{{ item.product_original_name }}</h2>
            <p>{{ item.requested_count }} 张 · {{ qualityText(item.quality) }} · {{ item.aspect_ratio }} · {{ item.resolution }}px · {{ statusText(item.status) }}</p>
          </div>
        </div>
        <div v-if="item.error_message" class="task-error-box inline-error">
          <div class="compare-title">失败原因</div>
          <p>{{ item.error_message }}</p>
        </div>
        <div v-if="item.runtime_items?.length" class="runtime-item-list">
          <div v-for="runItem in item.runtime_items" :key="runItem.id" class="runtime-item-row">
            <div>
              <strong>{{ runItem.label }}</strong>
              <p v-if="runItemMeta(runItem)">{{ runItemMeta(runItem) }}</p>
            </div>
            <span class="runtime-status" :class="runItemStatusClass(runItem.status)">
              {{ runItemStatusText(runItem.status) }}
            </span>
          </div>
        </div>

        <div class="compare-grid">
          <div class="compare-block">
            <div class="compare-title">输入图片</div>
            <div class="input-image-grid">
              <button
                v-for="(url, index) in inputPreviews(item)"
                :key="url"
                type="button"
                class="compare-frame"
                @click="openInputPreview(item, url, index)"
              >
                <img :src="authenticatedAssetUrl(inputThumbnailUrl(item, index))" :alt="`${item.product_original_name}-${index + 1}`" />
                <span>
                  <Eye :size="14" aria-hidden="true" />
                  预览
                </span>
              </button>
            </div>
          </div>

          <div class="compare-block">
            <div class="compare-title">生成图</div>
            <div v-if="item.images.length" class="generated-grid">
              <button
                v-for="(image, imageIndex) in item.images"
                :key="image.id"
                type="button"
                class="generated-thumb"
                :class="{ selected: selectedImageIds.includes(image.id) }"
                @click="openPreview(item, image)"
              >
                <img :src="generatedPreviewSource(image)" :alt="image.filename" />
                <label class="image-select" @click.stop>
                  <input
                    type="checkbox"
                    :checked="selectedImageIds.includes(image.id)"
                    @change="toggleImage(image.id)"
                  />
                  <span>选择</span>
                </label>
                <span class="generated-preview-action">
                  <Eye :size="14" aria-hidden="true" />
                  预览
                </span>
                <span class="generated-image-meta">
                  <span>{{ imageDurationText(item, image, imageIndex) }}</span>
                  <span v-if="imageRunMeta(item, imageIndex)">{{ imageRunMeta(item, imageIndex) }}</span>
                </span>
              </button>
            </div>
            <div v-else class="empty-state compact-empty">暂无图片</div>
          </div>
        </div>
      </article>
    </section>

    <div v-if="!task && !isLoading" class="empty-state">
      任务不存在
    </div>

    <div v-if="previewImage" class="image-preview-backdrop" role="presentation" @click.self="closePreview">
      <section class="image-preview-modal" role="dialog" aria-modal="true" :aria-label="previewImage.title">
        <div class="image-preview-header">
          <div>
            <h2>{{ previewImage.title }}</h2>
            <p>{{ previewImage.filename }}</p>
          </div>
          <button type="button" class="icon-button" aria-label="关闭预览" @click="closePreview">
            <X :size="18" aria-hidden="true" />
          </button>
        </div>
        <div class="image-preview-frame">
          <img :src="previewImage.previewUrl" :alt="previewImage.filename" />
        </div>
        <p v-if="previewImage.degraded" class="image-retention-note">高清图已清理，当前使用缩略图。</p>
        <div v-if="previewImage.inputs?.length" class="comparison-input-panel">
          <div class="compare-title">输入图选择</div>
          <div class="comparison-input-list">
            <button
              v-for="item in previewImage.inputs"
              :key="item.index"
              type="button"
              class="comparison-input-option"
              :class="{ selected: selectedPreviewInputIndexes.includes(item.index) }"
              @click="togglePreviewInput(item.index)"
            >
              <img :src="item.previewUrl" :alt="`输入图片 ${item.index + 1}`" />
              <span>{{ selectedPreviewInputIndexes.includes(item.index) ? '已选择' : '选择' }}</span>
            </button>
          </div>
        </div>
        <div v-if="previewImage.downloadUrl" class="preview-download-actions">
          <a class="download-button" :href="previewImage.downloadUrl" download>
            <Download :size="16" aria-hidden="true" />
            <span>下载原图</span>
          </a>
          <a class="download-button" :href="previewComparisonUrl()" download>
            <Download :size="16" aria-hidden="true" />
            <span>下载对比图</span>
          </a>
        </div>
      </section>
    </div>
  </div>
</template>
