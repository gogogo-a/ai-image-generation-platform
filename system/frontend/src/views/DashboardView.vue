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
const chartPalette = ['#5cc8ff', '#7dd3a8', '#f6c85f', '#ef8f8f', '#9f8cff', '#f59fb6']
const axisColor = '#9ca3af'
const splitLineColor = 'rgba(255, 255, 255, 0.08)'
const tooltipStyle = {
  backgroundColor: 'rgba(17, 17, 20, 0.96)',
  borderColor: 'rgba(255, 255, 255, 0.12)',
  textStyle: { color: '#f8fafc' },
}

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

function trendRows() {
  return data.value?.image_trend?.length ? data.value.image_trend : []
}

function chartGrid(left = 44) {
  return { left, right: 18, top: 20, bottom: 34, containLabel: true }
}

function valueAxis() {
  return {
    type: 'value',
    axisLabel: { color: axisColor },
    splitLine: { lineStyle: { color: splitLineColor } },
  }
}

function categoryAxis(dataRows, extra = {}) {
  return {
    type: 'category',
    data: dataRows,
    axisLabel: { color: axisColor, interval: 0, overflow: 'truncate', width: 92 },
    axisLine: { lineStyle: { color: splitLineColor } },
    axisTick: { show: false },
    ...extra,
  }
}

function draw() {
  if (!data.value) return
  disposeCharts()
  const imageTrend = trendRows()
  const trend = echarts.init(trendRef.value)
  trend.setOption({
    color: chartPalette,
    tooltip: { trigger: 'axis', ...tooltipStyle },
    grid: chartGrid(),
    xAxis: categoryAxis(imageTrend.map((item) => item.day), {
      axisLabel: { color: axisColor, interval: 'auto' },
    }),
    yAxis: valueAxis(),
    series: [{
      name: '图片数',
      type: 'line',
      smooth: true,
      data: imageTrend.map((item) => item.images),
      symbolSize: 7,
      lineStyle: { width: 3, color: chartPalette[0] },
      itemStyle: { color: chartPalette[0] },
      areaStyle: { color: 'rgba(92, 200, 255, 0.14)' },
    }],
  })
  const typeChart = echarts.init(typeRef.value)
  typeChart.setOption({
    color: chartPalette,
    tooltip: { trigger: 'item', ...tooltipStyle },
    legend: { bottom: 0, textStyle: { color: axisColor } },
    series: [{
      type: 'pie',
      radius: ['48%', '70%'],
      center: ['50%', '44%'],
      label: { color: '#d1d5db' },
      labelLine: { lineStyle: { color: 'rgba(255, 255, 255, 0.24)' } },
      itemStyle: { borderColor: '#111114', borderWidth: 3 },
      data: data.value.task_types.map((item) => ({ name: taskTypeLabel(item.task_type), value: item.total })),
    }],
  })
  const userChart = echarts.init(userRef.value)
  userChart.setOption({
    color: chartPalette,
    tooltip: { trigger: 'axis', ...tooltipStyle },
    grid: chartGrid(72),
    xAxis: valueAxis(),
    yAxis: categoryAxis(data.value.user_image_rank.map((item) => item.email)),
    series: [{
      name: '图片数',
      type: 'bar',
      barWidth: 14,
      data: data.value.user_image_rank.map((item, index) => ({
        value: item.images,
        itemStyle: { color: chartPalette[index % chartPalette.length], borderRadius: [0, 6, 6, 0] },
      })),
    }],
  })
  const apiChart = echarts.init(apiRef.value)
  apiChart.setOption({
    color: chartPalette,
    tooltip: { trigger: 'axis', ...tooltipStyle },
    grid: chartGrid(),
    xAxis: categoryAxis(data.value.api_usage.map((item) => item.name)),
    yAxis: valueAxis(),
    series: [{
      name: '任务数',
      type: 'bar',
      barWidth: 18,
      data: data.value.api_usage.map((item, index) => ({
        value: item.total,
        itemStyle: { color: chartPalette[(index + 2) % chartPalette.length], borderRadius: [6, 6, 0, 0] },
      })),
    }],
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
            <option v-for="item in users" :key="item.id" :value="item.id">{{ item.email }}</option>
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
      <article class="metric-card"><span>实际生成图片</span><strong>{{ data.summary.generated_images }}</strong></article>
      <article class="metric-card"><span>单图平均用时</span><strong>{{ formatDuration(data.summary.avg_image_seconds) }}</strong></article>
      <article class="metric-card"><span>统计样本数</span><strong>{{ data.summary.duration_item_count }}</strong></article>
    </section>

    <section class="report-grid">
      <article class="report-card"><h2>图片趋势</h2><div ref="trendRef" class="chart-box"></div></article>
      <article class="report-card"><h2>类型占比</h2><div ref="typeRef" class="chart-box"></div></article>
      <article class="report-card"><h2>用户图片排行</h2><div ref="userRef" class="chart-box"></div></article>
      <article class="report-card"><h2>API 使用</h2><div ref="apiRef" class="chart-box"></div></article>
    </section>
  </div>
</template>
