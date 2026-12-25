<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api } from './api'
import { confirmAction, notify, promptAction } from './ui'
import LoginView from './components/LoginView.vue'
import SessionForm from './components/SessionForm.vue'
import SessionList from './components/SessionList.vue'
import ChatPanel from './components/ChatPanel.vue'
import ReportDrawer from './components/ReportDrawer.vue'
import LlmSettingsModal from './components/LlmSettingsModal.vue'
import DialogHost from './components/DialogHost.vue'
import ToastHost from './components/ToastHost.vue'

const authReady = ref(false)
const user = ref(null)
const health = ref(null)
const presets = ref(null)
const sessions = ref([])
const sessionQuery = ref('')
const sessionPage = ref(1)
const sessionTotal = ref(0)
const SESSION_PAGE_SIZE = 20
const detail = ref(null)
const draft = ref('')
const busy = ref('')
const streaming = ref(null)
const showReport = ref(false)
const showLlmSettings = ref(false)
const llmConfig = ref(null)
const llmBusy = ref(false)
const sidebarOpen = ref(false)

function showError(message) {
  notify(message || '操作失败，请稍后重试', 'error', 5000)
}

const currentSession = computed(() => detail.value?.session || null)
const report = computed(() => detail.value?.report || null)
const status = computed(() => currentSession.value?.status || '')

const progressPercent = computed(() => {
  if (!detail.value || !currentSession.value) return 0
  if (status.value === 'finished') return 100
  const { current, total } = detail.value.progress
  return Math.min(100, Math.round((current / Math.max(1, total)) * 100))
})

const BUSY_TEXT = {
  create: '面试官正在准备开场…',
  answer: '面试官正在评估你的回答…',
  hint: '正在生成答题提示…',
  skip: '正在切换题目…',
  finish: '正在生成复盘报告…',
  loading: '加载中…',
}
const busyText = computed(() => BUSY_TEXT[busy.value] || '处理中…')

const modeText = computed(() => {
  if (!health.value) return '连接后端中…'
  if (health.value.mode === 'mock') return 'Mock 演示模式，无需 Key'
  if (health.value.source === 'runtime') return `我的 Key：${health.value.model}`
  if (health.value.source === 'request') return `请求级 Key：${health.value.model}`
  return `已接入 ${health.value.model}`
})

async function refreshSessions() {
  try {
    const data = await api.listSessions({
      limit: SESSION_PAGE_SIZE,
      offset: (sessionPage.value - 1) * SESSION_PAGE_SIZE,
      q: sessionQuery.value,
    })
    sessions.value = data.sessions
    sessionTotal.value = data.total
  } catch (e) {
    // 列表刷新失败不打断当前面试
  }
}

function onSessionSearch(query) {
  sessionQuery.value = query
  sessionPage.value = 1
  refreshSessions()
}

function onSessionPage(page) {
  sessionPage.value = page
  refreshSessions()
}

async function openSession(id) {
  if (busy.value) return
  busy.value = 'loading'
  showReport.value = false
  sidebarOpen.value = false
  try {
    detail.value = await api.getSession(id)
    draft.value = ''
  } catch (e) {
    showError(e.message)
  } finally {
    busy.value = ''
  }
}

async function onCreate(form) {
  if (busy.value) return
  busy.value = 'create'
  try {
    detail.value = await api.createSession(form)
    draft.value = ''
    showReport.value = false
    sidebarOpen.value = false
    refreshSessions()
  } catch (e) {
    showError(e.message)
  } finally {
    busy.value = ''
  }
}

async function onAnswer(text) {
  if (busy.value || !currentSession.value) return
  busy.value = 'answer'
  streaming.value = { answer: text, text: '', evaluation: null }
  try {
    await api.answerStream(currentSession.value.id, text, (event) => {
      if (event.type === 'evaluation') {
        streaming.value.evaluation = event.data
      } else if (event.type === 'delta') {
        streaming.value.text += event.text
      } else if (event.type === 'done') {
        detail.value = event.detail
        draft.value = ''
        if (event.action === 'finished') showReport.value = true
      } else if (event.type === 'error') {
        showError(event.detail)
      }
    })
    refreshSessions()
  } catch (e) {
    if (e.status !== 401) showError(e.message)
  } finally {
    busy.value = ''
    streaming.value = null
  }
}

