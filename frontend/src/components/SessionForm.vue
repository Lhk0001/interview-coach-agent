<script setup>
import { computed, ref } from 'vue'

const CUSTOM_ROLE = '__custom__'

const props = defineProps({
  presets: { type: Object, required: true },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['create'])

const role = ref(props.presets.roles[0]?.role || CUSTOM_ROLE)
const customRole = ref('')
const level = ref('中级')
const interviewType = ref('综合面')
const difficulty = ref('中等')
const maxQuestions = ref(props.presets.max_questions?.default || 5)
const resumeText = ref('')
const jdText = ref('')
const showExtra = ref(false)
const localError = ref('')

const minQuestions = computed(() => props.presets.max_questions?.min || 3)
const maxQuestionsLimit = computed(() => props.presets.max_questions?.max || 10)

function changeQuestions(delta) {
  const next = maxQuestions.value + delta
  maxQuestions.value = Math.min(maxQuestionsLimit.value, Math.max(minQuestions.value, next))
}

function submit() {
  localError.value = ''
  const finalRole = role.value === CUSTOM_ROLE ? customRole.value.trim() : role.value
  if (!finalRole) {
    localError.value = '请填写应聘岗位名称'
    return
  }
  emit('create', {
    job_role: finalRole,
    level: level.value,
    interview_type: interviewType.value,
    difficulty: difficulty.value,
    max_questions: maxQuestions.value,
    resume_text: resumeText.value.trim(),
    jd_text: jdText.value.trim(),
  })
}
</script>

<template>
  <form class="card form" @submit.prevent="submit">
    <h3 class="card-title">新建面试</h3>

    <label class="field">
      <span>应聘岗位</span>
      <select v-model="role">
        <option v-for="item in presets.roles" :key="item.role" :value="item.role">
          {{ item.role }}
        </option>
        <option :value="CUSTOM_ROLE">自定义岗位…</option>
      </select>
    </label>
    <input
      v-if="role === CUSTOM_ROLE"
      v-model="customRole"
      class="field-input"
      type="text"
      maxlength="50"
      placeholder="输入岗位名称，如：算法工程师"
    />

    <div class="field-row">
      <label class="field">
        <span>级别</span>
        <select v-model="level">
          <option v-for="item in presets.levels" :key="item" :value="item">{{ item }}</option>
        </select>
      </label>
      <label class="field">
        <span>难度</span>
        <select v-model="difficulty">
          <option v-for="item in presets.difficulties" :key="item" :value="item">{{ item }}</option>
        </select>
      </label>
    </div>

    <div class="field">
      <span>面试类型</span>
      <div class="chips">
        <button
          v-for="item in presets.interview_types"
          :key="item"
          type="button"
          class="chip"
          :class="{ active: item === interviewType }"
          @click="interviewType = item"
        >
          {{ item }}
        </button>
      </div>
    </div>

    <div class="field field-inline">
      <span>题目数量</span>
      <div class="stepper">
        <button type="button" :disabled="maxQuestions <= minQuestions" @click="changeQuestions(-1)">−</button>
        <strong>{{ maxQuestions }}</strong>
        <button type="button" :disabled="maxQuestions >= maxQuestionsLimit" @click="changeQuestions(1)">+</button>
      </div>
    </div>

    <button type="button" class="link-btn" @click="showExtra = !showExtra">
      {{ showExtra ? '收起简历 / JD' : '添加简历 / JD（可选）' }}
    </button>

    <template v-if="showExtra">
      <label class="field">
        <span>简历文本</span>
        <textarea v-model="resumeText" rows="3" maxlength="8000" placeholder="粘贴简历要点，AI 会结合你的经历出题"></textarea>
      </label>
      <label class="field">
        <span>岗位 JD</span>
        <textarea v-model="jdText" rows="3" maxlength="6000" placeholder="粘贴岗位 JD，让题目更有针对性"></textarea>
      </label>
    </template>

    <p v-if="localError" class="form-error">{{ localError }}</p>

    <button type="submit" class="btn btn-primary btn-block" :disabled="busy">
      {{ busy ? '面试官准备中…' : '开始模拟面试' }}
    </button>
  </form>
</template>
