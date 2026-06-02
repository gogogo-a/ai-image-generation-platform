<script setup>
import { computed, onBeforeUnmount, onMounted, provide, reactive } from 'vue'
import { RouterView, useRoute } from 'vue-router'
import AppShell from './components/AppShell.vue'
import ModalDialog from './components/ModalDialog.vue'

const modal = reactive({
  open: false,
  title: '',
  message: '',
  confirmText: '确定',
  cancelText: '取消',
  onConfirm: null,
})
const toast = reactive({
  open: false,
  message: '',
  type: 'success',
  progress: 100,
  paused: false,
})
const route = useRoute()

const toastDuration = 3000
let toastTimer = null
let toastFrame = null
let toastStartedAt = 0
let toastRemaining = toastDuration

function showToast(message, type = 'success') {
  toast.message = message
  toast.type = type
  toast.open = true
  toast.paused = false
  startToastTimer(toastDuration)
}

function startToastTimer(duration) {
  clearTimeout(toastTimer)
  cancelAnimationFrame(toastFrame)
  toastRemaining = duration
  toastStartedAt = Date.now()
  toast.progress = Math.max(0, Math.min(100, (duration / toastDuration) * 100))
  toastTimer = setTimeout(closeToast, duration)
  toastFrame = requestAnimationFrame(() => {
    if (toast.open && !toast.paused) toast.progress = 0
  })
}

function closeToast() {
  clearTimeout(toastTimer)
  cancelAnimationFrame(toastFrame)
  toast.open = false
  toast.progress = 0
}

function pauseToast() {
  if (!toast.open || toast.paused) return
  toast.paused = true
  clearTimeout(toastTimer)
  cancelAnimationFrame(toastFrame)
  const elapsed = Date.now() - toastStartedAt
  toastRemaining = Math.max(0, toastRemaining - elapsed)
  toast.progress = Math.max(0, Math.min(100, (toastRemaining / toastDuration) * 100))
}

function resumeToast() {
  if (!toast.open || !toast.paused) return
  toast.paused = false
  startToastTimer(toastRemaining)
}

function confirmDialog(options) {
  modal.open = true
  modal.title = options.title
  modal.message = options.message
  modal.confirmText = options.confirmText || '确定'
  modal.cancelText = options.cancelText || '取消'
  modal.onConfirm = options.onConfirm
}

function closeModal() {
  modal.open = false
}

function handleConfirm() {
  const action = modal.onConfirm
  closeModal()
  if (action) action()
}

provide('showToast', showToast)
provide('confirmDialog', confirmDialog)

const toastProgressStyle = computed(() => ({
  width: `${toast.progress}%`,
  transitionDuration: toast.paused ? '0ms' : `${toastRemaining}ms`,
}))

onMounted(() => {
  document.title = '产品图优化后台'
})

onBeforeUnmount(() => {
  clearTimeout(toastTimer)
  cancelAnimationFrame(toastFrame)
})
</script>

<template>
  <RouterView v-if="route.meta.public" />
  <AppShell v-else>
    <RouterView />
  </AppShell>

  <div
    v-if="toast.open"
    class="toast"
    :class="toast.type"
    @mouseenter="pauseToast"
    @mouseleave="resumeToast"
  >
    <p>{{ toast.message }}</p>
    <div class="toast-progress">
      <span :style="toastProgressStyle"></span>
    </div>
  </div>

  <ModalDialog
    :open="modal.open"
    :title="modal.title"
    :message="modal.message"
    :confirm-text="modal.confirmText"
    :cancel-text="modal.cancelText"
    @close="closeModal"
    @confirm="handleConfirm"
  />
</template>
