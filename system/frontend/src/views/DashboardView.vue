<script setup>
import * as echarts from 'echarts'
import { inject, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api } from '../api/client'

const showToast = inject('showToast')
const days = ref(30)
const users = ref([])
const selectedUser = ref('')
const selectedTaskType = ref('')
const data = ref(null)
const trendRef = ref(null)
const typeRef = ref(null)
const userRef = ref(null)
const apiRef = ref(null)
let charts = []

function disposeCharts() {
  charts.forEach((chart) => chart.dispose())
  charts = []
}

function formatDuration(seconds) {
  if (seconds === null || seconds === undefined) return '暂无数据'
  const value = Math.max(0, Math.round(Number(seconds) || 0))
  if (value < 60) return `${value} 秒`
  const minutes = Math.floor(value / 60)
  const rest = value % 60
  return rest ? `${minutes} 分 ${rest} 秒` : `${minutes} 分`
}

function taskTypeLabel(value) {
  const labels = {
    image: '图片生成',
    batch_image: '批量生图',
  }
  return labels[value] || value || '全部生图'
}

function draw() {
  if (!data.value) return
  disposeCharts()
  const trend = echarts.init(trendRef.value)
  trend.setOption({
    tooltip: {},
    xAxis: { type: 'category', data: data.value.trend.map((item) => item.day) },
    yAxis: { type: 'value' },
    series: [{ type: 'line', smooth: true, data: data.value.trend.map((item) => item.total), areaStyle: {} }],
  })
  const typeChart = echarts.init(typeRef.value)
  typeChart.setOption({
    tooltip: { trigger: 'item' },
    series: [{ type: 'pie', radius: ['45%', '70%'], data: data.value.task_types.map((item) => ({ name: taskTypeLabel(item.task_type), value: item.total })) }],
  })
  const userChart = echarts.init(userRef.value)
  userChart.setOption({
    tooltip: {},
    xAxis: { type: 'value' },
    yAxis: { type: 'category', data: data.value.user_rank.map((item) => item.username) },
    series: [{ type: 'bar', data: data.value.user_rank.map((item) => item.total) }],
  })
  const apiChart = echarts.init(apiRef.value)
  apiChart.setOption({
    tooltip: {},
    xAxis: { type: 'category', data: data.value.api_usage.map((item) => item.name) },
    yAxis: { type: 'value' },
    series: [{ type: 'bar', data: data.value.api_usage.map((item) => item.total) }],
  })
  charts = [trend, typeChart, userChart, apiChart]
}

async function load() {
  try {
    const [report, userData] = await Promise.all([
      api.getReports({ days: days.value, user_id: selectedUser.value, task_type: selectedTaskType.value }),
      api.listUsers({ page: 1, page_size: 100 }),
    ])
    data.value = report
    users.value = userData.items || []
    await nextTick()
    draw()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

watch([days, selectedUser, selectedTaskType], load)
onMounted(load)
onBeforeUnmount(disposeCharts)
</script>

<template>
  <div class="page-stack">
    <header class="page-header">
      <div>
        <h1>数据报表</h1>
      </div>
      <div class="filter-row">
        <label class="select-field compact-select">
          <span>时间范围</span>
          <select v-model="days">
            <option :value="7">近 7 天</option>
            <option :value="30">近 30 天</option>
            <option :value="90">近 90 天</option>
          </select>
        </label>
        <label class="select-field compact-select">
          <span>用户</span>
          <select v-model="selectedUser">
            <option value="">全部用户</option>
            <option v-for="item in users" :key="item.id" :value="item.id">{{ item.username }}</option>
          </select>
        </label>
        <label class="select-field compact-select">
          <span>任务类型</span>
          <select v-model="selectedTaskType">
            <option value="">全部生图</option>
            <option value="image">图片生成</option>
            <option value="batch_image">批量生图</option>
          </select>
        </label>
      </div>
    </header>

    <section v-if="data" class="metric-grid">
      <article class="metric-card"><span>任务总数</span><strong>{{ data.summary.total }}</strong></article>
      <article class="metric-card"><span>已完成</span><strong>{{ data.summary.completed }}</strong></article>
      <article class="metric-card"><span>未完成</span><strong>{{ data.summary.failed }}</strong></article>
      <article class="metric-card"><span>生成图片</span><strong>{{ data.summary.completed_images }}</strong></article>
      <article class="metric-card"><span>单图平均用时</span><strong>{{ formatDuration(data.summary.avg_image_seconds) }}</strong></article>
      <article class="metric-card"><span>统计样本数</span><strong>{{ data.summary.duration_item_count }}</strong></article>
    </section>

    <section class="report-grid">
      <article class="report-card"><h2>任务趋势</h2><div ref="trendRef" class="chart-box"></div></article>
      <article class="report-card"><h2>类型占比</h2><div ref="typeRef" class="chart-box"></div></article>
      <article class="report-card"><h2>用户排行</h2><div ref="userRef" class="chart-box"></div></article>
      <article class="report-card"><h2>API 使用</h2><div ref="apiRef" class="chart-box"></div></article>
      <article class="report-card duration-card">
        <h2>账号平均用时</h2>
        <div v-if="data?.duration_by_user?.length" class="duration-table">
          <div class="duration-row duration-head">
            <span>账号</span>
            <span>平均用时</span>
            <span>统计数量</span>
          </div>
          <div v-for="item in data.duration_by_user" :key="item.user_id || item.username" class="duration-row">
            <span>{{ item.username }}</span>
            <strong>{{ formatDuration(item.avg_image_seconds) }}</strong>
            <span>{{ item.item_count }}</span>
          </div>
        </div>
        <div v-else class="report-empty">暂无数据</div>
      </article>
    </section>
  </div>
</template>
