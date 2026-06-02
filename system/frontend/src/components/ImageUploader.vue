<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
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

const previews = computed(() =>
  props.modelValue.map((file) => ({
    id: `${file.name}-${file.size}-${file.lastModified}`,
    name: file.name,
    url: URL.createObjectURL(file),
  })),
)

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
})

onBeforeUnmount(() => {
  window.removeEventListener('paste', handlePaste)
})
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
