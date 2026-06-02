<script setup>
import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import { Bot, ChevronDown, KeyRound, Layers, MessageSquareText, Pencil, Plus, Send, Trash2 } from 'lucide-vue-next'
import { computed, inject, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { api, streamTitleMessage } from '../api/client'

const showToast = inject('showToast')
const confirmDialog = inject('confirmDialog')
const md = new MarkdownIt({ breaks: true, linkify: true })

const DRAFT_KEY = 'title_chat_settings'
const CHANNEL_KEY = 'selected_title_api_channel'
const MODEL_KEY = 'selected_title_text_model'
const MODE_KEY = 'selected_title_thinking_mode'
const TEMPLATE_KEY = 'selected_title_template'

const conversations = ref([])
const messages = ref([])
const channels = ref([])
const titleTemplates = ref([])
const activeId = ref('')
const messageInput = ref('')
const streaming = ref(false)
const editingId = ref('')
const editingTitle = ref('')
const messageListRef = ref(null)
const expandedReasoning = ref({})
const channelId = ref('')
const selectedTemplate = ref('')
const baseLoaded = ref(false)

const modeOptions = [
  { value: 'instant', label: 'Instant' },
  { value: 'thinking', label: 'Thinking' },
]

const draft = reactive({
  text_model: 'gpt-5.5',
  thinking_mode: 'instant',
})

const renderedMessages = computed(() => messages.value.map((item) => ({
  ...item,
  reasoningHtml: DOMPurify.sanitize(md.render(item.reasoning || '')),
  html: DOMPurify.sanitize(md.render(item.content || '')),
})))

const activeConversation = computed(() => conversations.value.find((item) => item.id === activeId.value))
const selectedChannel = computed(() => (
  channels.value.find((item) => String(item.id) === channelId.value) || null
))
const textModelOptions = computed(() => {
  const channel = selectedChannel.value
  if (!channel) return []
  const models = (channel.models || []).filter((item) => item.type === 'text').map((item) => item.id)
  return models.length ? models : (channel.text_model ? [channel.text_model] : [])
})
const canSend = computed(() => Boolean(channelId.value && draft.text_model && textModelOptions.value.length))
const activeTitleTemplates = computed(() => titleTemplates.value.filter((item) => item.is_active))

function clean(value) {
  return String(value || '').trim()
}

function restoreDraft() {
  try {
    const saved = JSON.parse(localStorage.getItem(DRAFT_KEY) || '{}')
    const savedModel = localStorage.getItem(MODEL_KEY) || saved.text_model || 'gpt-5.5'
    const savedMode = localStorage.getItem(MODE_KEY) || saved.thinking_mode || 'instant'
    draft.text_model = savedModel
    draft.thinking_mode = modeOptions.some((item) => item.value === savedMode) ? savedMode : 'instant'
    selectedTemplate.value = localStorage.getItem(TEMPLATE_KEY) || saved.template_key || ''
  } catch {
    draft.text_model = 'gpt-5.5'
    draft.thinking_mode = 'instant'
    selectedTemplate.value = ''
  }
}

function syncTextModel() {
  if (!selectedChannel.value) {
    draft.text_model = ''
    return
  }
  const savedModel = localStorage.getItem(MODEL_KEY) || ''
  const preferred = savedModel || selectedChannel.value.text_model || ''
  draft.text_model = textModelOptions.value.includes(preferred)
    ? preferred
    : textModelOptions.value[0] || ''
}

function chooseChannel(activeId) {
  const available = new Set(channels.value.map((item) => String(item.id)))
  return [
    channelId.value,
    localStorage.getItem(CHANNEL_KEY),
    activeId,
    channels.value[0]?.id,
  ]
    .map((value) => String(value || ''))
    .find((value) => value && available.has(value)) || ''
}

function persistTitleSelection() {
  if (channelId.value) localStorage.setItem(CHANNEL_KEY, channelId.value)
  localStorage.setItem(DRAFT_KEY, JSON.stringify(draft))
  localStorage.setItem(MODEL_KEY, draft.text_model || '')
  localStorage.setItem(MODE_KEY, draft.thinking_mode || 'instant')
  localStorage.setItem(TEMPLATE_KEY, selectedTemplate.value || '')
}

function conversationTitle(text = '') {
  const base = clean(text).split('\n')[0] || '新建标题'
  return base.length > 28 ? `${base.slice(0, 28)}...` : base
}

function messageCount(item) {
  return item.id === activeId.value ? messages.value.length : Number(item.message_count || 0)
}

function updateConversationCount(id, count) {
  conversations.value = conversations.value.map((item) => (
    item.id === id ? { ...item, message_count: count } : item
  ))
}

function toggleReasoning(id) {
  expandedReasoning.value = {
    ...expandedReasoning.value,
    [id]: !expandedReasoning.value[id],
  }
}

async function scrollToBottom() {
  await nextTick()
  const el = messageListRef.value
  if (el) el.scrollTop = el.scrollHeight
}

async function loadBase() {
  try {
    const [conversationData, channelData, templateData] = await Promise.all([
      api.listTitleConversations(),
      api.listApiKeys(),
      api.listTitleTemplates(),
    ])
    conversations.value = conversationData.items || []
    channels.value = channelData.items || []
    titleTemplates.value = templateData.items || []
    if (selectedTemplate.value && !titleTemplates.value.some((item) => item.key === selectedTemplate.value && item.is_active)) {
      selectedTemplate.value = ''
    }
    const activeChannel = channels.value.find((item) => item.is_active)
    channelId.value = chooseChannel(activeChannel?.id)
    syncTextModel()
    baseLoaded.value = true
    if (!activeId.value && conversations.value[0]) await openConversation(conversations.value[0].id)
  } catch (error) {
    showToast(error.message, 'error')
  }
}

async function createConversation(title = '新建标题') {
  try {
    const data = await api.createTitleConversation({ title })
    conversations.value = [{ ...data.item, message_count: data.item.message_count || 0 }, ...conversations.value]
    activeId.value = data.item.id
    messages.value = []
    await scrollToBottom()
    return data.item.id
  } catch (error) {
    showToast(error.message, 'error')
    return ''
  }
}

async function openConversation(id) {
  try {
    activeId.value = id
    const data = await api.getTitleConversation(id)
    messages.value = data.messages || []
    updateConversationCount(id, messages.value.length)
    await scrollToBottom()
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function renameConversation(item) {
  editingId.value = item.id
  editingTitle.value = item.title
}

async function saveRename(item) {
  const title = clean(editingTitle.value)
  if (!title) return
  try {
    const data = await api.renameTitleConversation(item.id, { title })
    item.title = data.item.title
    editingId.value = ''
  } catch (error) {
    showToast(error.message, 'error')
  }
}

function deleteConversation(item) {
  confirmDialog({
    title: '删除对话',
    message: `确定删除“${item.title}”吗？`,
    confirmText: '删除',
    onConfirm: async () => {
      try {
        await api.deleteTitleConversation(item.id)
        conversations.value = conversations.value.filter((next) => next.id !== item.id)
        if (activeId.value === item.id) {
          activeId.value = ''
          messages.value = []
          if (conversations.value[0]) await openConversation(conversations.value[0].id)
        }
        showToast('对话已删除。')
      } catch (error) {
        showToast(error.message, 'error')
      }
    },
  })
}

async function send() {
  const content = clean(messageInput.value)
  if (!channelId.value) {
    showToast('请先选择可用密钥。', 'error')
    return
  }
  if (!draft.text_model) {
    showToast('请选择可用文本模型。', 'error')
    return
  }
  if (!content) {
    showToast('请输入要发送的内容。', 'error')
    return
  }

  const conversationId = activeId.value || await createConversation(conversationTitle(content))
  if (!conversationId) return

  persistTitleSelection()
  messageInput.value = ''
  messages.value.push({ id: `local-${Date.now()}`, role: 'user', content })
  const assistant = { id: `stream-${Date.now()}`, role: 'assistant', content: '', reasoning: '' }
  messages.value.push(assistant)
  updateConversationCount(conversationId, messages.value.length)
  const assistantIndex = messages.value.length - 1
  streaming.value = true
  await scrollToBottom()

  try {
    await streamTitleMessage(conversationId, {
      content,
      template_key: selectedTemplate.value || null,
      text_model: draft.text_model,
      thinking_mode: draft.thinking_mode,
      channel_id: Number(channelId.value),
    }, async (data) => {
      if (data.reasoning_delta || data.delta) {
        const current = messages.value[assistantIndex]
        if (current) {
          messages.value[assistantIndex] = {
            ...current,
            reasoning: `${current.reasoning || ''}${data.reasoning_delta || ''}`,
            content: `${current.content || ''}${data.delta || ''}`,
          }
        }
        await scrollToBottom()
      }
    })
    updateConversationCount(conversationId, messages.value.length)
    await loadBase()
    await openConversation(conversationId)
  } catch (error) {
    showToast(error.message, 'error')
  } finally {
    streaming.value = false
  }
}

function handleComposerKeydown(event) {
  if (event.key !== 'Enter' || event.shiftKey) return
  event.preventDefault()
  if (!streaming.value) send()
}

watch(draft, () => {
  if (baseLoaded.value) persistTitleSelection()
}, { deep: true })

watch(channelId, (value) => {
  syncTextModel()
  if (value && baseLoaded.value) persistTitleSelection()
})

watch(selectedTemplate, () => {
  if (baseLoaded.value) persistTitleSelection()
})

onMounted(async () => {
  restoreDraft()
  await loadBase()
})
</script>

<template>
  <div class="title-chat-shell">
    <aside class="title-chat-sidebar">
      <div class="title-chat-brand">
        <div class="title-chat-mark">
          <MessageSquareText :size="22" aria-hidden="true" />
        </div>
        <div>
          <h1>标题生成</h1>
          <p>AI CHAT</p>
        </div>
      </div>

      <button type="button" class="title-chat-new" @click="createConversation()">
        <Plus :size="18" aria-hidden="true" />
        <span>新建对话</span>
      </button>

      <div class="title-chat-list">
        <article
          v-for="item in conversations"
          :key="item.id"
          class="title-chat-item"
          :class="{ active: item.id === activeId }"
        >
          <input
            v-if="editingId === item.id"
            v-model="editingTitle"
            class="conversation-rename"
            @keyup.enter.stop="saveRename(item)"
            @blur="saveRename(item)"
          />
          <button v-else type="button" class="title-chat-open" @click="openConversation(item.id)">
            <strong>{{ item.title }}</strong>
            <span>{{ messageCount(item) }} 条消息</span>
          </button>
          <div class="title-chat-actions">
            <button type="button" aria-label="重命名" @click="renameConversation(item)">
              <Pencil :size="15" aria-hidden="true" />
            </button>
            <button type="button" aria-label="删除" @click="deleteConversation(item)">
              <Trash2 :size="15" aria-hidden="true" />
            </button>
          </div>
        </article>

        <div v-if="!conversations.length" class="title-chat-empty-side">
          暂无对话
        </div>
      </div>
    </aside>

    <section class="title-chat-main">
      <header class="title-chat-topbar">
        <div class="title-chat-settings">
          <label>
            <KeyRound :size="17" aria-hidden="true" />
            <select v-model="channelId">
              <option value="">选择 API</option>
              <option v-for="item in channels" :key="item.id" :value="String(item.id)">
                {{ item.name }} · {{ item.masked_key }}
              </option>
            </select>
          </label>
          <label class="title-chat-model-field">
            <Bot :size="17" aria-hidden="true" />
            <select v-model="draft.text_model" :disabled="!textModelOptions.length">
              <option v-if="!textModelOptions.length" value="">暂无文本模型</option>
              <option v-for="item in textModelOptions" :key="item" :value="item">{{ item }}</option>
            </select>
          </label>
          <label class="title-chat-model-field">
            <Layers :size="17" aria-hidden="true" />
            <select v-model="selectedTemplate">
              <option value="">不使用模板</option>
              <option v-for="item in activeTitleTemplates" :key="item.key" :value="item.key">
                {{ item.name }}
              </option>
            </select>
          </label>
          <div class="title-mode-toggle" role="group" aria-label="响应模式">
            <button
              v-for="item in modeOptions"
              :key="item.value"
              type="button"
              :class="{ active: draft.thinking_mode === item.value }"
              @click="draft.thinking_mode = item.value"
            >
              {{ item.label }}
            </button>
          </div>
        </div>
      </header>

      <div ref="messageListRef" class="title-chat-messages">
        <div v-if="!messages.length" class="title-chat-welcome">
          <div class="title-chat-welcome-icon">
            <MessageSquareText :size="34" aria-hidden="true" />
          </div>
          <h2>开始对话</h2>
          <p>输入商品信息、关键词或标题要求，系统会在当前对话中持续记住上下文。</p>
        </div>

        <article v-for="item in renderedMessages" :key="item.id" class="title-chat-message" :class="item.role">
          <div class="title-chat-role">{{ item.role === 'user' ? '我' : '标题助手' }}</div>
          <div v-if="item.role === 'assistant' && item.reasoning" class="title-reasoning">
            <button type="button" class="title-reasoning-toggle" @click="toggleReasoning(item.id)">
              <ChevronDown :size="14" aria-hidden="true" :class="{ open: expandedReasoning[item.id] }" />
              <span>{{ expandedReasoning[item.id] ? '收起思考' : '查看思考' }}</span>
            </button>
            <div
              v-if="expandedReasoning[item.id]"
              class="title-reasoning-body"
              v-html="item.reasoningHtml"
            ></div>
          </div>
          <div class="markdown-body" v-html="item.html"></div>
        </article>
      </div>

      <form class="title-chat-composer" @submit.prevent="send">
        <textarea
          v-model="messageInput"
          rows="1"
          placeholder="输入消息，Enter 发送，Shift + Enter 换行"
          @keydown="handleComposerKeydown"
        />
        <button type="submit" class="title-chat-send" :disabled="streaming || !canSend">
          <Send :size="18" aria-hidden="true" />
          <span>{{ streaming ? '生成中' : '发送' }}</span>
        </button>
      </form>
    </section>
  </div>
</template>
