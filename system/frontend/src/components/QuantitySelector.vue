<script setup>
import { computed } from 'vue'

const props = defineProps({
  modelValue: {
    type: Number,
    default: 1,
  },
  options: {
    type: Array,
    default: () => [1, 4, 8],
  },
})

const emit = defineEmits(['update:modelValue'])

const customValue = computed({
  get() {
    return props.modelValue
  },
  set(value) {
    const parsed = Number(value)
    if (!Number.isFinite(parsed)) return
    emit('update:modelValue', Math.max(1, Math.min(100, Math.floor(parsed))))
  },
})
</script>

<template>
  <section class="control-panel">
    <div class="section-heading">
      <h2>生成数量</h2>
      <p>每张产品图生成的数量</p>
    </div>

    <label class="select-field">
      <span>常用数量</span>
      <select :value="options.includes(modelValue) ? modelValue : ''" @change="$emit('update:modelValue', Number($event.target.value))">
        <option value="" disabled>自定义数量</option>
        <option v-for="option in options" :key="option" :value="option">
          {{ option }} 张
        </option>
      </select>
    </label>

    <label class="quantity-custom">
      <span>自定义数量</span>
      <input v-model.number="customValue" type="number" min="1" max="100" />
    </label>
  </section>
</template>