async function onHint() {
  if (busy.value || !currentSession.value) return
  busy.value = 'hint'
  try {
    detail.value = (await api.hint(currentSession.value.id)).detail
  } catch (e) {
    showError(e.message)
  } finally {
    busy.value = ''
  }
}

async function onSkip() {
  if (busy.value || !currentSession.value) return
  const ok = await confirmAction({
    title: '跳过当前题目？',
    message: '跳过后本题不会计分，面试官会直接进入下一题。',
    confirmText: '跳过本题',
  })
  if (!ok) return
  busy.value = 'skip'
  try {
    const res = await api.skip(currentSession.value.id)
    detail.value = res.detail
    refreshSessions()
    if (res.action === 'finished') showReport.value = true
  } catch (e) {
    showError(e.message)
  } finally {
    busy.value = ''
  }
}

async function onFinish() {
  if (busy.value || !currentSession.value) return
  const ok = await confirmAction({
    title: '提前结束面试？',
    message: '结束后将立即生成复盘报告，未作答的题目不会计入评估。',
    confirmText: '结束并生成报告',
    tone: 'danger',
  })
  if (!ok) return
  busy.value = 'finish'
  try {
    detail.value = (await api.finish(currentSession.value.id)).detail
    refreshSessions()
    showReport.value = true
  } catch (e) {
    showError(e.message)
  } finally {
    busy.value = ''
  }
}

async function onDelete(id) {
  if (busy.value) return
  const ok = await confirmAction({
    title: '删除这条面试记录？',
    message: '该场面试的对话、评分与复盘报告将一并删除，且不可恢复。',
    confirmText: '删除',
    tone: 'danger',
  })
  if (!ok) return
  try {
    await api.deleteSession(id)
    if (currentSession.value?.id === id) {
      detail.value = null
      showReport.value = false
    }
    refreshSessions()
    notify('面试记录已删除')
  } catch (e) {
    showError(e.message)
  }
}

async function onRename(item) {
  if (busy.value) return
  const result = await promptAction({
    title: '重命名面试',
    message: '给这场面试起一个方便回忆的标题。',
    fields: [
      {
        name: 'title',
        label: '会话标题',
        value: item.title,
        maxlength: 60,
        required: true,
        requiredMessage: '会话标题不能为空',
        placeholder: '例如：字节跳动后端一面',
      },
    ],
    confirmText: '保存标题',
  })
  if (!result) return
  try {
    const res = await api.renameSession(item.id, result.title)
    if (currentSession.value?.id === item.id && detail.value) {
      detail.value = { ...detail.value, session: res.session }
    }
    refreshSessions()
    notify('标题已更新')
  } catch (e) {
    if (e.status !== 401) showError(e.message)
  }
}

function onRestart() {
  showReport.value = false
  detail.value = null
  draft.value = ''
}

function resetState() {
  user.value = null
  presets.value = null
  sessions.value = []
  sessionQuery.value = ''
  sessionPage.value = 1
  sessionTotal.value = 0
  detail.value = null
  draft.value = ''
  streaming.value = null
  showReport.value = false
  showLlmSettings.value = false
  llmConfig.value = null
  sidebarOpen.value = false
}

function applyLlmInfo(info) {
  llmConfig.value = info
  if (health.value) {
    health.value = { ...health.value, mode: info.mode, model: info.model, source: info.source }
  }
}

async function loadWorkspace() {
  try {
    const [healthData, presetsData] = await Promise.all([api.health(), api.presets()])
    health.value = healthData
    presets.value = presetsData
    await refreshSessions()
  } catch (e) {
    if (e.status !== 401) {
      showError('无法连接后端服务，请稍后刷新页面重试')
    }
  }
}

async function onAuthed(currentUser) {
  user.value = currentUser
  authReady.value = true
  await loadWorkspace()
}

async function onLogout() {
  try {
    await api.logout()
  } catch (e) {
    // 即使登出请求失败也清理本地页面状态
  }
  resetState()
  health.value = null
}

