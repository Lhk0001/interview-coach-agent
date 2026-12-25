<script setup>
import { computed, ref } from 'vue'
import { AppButton, AppSelect } from '../ui'

const PROVIDERS = [
  {
    key: 'deepseek',
    label: 'DeepSeek',
    base_url: 'https://api.deepseek.com/v1',
    model: 'deepseek-chat',
    key_hint: '输入 DeepSeek API Key（sk-…）',
  },
  {
    key: 'qwen',
    label: '通义千问',
    base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    model: 'qwen-plus',
    key_hint: '输入 DashScope API Key（sk-…）',
  },
  {
    key: 'openai',
    label: 'OpenAI',
    base_url: 'https://api.openai.com/v1',
    model: 'gpt-4o-mini',
    key_hint: '输入 OpenAI API Key（sk-…）',
  },
  {
    key: 'ollama',
    label: '本地 Ollama',
    base_url: 'http://127.0.0.1:11434/v1',
    model: 'qwen2.5',
    key_hint: 'Ollama 可填任意占位 Key，如 ollama-local',
  },
  { key: 'custom', label: '自定义', base_url: '', model: '', key_hint: '输入 API Key' },
]

const props = defineProps({
  info: { type: Object, required: true },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['save', 'clear', 'close'])

const preset = PROVIDERS.find((item) => item.base_url && item.base_url === props.info.base_url)
const provider = ref(preset?.key || 'custom')
const baseUrl = ref(props.info.base_url || PROVIDERS[0].base_url)
const model = ref(
  props.info.mode === 'api' ? props.info.model : preset?.model || PROVIDERS[0].model,
)
const apiKey = ref('')
const showKey = ref(false)
const localError = ref('')

const keepExistingKey = computed(
  () =>
    (props.info.source === 'runtime' || props.info.source === 'request') &&
    props.info.has_api_key,
)

const keyPlaceholder = computed(() => {
  if (keepExistingKey.value) {
    return `已配置 Key：${props.info.api_key_masked}（留空保持不变）`
  }
  if (props.info.has_api_key) {
    return `服务器默认已配置 Key：${props.info.api_key_masked}；填写后使用我的 Key`
  }
  return PROVIDERS.find((item) => item.key === provider.value)?.key_hint || '输入 API Key'
})

const sourceLabel = computed(() => {
  if (props.info.source === 'runtime') {
    return props.info.persisted ? '我的 Key，已按账号保存' : '我的 Key，仅本次运行'
  }
  if (props.info.source === 'request') return '请求级 Key（API 请求头）'
  if (props.info.source === 'env') return '服务器默认（.env）'
  return '服务器默认（Mock）'
})

function applyProvider(key) {
  const item = PROVIDERS.find((entry) => entry.key === key)
  if (item?.base_url) {
    baseUrl.value = item.base_url
    model.value = item.model
  }
}

const providerOptions = computed(() =>
  PROVIDERS.map((item) => {
    let desc = '自定义 Base URL 与模型'
    if (item.base_url) {
      try {
        desc = new URL(item.base_url).host
      } catch (e) {
        desc = item.base_url
      }
    }
    return { value: item.key, label: item.label, desc }
  }),
)

function submit() {
  localError.value = ''
  const key = apiKey.value.trim()
  if (!key && !keepExistingKey.value) {
    localError.value = '请填写 API Key'
    return
  }
  if (key && key.length < 8) {
    localError.value = 'API Key 长度过短，请检查是否完整'
    return
  }
  const url = baseUrl.value.trim()
  if (!/^https?:\/\//i.test(url)) {
    localError.value = 'Base URL 需以 http:// 或 https:// 开头'
    return
  }
  const name = model.value.trim()
  if (!name) {
    localError.value = '请填写模型名称'
    return
  }
  emit('save', { api_key: key, base_url: url, model: name })
}
</script>

<template>
  <div
    class="modal-mask"
    role="dialog"
    aria-modal="true"
    aria-labelledby="llm-modal-title"
    @click.self="!busy && emit('close')"
  >
    <form class="modal-card" @submit.prevent="submit">
      <div class="modal-head">
        <div>
          <h3 id="llm-modal-title">我的 API Key</h3>
          <p class="muted">仅当前登录账号可见，按用户隔离保存，保存后立即生效</p>
        </div>
        <button
          type="button"
          class="modal-close"
          aria-label="关闭"
          :disabled="busy"
          @click="emit('close')"
        >
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
            <path d="M6 6l12 12M18 6 6 18" />
          </svg>
        </button>
      </div>

      <div class="modal-body">
        <div class="llm-current">
          <div class="llm-current-head">
            <span class="mode-badge" :class="info.mode">
              <span class="mode-dot"></span>
              {{ info.mode === 'mock' ? 'Mock 演示模式' : `已接入 ${info.model}` }}
            </span>
            <span class="llm-source-tag">{{ sourceLabel }}</span>
          </div>
          <p class="muted llm-current-desc">
            <template v-if="info.mode === 'mock'">
              当前未配置可用 Key，填写并保存后会立即切换到真实模型。
            </template>
            <template v-else>
              当前接口：{{ info.base_url }}
              <template v-if="info.api_key_masked">，Key：{{ info.api_key_masked }}</template>
            </template>
          </p>
        </div>

        <div class="field-row">
          <div class="field">
            <span>服务商预设</span>
            <AppSelect
              v-model="provider"
              :options="providerOptions"
              aria-label="服务商预设"
              :disabled="busy"
              @change="applyProvider"
            />
          </div>
          <label class="field">
            <span>模型名称</span>
            <input
              v-model="model"
              class="field-input"
              type="text"
              maxlength="120"
              placeholder="如 deepseek-chat"
              :disabled="busy"
            />
          </label>
        </div>

        <label class="field">
          <span>Base URL</span>
          <input
            v-model="baseUrl"
            class="field-input"
            type="url"
            maxlength="300"
            placeholder="https://api.deepseek.com/v1"
            :disabled="busy"
          />
        </label>

        <label class="field">
          <span>API Key</span>
          <div class="key-input">
            <input
              v-model="apiKey"
              class="field-input key-field"
              :type="showKey ? 'text' : 'password'"
              maxlength="300"
              autocomplete="off"
              spellcheck="false"
              :placeholder="keyPlaceholder"
              :disabled="busy"
            />
            <AppButton variant="ghost" size="sm" :disabled="busy" @click="showKey = !showKey">
              {{ showKey ? '隐藏' : '显示' }}
            </AppButton>
          </div>
        </label>

        <p class="llm-note">
          Key 保存在服务端本地文件（按账号隔离，权限 0600，重启后仍生效），不写入数据库、
          不写入日志明文（接口与日志只展示脱敏 Key）。点击「清除我的 Key」会删除当前账号的配置，
          并回退到环境变量 / .env 的默认设置；其他账号的配置不受影响。
        </p>

        <p v-if="localError" class="form-error">{{ localError }}</p>
      </div>

      <div class="modal-foot">
        <AppButton
          v-if="info.source === 'runtime'"
          variant="danger-ghost"
          :disabled="busy"
          @click="emit('clear')"
        >
          清除我的 Key
        </AppButton>
        <AppButton variant="ghost" :disabled="busy" @click="emit('close')">取消</AppButton>
        <AppButton type="submit" variant="primary" :disabled="busy">
          {{ busy ? '保存中…' : '保存并启用' }}
        </AppButton>
      </div>
    </form>
  </div>
</template>
