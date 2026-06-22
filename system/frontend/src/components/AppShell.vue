<script setup>
import { RouterLink } from 'vue-router'
import { BarChart3, Download, Image, KeyRound, Layers, LogOut, Menu, MessageSquareText, UserCircle, Users, UserPlus, WandSparkles, X } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import { api } from '../api/client'

const user = computed(() => JSON.parse(localStorage.getItem('auth_user') || 'null'))
const navOpen = ref(false)
const allowedNav = computed(() => new Set(user.value?.nav_items || []))
const navItems = computed(() => {
  const common = [
    { key: 'generate', to: '/generate', label: '图片生成', icon: Image },
    { key: 'batch-image', to: '/batch-image', label: '批量改图', icon: WandSparkles },
    { key: 'titles', to: '/titles', label: '标题生成', icon: MessageSquareText },
    { key: 'history', to: '/history', label: '作品记录', icon: Download },
    { key: 'templates', to: '/templates', label: '风格模板', icon: Layers },
    { key: 'api', to: '/settings', label: 'API 配置', icon: KeyRound },
    { key: 'profile', to: '/profile', label: '个人信息', icon: UserCircle },
  ]
  if (user.value?.role !== 'admin') return common.filter((item) => allowedNav.value.has(item.key))
  return [
    { key: 'dashboard', to: '/dashboard', label: '数据报表', icon: BarChart3 },
    ...common,
    { key: 'users', to: '/users', label: '用户管理', icon: Users },
    { key: 'invites', to: '/invites', label: '邀请管理', icon: UserPlus },
  ]
})

function closeNav() {
  navOpen.value = false
}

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
    <header class="mobile-topbar">
      <button type="button" class="mobile-menu-button" aria-label="打开导航" @click="navOpen = true">
        <Menu :size="20" aria-hidden="true" />
      </button>
      <div>
        <h1>产品图优化后台</h1>
        <p>{{ user?.role === 'admin' ? '管理端' : '用户端' }}</p>
      </div>
    </header>

    <button v-if="navOpen" type="button" class="mobile-nav-backdrop" aria-label="关闭导航" @click="closeNav"></button>

    <aside class="sidebar" :class="{ open: navOpen }">
      <div class="brand">
        <div class="brand-mark">P</div>
        <div>
          <h1>产品图优化后台</h1>
          <p>{{ user?.role === 'admin' ? '管理端' : '用户端' }}</p>
        </div>
        <button type="button" class="mobile-close-button" aria-label="关闭导航" @click="closeNav">
          <X :size="20" aria-hidden="true" />
        </button>
      </div>

      <nav class="nav-list" aria-label="后台导航">
        <RouterLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="nav-item"
          :class="{ active: item.to === '/history' && $route.path.startsWith('/history/') }"
          active-class="active"
          @click="closeNav"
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
