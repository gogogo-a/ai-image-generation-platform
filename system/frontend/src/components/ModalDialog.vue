<script setup>
defineProps({
  open: Boolean,
  title: {
    type: String,
    default: '',
  },
  message: {
    type: String,
    default: '',
  },
  confirmText: {
    type: String,
    default: '确定',
  },
  cancelText: {
    type: String,
    default: '取消',
  },
})

defineEmits(['close', 'confirm'])
</script>

<template>
  <div v-if="open" class="modal-backdrop" role="presentation">
    <section class="modal-card" role="dialog" aria-modal="true" :aria-label="title">
      <h2>{{ title }}</h2>
      <p>{{ message }}</p>
      <div class="modal-actions">
        <button type="button" class="ghost-button" @click="$emit('close')">
          {{ cancelText }}
        </button>
        <button type="button" class="danger-button" @click="$emit('confirm')">
          {{ confirmText }}
        </button>
      </div>
    </section>
  </div>
</template>

