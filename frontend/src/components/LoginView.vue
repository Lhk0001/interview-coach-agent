<script setup>
import { ref } from 'vue'
import { api } from '../api'
import { AppButton } from '../ui'

const emit = defineEmits(['authed'])

const mode = ref('login')
const username = ref('')
const password = ref('')
const busy = ref(false)
const error = ref('')

function switchMode(next) {
  if (busy.value) return
  mode.value = next
  error.value = ''
}

async function submit() {
  error.value = ''
  const name = username.value.trim()
  if (name.length < 2) {
    error.value = '请输入至少 2 位用户名'
    return
  }
  if (password.value.length < 6) {
    error.value = '密码至少 6 位'
    return
  }
  busy.value = true
  try {
    const payload = { username: name, password: password.value }
    const data = mode.value === 'login' ? await api.login(payload) : await api.register(payload)
    emit('authed', data.user)
  } catch (e) {
    error.value = e.message || '操作失败，请稍后重试'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="auth-page">
    <section class="auth-sheet">
      <div class="auth-cover">
        <div class="showcase-brand">
          <div class="brand-logo">面</div>
          <span>面试陪练</span>
        </div>

        <div class="seal-wrap" aria-hidden="true">
          <div class="seal">
            <div>
              <span>模拟面试</span>
              <small>练习场</small>
            </div>
          </div>
        </div>

        <div>
          <h1>面试前，先把话练顺。</h1>
          <p class="auth-lead">
            AI 面试官按你的岗位逐题提问、顺着回答追问，每题给出评分和参考要点，结束后整理成一份可以反复回看的复盘报告。
          </p>
        </div>

        <ul class="auth-points">
          <li>
            <span class="point-mark"></span>
            <div>
              <strong>逐题评分</strong>
              <p>专业知识、逻辑表达、项目深度等五个维度，亮点与不足分开写</p>
            </div>
          </li>
          <li>
            <span class="point-mark"></span>
            <div>
              <strong>会追问</strong>
              <p>回答薄弱的地方继续深挖，练到真正答得上来</p>
            </div>
          </li>
          <li>
            <span class="point-mark"></span>
            <div>
              <strong>复盘报告</strong>
              <p>综合得分、能力维度、改进建议与逐题回顾，支持导出 Markdown</p>
            </div>
          </li>
        </ul>

        <p class="auth-foot">支持 DeepSeek、通义千问、OpenAI 与本地 Ollama</p>
      </div>

      <section class="auth-panel">
        <div class="auth-card">
          <div class="auth-card-head">
            <h2>{{ mode === 'login' ? '欢迎回来' : '创建账号' }}</h2>
            <p>{{ mode === 'login' ? '登录后继续你的面试练习' : '注册后即可开始第一场模拟面试' }}</p>
          </div>

          <div class="auth-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              :aria-selected="mode === 'login'"
              :class="{ active: mode === 'login' }"
              :disabled="busy"
              @click="switchMode('login')"
            >
              登录
            </button>
            <button
              type="button"
              role="tab"
              :aria-selected="mode === 'register'"
              :class="{ active: mode === 'register' }"
              :disabled="busy"
              @click="switchMode('register')"
            >
              注册
            </button>
          </div>

          <form class="auth-form" @submit.prevent="submit">
            <label class="field">
              <span>用户名</span>
              <input
                v-model="username"
                class="field-input"
                type="text"
                maxlength="32"
                autocomplete="username"
                placeholder="2~32 位中文、字母、数字或 _ . -"
                :disabled="busy"
              />
            </label>
            <label class="field">
              <span>密码</span>
              <input
                v-model="password"
                class="field-input"
                type="password"
                maxlength="72"
                :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
                placeholder="至少 6 位"
                :disabled="busy"
              />
            </label>

            <p v-if="error" class="form-error">{{ error }}</p>

            <AppButton variant="primary" class="auth-submit" type="submit" :disabled="busy">
              {{ busy ? '请稍候…' : mode === 'login' ? '登录' : '注册并登录' }}
            </AppButton>
          </form>

          <p class="auth-tip">
            每个账号的面试记录与 API Key 独立保存；密码使用 scrypt 加盐哈希存储，登录态通过 HttpOnly Cookie 维持。
          </p>
        </div>
      </section>
    </section>
  </div>
</template>
