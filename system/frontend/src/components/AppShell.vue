<script setup>
import { RouterLink } from 'vue-router'
import { BarChart3, Download, Image, KeyRound, Layers, LogOut, MessageSquareText, UserCircle, Users, UserPlus, WandSparkles } from 'lucide-vue-next'
import { computed } from 'vue'
import { api } from '../api/client'

const user = computed(() => JSON.parse(localStorage.getItem('auth_user') || 'null'))
const navItems = computed(() => {
  const common = [
    { to: '/generate', label: '图片生成', icon: Image },
    { to: '/batch-image', label: '批量改图', icon: WandSparkles },
    { to: '/titles', label: '标题生成', icon: MessageSquareText },
    { to: '/history', label: '作品记录', icon: Download },
    { to: '/templates', label: '风格模板', icon: Layers },
    { to: '/settings', label: 'API 配置', icon: KeyRound },
    { to: '/profile', label: '个人信息', icon: UserCircle },
  ]
  if (user.value?.role !== 'admin') return common
  return [
    { to: '/dashboard', label: '数据报表', icon: BarChart3 },
    ...common,
    { to: '/users', label: '用户管理', icon: Users },
    { to: '/invites', label: '邀请管理', icon: UserPlus },
  ]
})

async function logout() {
  try {
    await api.logout()
  } catch {}
  localStorage.removeItem('auth_token')
  localStorage.removeItem('auth_user')
  location.href = '/login'
}
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-mark">P</div>
        <div>
          <h1>产品图优化后台</h1>
          <p>{{ user?.role === 'admin' ? '管理端' : '用户端' }}</p>
        </div>
      </div>

      <nav class="nav-list" aria-label="后台导航">
        <RouterLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="nav-item"
          :class="{ active: item.to === '/history' && $route.path.startsWith('/history/') }"
          active-class="active"
        >
          <component :is="item.icon" :size="18" aria-hidden="true" />
          <span>{{ item.label }}</span>
        </RouterLink>
      </nav>

      <button type="button" class="nav-item logout-button" @click="logout">
        <LogOut :size="18" aria-hidden="true" />
        <span>退出登录</span>
      </button>
    </aside>

    <main class="main-panel">
      <slot />
    </main>
  </div>
</template>
