<script setup>
import { ref } from 'vue'
import { api } from '../api'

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
    <div class="auth-card">
      <div class="auth-brand">
        <div class="brand-logo">面</div>
        <div>
          <h1>面试陪练 Agent</h1>
          <p>AI 模拟面试官 · 逐题评估 · 复盘报告</p>
        </div>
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

        <button class="btn btn-primary auth-submit" type="submit" :disabled="busy">
          {{ busy ? '请稍候…' : mode === 'login' ? '登录' : '注册并登录' }}
        </button>
      </form>

      <p class="auth-tip">
        每个账号的面试记录与 API Key 独立保存、相互隔离；密码使用 scrypt 加盐哈希存储，
        登录态通过 HttpOnly Cookie 维持。
      </p>
    </div>
  </div>
</template>