async function onChangePassword() {
  if (busy.value) return
  const result = await promptAction({
    title: '修改密码',
    message: '修改成功后，其他设备上的登录会被自动退出。',
    fields: [
      {
        name: 'old_password',
        label: '当前密码',
        type: 'password',
        required: true,
        requiredMessage: '请输入当前密码',
        maxlength: 72,
        placeholder: '输入当前使用的密码',
      },
      {
        name: 'new_password',
        label: '新密码',
        type: 'password',
        required: true,
        requiredMessage: '请输入新密码',
        minLength: 6,
        minMessage: '新密码至少 6 位',
        maxlength: 72,
        placeholder: '至少 6 位',
      },
      {
        name: 'confirm_password',
        label: '确认新密码',
        type: 'password',
        required: true,
        requiredMessage: '请再次输入新密码',
        maxlength: 72,
        placeholder: '再次输入新密码',
      },
    ],
    validate: (values) =>
      values.new_password === values.confirm_password ? null : '两次输入的新密码不一致',
    confirmText: '确认修改',
  })
  if (!result) return
  try {
    await api.changePassword({
      old_password: result.old_password,
      new_password: result.new_password,
    })
    notify('密码修改成功，其他设备已退出登录')
  } catch (e) {
    if (e.status !== 401) showError(e.message)
  }
}

async function onDeleteAccount() {
  if (busy.value) return
  const ok = await confirmAction({
    title: '注销当前账号？',
    message: '该账号的全部面试记录与自定义 API Key 将被永久删除，且不可恢复。',
    confirmText: '永久注销',
    tone: 'danger',
  })
  if (!ok) return
  try {
    await api.deleteAccount()
    resetState()
    health.value = null
    notify('账号已注销')
  } catch (e) {
    if (e.status !== 401) showError(e.message)
  }
}

function onUnauthorized() {
  resetState()
  health.value = null
}

async function onOpenLlmSettings() {
  if (busy.value) return
  try {
    llmConfig.value = await api.llmConfig()
    showLlmSettings.value = true
  } catch (e) {
    if (e.status !== 401) showError(e.message)
  }
}

async function onSaveLlm(payload) {
  if (llmBusy.value) return
  llmBusy.value = true
  try {
    const info = await api.setLlmConfig(payload)
    applyLlmInfo(info)
    showLlmSettings.value = false
    if (info.persisted) {
      notify('API Key 已保存并立即生效')
    } else {
      showError('自定义 Key 已在本次运行生效，但未能写入本地配置文件，重启后会失效')
    }
  } catch (e) {
    if (e.status !== 401) showError(e.message)
  } finally {
    llmBusy.value = false
  }
}

async function onClearLlm() {
  if (llmBusy.value) return
  const ok = await confirmAction({
    title: '清除我的 API Key？',
    message: '清除后当前账号将回退到服务器默认配置，其他账号不受影响。',
    confirmText: '清除',
    tone: 'danger',
  })
  if (!ok) return
  llmBusy.value = true
  try {
    applyLlmInfo(await api.clearLlmConfig())
    showLlmSettings.value = false
    notify('已恢复默认模型配置')
  } catch (e) {
    if (e.status !== 401) showError(e.message)
  } finally {
    llmBusy.value = false
  }
}

onMounted(async () => {
  window.addEventListener('auth:unauthorized', onUnauthorized)
  try {
    const data = await api.me()
    user.value = data.user
    await loadWorkspace()
  } catch (e) {
    user.value = null
  } finally {
    authReady.value = true
  }
})

onUnmounted(() => {
  window.removeEventListener('auth:unauthorized', onUnauthorized)
})
</script>

