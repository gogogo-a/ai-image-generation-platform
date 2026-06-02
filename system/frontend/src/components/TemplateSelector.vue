<script setup>
import { computed } from 'vue'

const props = defineProps({
  modelValue: {
    type: String,
    default: '',
  },
  templates: {
    type: Array,
    default: () => [],
  },
})

defineEmits(['update:modelValue'])

const optionalTemplates = computed(() => [
  {
    key: '',
    name: '不使用模板',
    description: '只按补充要求优化产品图',
  },
  ...props.templates,
])
</script>

<template>
  <section class="control-panel">
    <div class="section-heading">
      <h2>图片模板</h2>
      <p>选择生成后的整体风格</p>
    </div>

    <label class="select-field">
      <span>选择模板</span>
      <select :value="modelValue" @change="$emit('update:modelValue', $event.target.value)">
        <option v-for="item in optionalTemplates" :key="item.key" :value="item.key">
          {{ item.name }}
        </option>
      </select>
    </label>
  </section>
</template>
