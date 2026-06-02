import { createRouter, createWebHistory } from 'vue-router'
import GenerateView from '../views/GenerateView.vue'
import HistoryView from '../views/HistoryView.vue'
import TaskDetailView from '../views/TaskDetailView.vue'
import TemplateManageView from '../views/TemplateManageView.vue'
import ApiConfigView from '../views/ApiConfigView.vue'
import LoginView from '../views/LoginView.vue'
import RegisterView from '../views/RegisterView.vue'
import DashboardView from '../views/DashboardView.vue'
import UserManageView from '../views/UserManageView.vue'
import InviteManageView from '../views/InviteManageView.vue'
import BatchImageView from '../views/BatchImageView.vue'
import TitleWorkbenchView from '../views/TitleWorkbenchView.vue'
import ProfileView from '../views/ProfileView.vue'
import { api } from '../api/client'

export const routes = [
  {
    path: '/',
    redirect: '/generate',
  },
  {
    path: '/login',
    name: 'login',
    component: LoginView,
    meta: { public: true },
  },
  {
    path: '/register',
    name: 'register',
    component: RegisterView,
    meta: { public: true },
  },
  {
    path: '/dashboard',
    name: 'dashboard',
    component: DashboardView,
    meta: { admin: true },
  },
  {
    path: '/generate',
    name: 'generate',
    component: GenerateView,
  },
  {
    path: '/batch-image',
    name: 'batch-image',
    component: BatchImageView,
  },
  {
    path: '/titles',
    name: 'titles',
    component: TitleWorkbenchView,
  },
  {
    path: '/history',
    name: 'history',
    component: HistoryView,
  },
  {
    path: '/history/:id',
    name: 'task-detail',
    component: TaskDetailView,
  },
  {
    path: '/templates',
    name: 'templates',
    component: TemplateManageView,
  },
  {
    path: '/profile',
    name: 'profile',
    component: ProfileView,
  },
  {
    path: '/settings',
    name: 'api',
    component: ApiConfigView,
  },
  {
    path: '/users',
    name: 'users',
    component: UserManageView,
    meta: { admin: true },
  },
  {
    path: '/invites',
    name: 'invites',
    component: InviteManageView,
    meta: { admin: true },
  },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
})

function cachedUser() {
  try {
    return JSON.parse(localStorage.getItem('auth_user') || 'null')
  } catch {
    localStorage.removeItem('auth_user')
    return null
  }
}

router.beforeEach(async (to) => {
  if (to.meta.public) return true
  const token = localStorage.getItem('auth_token')
  if (!token) return { name: 'login', query: { redirect: to.fullPath } }
  let user = cachedUser()
  try {
    const data = await api.me()
    user = data.user
    localStorage.setItem('auth_user', JSON.stringify(user))
  } catch {
    localStorage.removeItem('auth_token')
    localStorage.removeItem('auth_user')
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (!user) return { name: 'login', query: { redirect: to.fullPath } }
  if (to.meta.admin && user.role !== 'admin') return { name: 'generate' }
  return true
})
