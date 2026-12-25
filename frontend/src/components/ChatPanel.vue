<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import EvalCard from './EvalCard.vue'

const props = defineProps({
  detail: { type: Object, required: true },
  busy: { type: String, default: '' },
  busyText: { type: String, default: '' },
  draft: { type: String, default: '' },
  streaming: { type: Object, default: null },
})
const emit = defineEmits(['update:draft', 'answer', 'open-report'])

const listEl = ref(null)
const textareaEl = ref(null)

const draftModel = computed({
  get: () => props.draft,
  set: (value) => emit('update:draft', value),
})

const messages = computed(() => props.detail.messages || [])
const status = computed(() => props.detail.session.status)
const evalByMessage = computed(() => {
  const map = {}
  for (const item of props.detail.evaluations || []) {
    map[item.message_id] = item
  }
  return map
})
const isInjecting = computed(() => ['answer', 'skip', 'finish', 'hint'].includes(props.busy))

function send() {
  const text = draftModel.value.trim()
  if (!text || props.busy || status.value !== 'ongoing') return
  emit('answer', text)
}

function onKeydown(event) {
  if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
    event.preventDefault()
    send()
  }
}

function roleClass(msg) {
  return msg.role === 'candidate' ? 'from-candidate' : 'from-interviewer'
}

function badgeOf(msg) {
  if (msg.msg_type === 'question') return `第 ${msg.question_index} 题`
  if (msg.msg_type === 'followup') return '追问'
  if (msg.msg_type === 'opening') return '开场'
  return ''
}

function autoGrow() {
  const el = textareaEl.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(220, Math.max(76, el.scrollHeight))}px`
}

async function scrollToBottom() {
  await nextTick()
  if (listEl.value) listEl.value.scrollTop = listEl.value.scrollHeight
}

watch(
  () => [messages.value.length, props.busy, status.value, props.detail.session.id],
  scrollToBottom,
)
watch(draftModel, () => nextTick(autoGrow))
onMounted(() => {
  scrollToBottom()
  autoGrow()
})
</script>

<template>
  <section class="chat">
    <div ref="listEl" class="messages">
      <template v-for="msg in messages" :key="msg.id">
        <div v-if="msg.msg_type === 'skip'" class="system-line">
          <span>{{ msg.content }}</span>
        </div>

        <div v-else-if="msg.msg_type === 'hint'" class="hint-card">
          <div class="hint-head">
            <span class="hint-badge">提示</span>
            <span>答题思路参考（不直接给出答案）</span>
          </div>
          <p class="hint-body">{{ msg.content }}</p>
        </div>

        <div v-else class="message-row" :class="roleClass(msg)">
          <div class="message-col">
            <div class="msg-meta">
              <span class="msg-role">{{ msg.role === 'candidate' ? '我的回答' : '面试官' }}</span>
              <span v-if="badgeOf(msg)" class="msg-badge">{{ badgeOf(msg) }}</span>
            </div>
            <div class="bubble">
              <p class="bubble-text">{{ msg.content }}</p>
            </div>
            <EvalCard v-if="evalByMessage[msg.id]" :evaluation="evalByMessage[msg.id]" />
          </div>
        </div>
      </template>

      <div v-if="streaming" class="streaming-block">
        <div class="message-row from-candidate">
          <div class="message-col">
            <div class="msg-meta">
              <span class="msg-role">我的回答</span>
            </div>
            <div class="bubble">
              <p class="bubble-text">{{ streaming.answer }}</p>
            </div>
            <EvalCard v-if="streaming.evaluation" :evaluation="streaming.evaluation" />
          </div>
        </div>
        <div v-if="streaming.text" class="message-row from-interviewer">
          <div class="message-col">
            <div class="msg-meta">
              <span class="msg-role">面试官</span>
            </div>
            <div class="bubble">
              <p class="bubble-text">{{ streaming.text }}<span class="stream-cursor">▍</span></p>
            </div>
          </div>
        </div>
      </div>

      <div v-if="isInjecting && !streaming" class="message-row from-interviewer">
        <div class="message-col">
          <div class="msg-meta">
            <span class="msg-role">面试官</span>
          </div>
          <div class="bubble typing">
            <span class="dot"></span><span class="dot"></span><span class="dot"></span>
            <em>{{ busyText }}</em>
          </div>
        </div>
      </div>
    </div>

    <footer class="composer">
      <template v-if="status === 'ongoing'">
        <div class="composer-box">
          <textarea
            ref="textareaEl"
            v-model="draftModel"
            :disabled="!!busy"
            rows="3"
            maxlength="8000"
            placeholder="输入你的回答，Ctrl + Enter 发送…"
            @keydown="onKeydown"
          ></textarea>
          <div class="composer-actions">
            <span class="composer-tip">建议按「结论 + 案例 + 量化结果」的结构作答</span>
            <button
              type="button"
              class="btn btn-primary btn-send"
              :disabled="!!busy || !draft.trim()"
              @click="send"
            >
              {{ busy === 'answer' ? '评估中…' : '发送回答' }}
            </button>
          </div>
        </div>
      </template>
      <div v-else class="finished-bar">
        <span>本次面试已结束，可以查看复盘报告。</span>
        <button type="button" class="btn btn-primary" @click="$emit('open-report')">
          查看复盘报告
        </button>
      </div>
    </footer>
  </section>
</template>