<template>
  <LoginView v-if="authReady && !user" @authed="onAuthed" />
  <div v-else-if="user" class="app-shell" :class="{ 'sidebar-open': sidebarOpen }">
    <div class="sidebar-scrim" @click="sidebarOpen = false"></div>
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-logo">面</div>
        <div class="brand-text">
          <h1>面试陪练</h1>
          <p>AI 模拟面试官</p>
        </div>
      </div>

      <div class="mode-row">
        <div class="mode-badge" :class="health?.mode || 'pending'">
          <span class="mode-dot"></span>{{ modeText }}
        </div>
        <button
          type="button"
          class="mode-settings-btn"
          :disabled="!health || !!busy"
          @click="onOpenLlmSettings"
        >
          我的 Key
        </button>
      </div>

      <button type="button" class="btn btn-primary new-session-btn" :disabled="!!busy" @click="onRestart">
        新建面试
      </button>

      <div class="sidebar-scroll">
        <SessionList
          :sessions="sessions"
          :active-id="currentSession?.id || ''"
          :total="sessionTotal"
          :page="sessionPage"
          :page-size="SESSION_PAGE_SIZE"
          @open="openSession"
          @delete="onDelete"
          @rename="onRename"
          @search="onSessionSearch"
          @page="onSessionPage"
        />
      </div>

      <div class="sidebar-foot">
        <div class="user-avatar">{{ user.username.slice(0, 1).toUpperCase() }}</div>
        <div class="user-meta">
          <strong>{{ user.username }}</strong>
          <span>数据独立隔离</span>
        </div>
        <div class="user-actions">
          <button type="button" class="logout-btn" :disabled="!!busy" @click="onChangePassword">
            改密
          </button>
          <button type="button" class="logout-btn" :disabled="!!busy" @click="onDeleteAccount">
            注销
          </button>
          <button type="button" class="logout-btn" :disabled="!!busy" @click="onLogout">退出</button>
        </div>
      </div>
    </aside>

    <main class="main">
      <template v-if="detail && currentSession">
        <section class="sheet chat-sheet">
          <header class="chat-header">
            <button type="button" class="menu-btn" aria-label="打开侧栏" @click="sidebarOpen = true">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
                <path d="M4 7h16M4 12h16M4 17h10" />
              </svg>
            </button>
            <div class="chat-title">
              <h2>{{ currentSession.title }}</h2>
              <div class="tags">
                <span>{{ currentSession.level }}</span>
                <span>{{ currentSession.difficulty }}</span>
                <span>{{ currentSession.max_questions }} 题</span>
                <span class="status-tag" :class="currentSession.status">
                  {{ currentSession.status === 'finished' ? '已完成' : '面试中' }}
                </span>
              </div>
            </div>
            <div class="header-actions">
              <template v-if="status === 'ongoing'">
                <button type="button" class="btn btn-ghost" :disabled="!!busy" @click="onHint">
                  提示
                </button>
                <button type="button" class="btn btn-ghost" :disabled="!!busy" @click="onSkip">
                  跳过
                </button>
                <button type="button" class="btn btn-ghost danger" :disabled="!!busy" @click="onFinish">
                  结束面试
                </button>
              </template>
              <button
                v-else-if="report"
                type="button"
                class="btn btn-primary"
                :disabled="!!busy"
                @click="showReport = true"
              >
                查看复盘报告
              </button>
            </div>
          </header>

          <div v-if="status === 'ongoing'" class="progress-bar">
            <div class="progress-info">
              <span class="progress-label">第 {{ detail.progress.current }} / {{ detail.progress.total }} 题</span>
              <span v-if="detail.progress.followup_count" class="followup-tip">
                第 {{ detail.progress.followup_count }} 次追问
              </span>
            </div>
            <div class="progress-track">
              <div class="progress-fill" :style="{ width: `${progressPercent}%` }"></div>
            </div>
          </div>

          <ChatPanel
            v-model:draft="draft"
            :detail="detail"
            :busy="busy"
            :busy-text="busyText"
            :streaming="streaming"
            @answer="onAnswer"
            @open-report="showReport = true"
          />
        </section>
      </template>

      <section v-else class="new-view">
        <div class="mobile-bar">
          <button type="button" class="menu-btn" aria-label="打开侧栏" @click="sidebarOpen = true">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
              <path d="M4 7h16M4 12h16M4 17h10" />
            </svg>
          </button>
          <span>新建面试</span>
        </div>
        <SessionForm v-if="presets" :presets="presets" :busy="busy === 'create'" @create="onCreate" />
        <div v-else class="sheet form-sheet">
          <div class="sheet-head">
            <div>
              <h2>新建面试</h2>
              <p>正在加载岗位与面试配置…</p>
            </div>
          </div>
        </div>
      </section>
    </main>

    <ReportDrawer
      v-if="showReport && report && currentSession"
      :report="report"
      :session="currentSession"
      :evaluations="detail.evaluations"
      @close="showReport = false"
      @restart="onRestart"
    />

    <LlmSettingsModal
      v-if="showLlmSettings && llmConfig"
      :info="llmConfig"
      :busy="llmBusy"
      @save="onSaveLlm"
      @clear="onClearLlm"
      @close="showLlmSettings = false"
    />
  </div>
  <div v-else class="boot-screen">
    <div class="boot-card">
      <div class="brand-logo">面</div>
      <p>正在检查登录状态…</p>
    </div>
  </div>

  <ToastHost />
  <DialogHost />
</template>
