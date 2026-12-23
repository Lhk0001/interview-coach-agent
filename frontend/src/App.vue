<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api } from './api'
import LoginView from './components/LoginView.vue'
import SessionForm from './components/SessionForm.vue'
import SessionList from './components/SessionList.vue'
import ChatPanel from './components/ChatPanel.vue'
import ReportDrawer from './components/ReportDrawer.vue'
import LlmSettingsModal from './components/LlmSettingsModal.vue'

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
const error = ref('')
const showReport = ref(false)
const showLlmSettings = ref(false)
const llmConfig = ref(null)
const llmBusy = ref(false)

let errorTimer = null
function showError(message) {
  error.value = message || '操作失败，请稍后重试'
  clearTimeout(errorTimer)
  errorTimer = setTimeout(() => {
    error.value = ''
  }, 6000)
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
  if (health.value.mode === 'mock') return 'Mock 演示模式 · 无需 API Key'
  let suffix = ''
  if (health.value.source === 'runtime') suffix = ' · 我的 Key'
  else if (health.value.source === 'request') suffix = ' · 请求级 Key'
  return `已接入模型 · ${health.value.model}${suffix}`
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
  error.value = ''
  try {
    detail.value = await api.createSession(form)
    draft.value = ''
    showReport.value = false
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
  error.value = ''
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
  error.value = ''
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
  if (!window.confirm('确定跳过当前题目吗？')) return
  busy.value = 'skip'
  error.value = ''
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
  if (!window.confirm('确定提前结束面试并生成复盘报告吗？')) return
  busy.value = 'finish'
  error.value = ''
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
  if (!window.confirm('确定删除这条面试记录吗？删除后不可恢复。')) return
  try {
    await api.deleteSession(id)
    if (currentSession.value?.id === id) {
      detail.value = null
      showReport.value = false
    }
    refreshSessions()
  } catch (e) {
    showError(e.message)
  }
}

async function onRename(item) {
  if (busy.value) return
  const title = window.prompt('请输入新的会话标题', item.title)
  if (title === null) return
  const trimmed = (title || '').trim()
  if (!trimmed) {
    showError('会话标题不能为空')
    return
  }
  error.value = ''
  try {
    const res = await api.renameSession(item.id, trimmed)
    if (currentSession.value?.id === item.id && detail.value) {
      detail.value = { ...detail.value, session: res.session }
    }
    refreshSessions()
  } catch (e) {
    if (e.status !== 401) showError(e.message)
  }
}

function onRestart() {
  showReport.value = false
  detail.value = null
  draft.value = ''
  error.value = ''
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
  error.value = ''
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
      showError('无法连接后端服务，请确认后端已启动（默认 http://127.0.0.1:8100）')
    }
  }
}

async function onAuthed(currentUser) {
  user.value = currentUser
  authReady.value = true
  error.value = ''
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
  const oldPassword = window.prompt('请输入当前密码')
  if (oldPassword === null) return
  if (!oldPassword) {
    showError('请输入当前密码')
    return
  }
  const newPassword = window.prompt('请输入新密码（至少 6 位）')
  if (newPassword === null) return
  if (newPassword.length < 6) {
    showError('新密码至少 6 位')
    return
  }
  const confirmPassword = window.prompt('请再次输入新密码以确认')
  if (confirmPassword === null) return
  if (newPassword !== confirmPassword) {
    showError('两次输入的新密码不一致')
    return
  }
  error.value = ''
  try {
    await api.changePassword({ old_password: oldPassword, new_password: newPassword })
    window.alert('密码修改成功，其他设备已退出登录')
  } catch (e) {
    if (e.status !== 401) showError(e.message)
  }
}

async function onDeleteAccount() {
  if (busy.value) return
  if (
    !window.confirm(
      '确定注销当前账号吗？该账号的全部面试记录与自定义 API Key 将被永久删除，且不可恢复。'
    )
  ) {
    return
  }
  error.value = ''
  try {
    await api.deleteAccount()
    window.alert('账号已注销')
    resetState()
    health.value = null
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
  error.value = ''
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
  error.value = ''
  try {
    const info = await api.setLlmConfig(payload)
    applyLlmInfo(info)
    showLlmSettings.value = false
    if (!info.persisted) {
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
  if (!window.confirm('确定清除当前账号保存的 API Key 并恢复默认配置吗？')) return
  llmBusy.value = true
  error.value = ''
  try {
    applyLlmInfo(await api.clearLlmConfig())
    showLlmSettings.value = false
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
  <div v-else-if="user" class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-logo">面</div>
        <div>
          <h1>面试陪练 Agent</h1>
          <p>AI 模拟面试官 · 逐题评估 · 复盘报告</p>
        </div>
      </div>

      <div class="user-bar">
        <div class="user-avatar">{{ user.username.slice(0, 1).toUpperCase() }}</div>
        <div class="user-meta">
          <strong>{{ user.username }}</strong>
          <span>已登录 · 数据独立隔离</span>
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

      <SessionForm v-if="presets" :presets="presets" :busy="busy === 'create'" @create="onCreate" />
      <div v-else class="card form muted">正在加载配置…</div>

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
    </aside>

    <main class="main">
      <div v-if="error" class="error-banner" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="icon-btn" aria-label="关闭提示" @click="error = ''">×</button>
      </div>

      <template v-if="detail && currentSession">
        <header class="chat-header">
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
            <span>第 {{ detail.progress.current }} / {{ detail.progress.total }} 题</span>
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
      </template>

      <section v-else class="welcome">
        <div class="welcome-card">
          <span class="welcome-kicker">INTERVIEW COACH</span>
          <h2>开始一场沉浸式模拟面试</h2>
          <p class="welcome-desc">
            在左侧选择岗位、级别和面试类型，AI 面试官会像真实面试一样逐题提问、根据你的回答追问，
            并在每题结束后给出评分与参考要点，最后生成一份可复盘的面试报告。
          </p>
          <div class="welcome-steps">
            <div class="welcome-step">
              <span class="step-no">01</span>
              <strong>配置面试</strong>
              <p>选择岗位与难度，可补充简历和 JD 让题目更有针对性</p>
            </div>
            <div class="welcome-step">
              <span class="step-no">02</span>
              <strong>逐题作答</strong>
              <p>作答后即时获得五维度评分、亮点不足与参考回答要点</p>
            </div>
            <div class="welcome-step">
              <span class="step-no">03</span>
              <strong>复盘提升</strong>
              <p>面试结束后查看综合报告、改进建议与逐题回顾</p>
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
</template>
