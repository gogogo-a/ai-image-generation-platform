<script setup>
import { computed, inject, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Eye, RefreshCw, RotateCcw, Square } from 'lucide-vue-next'
import { api, assetUrl } from '../api/client'
import { hasRuntime, runtimeListSummary, taskCardRuntimeSummary } from '../utils/taskRuntime'

const showToast = inject('showToast')
const router = useRouter()
const items = ref([])
const isLoading = ref(false)
const page = ref(1)
const total = ref(0)
const taskType = ref('')
const nowTick = ref(Date.now())
const notifiedFailures = new Set()
let hasLoadedOnce = false
const pageSize = 12
let timer = null
let clockTimer = null

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const pagedItems = computed(() => items.value)
const listRuntime = computed(() => runtimeListSummary(items.value))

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
  if (item.status === 'queued') return `等待 ${elapsedText(item)}`
  if (['completed', 'partial', 'failed', 'stopped'].includes(item.status)) {
    return `用时 ${elapsedText(item)}`
  }
  return `进行 ${elapsedText(item)}`
}

function taskMessage(item) {
  if (!item.error_message) return ''
  return item.error_message
}

function previewImages(item) {
  return item.preview_images || []
}

function taskRuntime(item) {
  return taskCardRuntimeSummary(item)
}

function notifyTaskFailures(nextItems) {
  if (!hasLoadedOnce) {
    nextItems.forEach((item) => {
      if (item.error_message) notifiedFailures.add(`${item.id}:${item.error_message}`)
    })
    hasLoadedOnce = true
    return
  }
  for (const item of nextItems) {
    if (!['failed', 'partial'].includes(item.status) || !item.error_message) continue
    const key = `${item.id}:${item.error_message}`
    if (notifiedFailures.has(key)) continue
    notifiedFailures.add(key)
    showToast(item.error_message, 'error')
  }
}

function prevPage() {
  page.value = Math.max(1, page.value - 1)
  loadItems()
}

function nextPage() {
  page.value = Math.min(totalPages.value, page.value + 1)
  loadItems()
}

async function loadItems(silent = false) {
  if (!silent) isLoading.value = true
  try {
    const data = await api.listTasksPage({ page: page.value, page_size: pageSize, task_type: taskType.value })
    items.value = data.items || []
    total.value = data.total || items.value.length
    notifyTaskFailures(items.value)
    if (page.value > totalPages.value) page.value = totalPages.value
  } catch (error) {
    if (!silent) showToast(error.message, 'error')
  } finally {
    isLoading.value = false
  }
}

function openTask(id) {
  router.push({ name: 'task-detail', params: { id } })
}

async function stopTask(item) {
  try {
    await api.stopTask(item.id)
    showToast('已提交停止请求。')
    await loadItems(true)
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function retryTask(item) {
  try {
    await api.retryTask(item.id)
    showToast('已继续生成剩余图片。')
    await loadItems(true)
  } catch (error) {
    showToast(error.message, 'error')
  }
}

onMounted(() => {
  loadItems()
  timer = setInterval(() => loadItems(true), 3000)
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
        <h1>任务列表</h1>
      </div>
      <button type="button" class="secondary-action" @click="loadItems">
        <RefreshCw :class="{ spin: isLoading }" :size="16" aria-hidden="true" />
        <span>刷新</span>
      </button>
    </header>

    <section class="control-panel">
      <label class="select-field compact-select">
        <span>任务类型</span>
        <select v-model="taskType" @change="page = 1; loadItems()">
          <option value="">全部任务</option>
          <option value="image">图片生成</option>
          <option value="batch_image">批量改图</option>
        </select>
      </label>
    </section>
    <section v-if="listRuntime.visible" class="runtime-panel list-runtime">
      <div class="runtime-tags">
        <span v-for="part in listRuntime.parts" :key="part">{{ part }}</span>
      </div>
      <p v-if="listRuntime.currentText">{{ listRuntime.currentText }}</p>
    </section>

    <div v-if="items.length">
      <section class="history-grid">
        <article v-for="item in pagedItems" :key="item.id" class="history-card task-card">
          <div class="history-main">
            <div>
              <h2>{{ item.template_name }}</h2>
              <p>{{ item.owner_name ? `${item.owner_name} · ` : '' }}{{ item.total_items }} 组输入 · 共 {{ item.total_images }} 张 · {{ item.aspect_ratio }} · {{ item.resolution }}px</p>
            </div>
            <span class="status-pill" :class="statusClass(item.status)">
              {{ statusText(item.status) }}
            </span>
          </div>

          <div class="progress-track">
            <div class="progress-fill" :style="{ width: `${item.progress}%` }"></div>
          </div>
          <p class="task-meta">
            已完成 {{ item.completed_images }} / {{ item.total_images }} 张 · {{ elapsedLabel(item) }}
          </p>
          <div v-if="hasRuntime(item) && (taskRuntime(item).parts.length || taskRuntime(item).currentText)" class="runtime-panel compact-runtime">
            <div class="runtime-tags">
              <span v-for="part in taskRuntime(item).parts" :key="part">{{ part }}</span>
            </div>
            <p v-if="taskRuntime(item).currentText">{{ taskRuntime(item).currentText }}</p>
          </div>

          <div class="task-preview-strip">
            <button
              v-for="image in previewImages(item)"
              :key="image.id"
              type="button"
              class="task-preview-thumb"
              @click="openTask(item.id)"
            >
              <img :src="assetUrl(image.preview_url)" :alt="image.filename" />
            </button>
            <button
              v-if="!previewImages(item).length"
              type="button"
              class="task-preview-empty"
              @click="openTask(item.id)"
            >
              暂无预览
            </button>
          </div>

          <div class="task-actions">
            <button type="button" class="secondary-action compact" @click="openTask(item.id)">
              <Eye :size="15" aria-hidden="true" />
              <span>详情</span>
            </button>
            <button
              type="button"
              class="secondary-action compact"
              :disabled="!['queued', 'running', 'stopping'].includes(item.status)"
              @click="stopTask(item)"
            >
              <Square :size="14" aria-hidden="true" />
              <span>停止</span>
            </button>
            <button type="button" class="secondary-action compact" @click="retryTask(item)">
              <RotateCcw :size="15" aria-hidden="true" />
              <span>重试</span>
            </button>
          </div>
        </article>
      </section>

    </div>

    <div v-if="total > pageSize" class="pager-row wide">
      <button type="button" class="pager-button" :disabled="page === 1" @click="prevPage">
        上一页
      </button>
      <span>第 {{ page }} 页 / 共 {{ totalPages }} 页</span>
      <button type="button" class="pager-button" :disabled="page === totalPages" @click="nextPage">
        下一页
      </button>
    </div>

    <div v-if="!items.length" class="empty-state">
      还没有任务
    </div>
  </div>
</template>
