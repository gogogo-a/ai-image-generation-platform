<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ImagePlus, X } from 'lucide-vue-next'

const props = defineProps({
  modelValue: {
    type: Array,
    default: () => [],
  },
  title: {
    type: String,
    required: true,
  },
  hint: {
    type: String,
    default: '',
  },
  multiple: {
    type: Boolean,
    default: true,
  },
})

const emit = defineEmits(['update:modelValue'])
const inputRef = ref(null)
const isDragging = ref(false)
const previews = ref([])
let previewVersion = 0

function fileId(file) {
  return `${file.name}-${file.size}-${file.lastModified}`
}

function revokePreviews(items = previews.value) {
  items.forEach((item) => {
    if (item.url) URL.revokeObjectURL(item.url)
  })
}

function canvasPreview(file) {
  return new Promise((resolve) => {
    const sourceUrl = URL.createObjectURL(file)
    const image = new Image()
    image.onload = () => {
      const maxSize = 420
      const ratio = Math.min(1, maxSize / Math.max(image.naturalWidth || 1, image.naturalHeight || 1))
      const canvas = document.createElement('canvas')
      canvas.width = Math.max(1, Math.round((image.naturalWidth || 1) * ratio))
      canvas.height = Math.max(1, Math.round((image.naturalHeight || 1) * ratio))
      const context = canvas.getContext('2d')
      context.drawImage(image, 0, 0, canvas.width, canvas.height)
      URL.revokeObjectURL(sourceUrl)
      canvas.toBlob((blob) => {
        resolve(URL.createObjectURL(blob || file))
      }, 'image/webp', 0.72)
    }
    image.onerror = () => {
      URL.revokeObjectURL(sourceUrl)
      resolve(URL.createObjectURL(file))
    }
    image.src = sourceUrl
  })
}

async function refreshPreviews() {
  const version = ++previewVersion
  const next = props.modelValue.map((file) => ({
    id: fileId(file),
    name: file.name,
    url: '',
  }))
  const urls = await Promise.all(props.modelValue.map((file) => canvasPreview(file)))
  if (version !== previewVersion) {
    urls.forEach((url) => URL.revokeObjectURL(url))
    return
  }
  const previous = previews.value
  previews.value = next.map((item, index) => ({ ...item, url: urls[index] }))
  await nextTick()
  revokePreviews(previous)
}

function extensionFromType(type) {
  if (type === 'image/jpeg') return 'jpg'
  if (type === 'image/webp') return 'webp'
  return 'png'
}

function normalizeClipboardFile(file, index) {
  if (file.name) return file
  const extension = extensionFromType(file.type)
  return new File([file], `pasted-image-${Date.now()}-${index + 1}.${extension}`, {
    type: file.type,
    lastModified: Date.now(),
  })
}

function validFiles(files) {
  return Array.from(files).filter((file) => ['image/jpeg', 'image/png', 'image/webp'].includes(file.type))
}

function addFiles(files) {
  const selected = validFiles(files)
  if (!selected.length) return
  const next = props.multiple ? [...props.modelValue, ...selected] : selected.slice(0, 1)
  emit('update:modelValue', next)
  if (inputRef.value) inputRef.value.value = ''
}

function removeFile(index) {
  const next = [...props.modelValue]
  next.splice(index, 1)
  emit('update:modelValue', next)
}

function handleDrop(event) {
  isDragging.value = false
  addFiles(event.dataTransfer.files)
}

function handlePaste(event) {
  const clipboard = event.clipboardData
  const files = Array.from(clipboard?.items || [])
    .filter((item) => item.kind === 'file' && item.type.startsWith('image/'))
    .map((item) => item.getAsFile())
    .filter(Boolean)
    .map((file, index) => normalizeClipboardFile(file, index))
  if (!files.length) {
    files.push(...Array.from(clipboard?.files || []).map((file, index) => normalizeClipboardFile(file, index)))
  }
  const imageFiles = validFiles(files)
  if (!imageFiles.length) return
  event.preventDefault()
  addFiles(imageFiles)
}

onMounted(() => {
  window.addEventListener('paste', handlePaste)
  refreshPreviews()
})

onBeforeUnmount(() => {
  window.removeEventListener('paste', handlePaste)
  previewVersion += 1
  revokePreviews()
})

watch(() => props.modelValue, refreshPreviews, { deep: true })
</script>

<template>
  <section class="upload-panel">
    <div class="section-heading">
      <h2>{{ title }}</h2>
      <p v-if="hint">{{ hint }}</p>
    </div>

    <button
      type="button"
      class="drop-zone"
      :class="{ dragging: isDragging }"
      @click="inputRef?.click()"
      @dragover.prevent="isDragging = true"
      @dragleave.prevent="isDragging = false"
      @drop.prevent="handleDrop"
    >
      <ImagePlus :size="30" aria-hidden="true" />
      <span>选择、拖入或粘贴图片</span>
      <small>JPG、PNG、WEBP，支持 Command+V / Ctrl+V</small>
    </button>

    <input
      ref="inputRef"
      class="visually-hidden"
      type="file"
      accept="image/jpeg,image/png,image/webp"
      :multiple="multiple"
      @change="addFiles($event.target.files)"
    />

    <div v-if="previews.length" class="upload-preview-grid">
      <article v-for="(item, index) in previews" :key="item.id" class="upload-preview">
        <img :src="item.url" :alt="item.name" />
        <button type="button" aria-label="移除图片" @click="removeFile(index)">
          <X :size="14" aria-hidden="true" />
        </button>
      </article>
    </div>
  </section>
</template>
