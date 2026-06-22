<script setup>
import { Download } from 'lucide-vue-next'
import { authenticatedAssetUrl } from '../api/client'

defineProps({
  items: {
    type: Array,
    default: () => [],
  },
})
</script>

<template>
  <section class="result-section">
    <div class="section-heading">
      <h2>生成结果</h2>
      <p>可直接预览和下载</p>
    </div>

    <div v-if="items.length" class="result-grid">
      <article v-for="item in items" :key="item.id" class="result-card">
        <div class="image-frame">
          <img :src="authenticatedAssetUrl(item.preview_url)" :alt="item.filename" />
        </div>
        <a class="download-button" :href="authenticatedAssetUrl(item.download_url)" download>
          <Download :size="16" aria-hidden="true" />
          <span>下载图片</span>
        </a>
      </article>
    </div>

    <div v-else class="empty-state">
      生成后的图片会显示在这里
    </div>
  </section>
</template>
