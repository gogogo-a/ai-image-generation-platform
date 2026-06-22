<script setup>
import { computed, inject, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Eye, RefreshCw, RotateCcw, Square } from 'lucide-vue-next'
import { api, authenticatedAssetUrl } from '../api/client'
import { hasRuntime, runtimeListSummary, taskCardRuntimeSummary } from '../utils/taskRuntime'

const showToast = inject('showToast')
const router = useRouter()
const items = ref([])
const isLoading = ref(false)
const page = ref(1)
const total = ref(0)
const imageTotal = ref(0)
const taskType = ref('')
const keyword = ref('')
const selectedUserId = ref('')
const users = ref([])
const nowTick = ref(Date.now())
const notifiedFailures = new Set()
let hasLoadedOnce = false
let changeCursor = ''
const pageSize = 12
let timer = null
let clockTimer = null

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const pagedItems = computed(() => items.value)
const listRuntime = computed(() => runtimeListSummary(items.value))
const currentUser = computed(() => {
  try {
    return JSON.parse(localStorage.getItem('auth_user') || 'null')
  } catch {
    return null
  }
})
const isAdmin = computed(() => currentUser.value?.role === 'admin' || currentUser.value?.can_view_all)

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

function previewSource(image) {
  return authenticatedAssetUrl(image.thumbnail_url || image.preview_url)
}

function taskRuntime(item) {
  return taskCardRuntimeSummary(item)
}

function taskTitle(item) {
  return item.task_name || item.template_name
}

function hasActiveTasks() {
  return items.value.some((item) => ['queued', 'running', 'stopping'].includes(item.status))
}

function applyFilters() {
  page.value = 1
  loadItems()
}

async function loadUsers() {
  if (!isAdmin.value) return
  try {
    const data = await api.listUsers({ page: 1, page_size: 100 })
    users.value = data.items || []
  } catch (error) {
    showToast(error.message, 'error')
  }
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
    const data = await api.listTasksPage({
      page: page.value,
      page_size: pageSize,
      task_type: taskType.value,
      keyword: keyword.value.trim(),
      user_id: selectedUserId.value,
    })
    items.value = data.items || []
    total.value = data.total || items.value.length
    imageTotal.value = data.image_total || 0
    changeCursor = data.cursor || new Date().toISOString()
    notifyTaskFailures(items.value)
    if (page.value > totalPages.value) page.value = totalPages.value
  } catch (error) {
    if (!silent) showToast(error.message, 'error')
  } finally {
    isLoading.value = false
  }
}

function mergeTaskChanges(changedTasks = []) {
  if (!changedTasks.length) return
  const byId = new Map(changedTasks.map((item) => [item.id, item]))
  items.value = items.value.map((item) => {
    const changed = byId.get(item.id)
    if (!changed) return item
    return {
      ...item,
      ...changed,
      preview_images: item.preview_images || [],
      runtime: {
        ...(item.runtime || {}),
        ...(changed.runtime || {}),
      },
    }
  })
  notifyTaskFailures(items.value)
}

function mergeNewImages(newImages = []) {
  if (!newImages.length) return
  const grouped = new Map()
  for (const entry of newImages) {
    if (!entry.task_id || !entry.image) continue
    if (!grouped.has(entry.task_id)) grouped.set(entry.task_id, [])
    grouped.get(entry.task_id).push(entry.image)
  }
  if (!grouped.size) return
  items.value = items.value.map((item) => {
    const nextImages = grouped.get(item.id)
    if (!nextImages) return item
    const existing = item.preview_images || []
    const merged = [...nextImages, ...existing]
    const seen = new Set()
    return {
      ...item,
      preview_images: merged.filter((image) => {
        if (seen.has(image.id)) return false
        seen.add(image.id)
        return true
      }).slice(0, 4),
    }
  })
}

async function refreshChanges() {
  if (!changeCursor || !hasActiveTasks()) return
  try {
    const data = await api.listTaskChanges({
      cursor: changeCursor,
      page: page.value,
      page_size: pageSize,
      task_type: taskType.value,
      keyword: keyword.value.trim(),
      user_id: selectedUserId.value,
    })
    changeCursor = data.cursor || changeCursor
    mergeTaskChanges(data.tasks || [])
    mergeNewImages(data.new_images || [])
  } catch (error) {
    showToast(error.message, 'error')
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

async function updateVisibility(item, value) {
  const previous = item.admin_visible
  item.admin_visible = value
  try {
    const data = await api.updateTaskVisibility(item.id, { admin_visible: value })
    item.admin_visible = Boolean(data.task?.admin_visible)
    showToast(value ? '管理员已可查看。' : '已关闭管理员查看。')
  } catch (error) {
    item.admin_visible = previous
    showToast(error.message, 'error')
  }
}

onMounted(() => {
  loadUsers()
  loadItems()
  timer = setInterval(() => refreshChanges(), 3000)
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
      <button type="button" class="secondary-action" @click="loadItems(false)">
        <RefreshCw :class="{ spin: isLoading }" :size="16" aria-hidden="true" />
        <span>刷新</span>
      </button>
    </header>

    <div class="retention-banner">3天内高清图片会自动清理，请及时保存必要图片。</div>

    <section class="task-summary-bar">
      <span>{{ isAdmin && selectedUserId ? '当前用户' : '本用户' }}共生成 {{ imageTotal }} 张图片</span>
    </section>

    <section class="control-panel history-filter-panel">
      <label class="select-field history-search-field">
        <span>任务名称</span>
        <input v-model="keyword" type="search" autocomplete="off" placeholder="输入任务名称搜索" @keyup.enter="applyFilters" />
      </label>

      <label class="select-field compact-select">
        <span>任务类型</span>
        <select v-model="taskType" @change="applyFilters">
          <option value="">全部任务</option>
          <option value="image">图片生成</option>
          <option value="batch_image">批量改图</option>
        </select>
      </label>

      <label v-if="isAdmin" class="select-field compact-select">
        <span>用户</span>
        <select v-model="selectedUserId" @change="applyFilters">
          <option value="">全部用户</option>
          <option v-for="item in users" :key="item.id" :value="item.id">{{ item.email }}</option>
        </select>
      </label>

      <button type="button" class="secondary-action compact" @click="applyFilters">
        <span>搜索</span>
      </button>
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
              <h2>{{ taskTitle(item) }}</h2>
              <p>{{ item.owner_name ? `${item.owner_name} · ` : '' }}{{ item.template_name }} · {{ item.total_items }} 组输入 · 共 {{ item.total_images }} 张 · {{ item.aspect_ratio }} · {{ item.resolution }}px</p>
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
          <label v-if="!isAdmin" class="switch-row task-visibility-row">
            <input
              :checked="item.admin_visible"
              type="checkbox"
              @change="updateVisibility(item, $event.target.checked)"
            />
            <span>允许管理员查看</span>
          </label>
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
              <img :src="previewSource(image)" :alt="image.filename" loading="lazy" decoding="async" />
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
