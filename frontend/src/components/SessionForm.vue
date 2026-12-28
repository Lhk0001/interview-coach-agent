<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { AppButton, AppChipGroup, AppSegmented, AppSelect } from '../ui'
import ResumePicker from './ResumePicker.vue'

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
const resume = ref({ id: '', version: null })
const resumeText = ref('')
const jd = ref({ id: '', version: null })
const jdText = ref('')
const showExtra = ref(false)
const localError = ref('')

const minQuestions = computed(() => props.presets.max_questions?.min || 3)
const maxQuestionsLimit = computed(() => props.presets.max_questions?.max || 10)
const roleFocus = computed(() => {
  if (role.value === CUSTOM_ROLE) return []
  const matched = props.presets.roles.find((item) => item.role === role.value)
  return matched?.focus || []
})
const levelGuide = computed(() => props.presets.level_guides?.[level.value] || '')
const typeGuide = computed(() => props.presets.interview_type_guides?.[interviewType.value] || '')

const roleOptions = computed(() => [
  ...props.presets.roles.map((item) => ({
    value: item.role,
    label: item.role,
    desc: item.desc || '',
  })),
  { value: CUSTOM_ROLE, label: '自定义岗位…', desc: '列表里没有？自己填一个岗位名称' },
])

const customRoleInput = ref(null)
watch(role, async (value) => {
  if (value !== CUSTOM_ROLE) return
  await nextTick()
  customRoleInput.value?.focus()
})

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
    resume_text: resume.value.id ? '' : resumeText.value.trim(),
    jd_text: jd.value.id ? '' : jdText.value.trim(),
    resume_id: resume.value.id || '',
    resume_version: resume.value.id ? resume.value.version || null : null,
    jd_id: jd.value.id || '',
    jd_version: jd.value.id ? jd.value.version || null : null,
  })
}
</script>

<template>
  <form class="sheet form-sheet" @submit.prevent="submit">
    <header class="sheet-head">
      <div>
        <h2>新建面试</h2>
        <p>填好下面几项，面试官会按你的岗位和难度开场提问。</p>
      </div>
    </header>

    <div class="form-rows">
      <div class="form-row">
        <span class="form-label">应聘岗位</span>
        <div class="form-control">
          <AppSelect
            v-model="role"
            :options="roleOptions"
            aria-label="应聘岗位"
            :disabled="busy"
          />
          <input
            v-if="role === CUSTOM_ROLE"
            ref="customRoleInput"
            v-model="customRole"
            class="field-input"
            type="text"
            maxlength="50"
            placeholder="输入岗位名称，如：算法工程师"
          />
          <p v-if="roleFocus.length" class="form-hint">
            考察重点：{{ roleFocus.join(' · ') }}
          </p>
        </div>
      </div>

      <div class="form-row">
        <span class="form-label">级别</span>
        <div class="form-control">
          <AppSegmented v-model="level" :options="presets.levels" aria-label="级别" :disabled="busy" />
          <p v-if="levelGuide" class="form-hint">{{ levelGuide }}</p>
        </div>
      </div>

      <div class="form-row">
        <span class="form-label">难度</span>
        <div class="form-control">
          <AppSegmented
            v-model="difficulty"
            :options="presets.difficulties"
            aria-label="难度"
            :disabled="busy"
          />
        </div>
      </div>

      <div class="form-row">
        <span class="form-label">面试类型</span>
        <div class="form-control">
          <AppChipGroup
            v-model="interviewType"
            :options="presets.interview_types"
            aria-label="面试类型"
            :disabled="busy"
          />
          <p v-if="typeGuide" class="form-hint">{{ typeGuide }}</p>
        </div>
      </div>

      <div class="form-row">
        <span class="form-label">题目数量</span>
        <div class="form-control">
          <div class="stepper">
            <button type="button" :disabled="maxQuestions <= minQuestions" @click="changeQuestions(-1)">−</button>
            <strong>{{ maxQuestions }}</strong>
            <button type="button" :disabled="maxQuestions >= maxQuestionsLimit" @click="changeQuestions(1)">+</button>
          </div>
          <span class="form-hint">可选 {{ minQuestions }}~{{ maxQuestionsLimit }} 题，建议 5 题左右</span>
        </div>
      </div>

      <div class="form-row">
        <span class="form-label">简历</span>
        <div class="form-control">
          <ResumePicker v-model="resume" :disabled="busy" />
        </div>
      </div>

      <div class="form-row">
        <span class="form-label">岗位 JD</span>
        <div class="form-control">
          <ResumePicker v-model="jd" kind="jd" :disabled="busy" />
        </div>
      </div>

      <div class="form-row">
        <span class="form-label">补充材料</span>
        <div class="form-control">
          <button type="button" class="link-btn" :aria-expanded="showExtra" @click="showExtra = !showExtra">
            {{ showExtra ? '收起补充材料' : '粘贴简历文本 / 岗位 JD 文本（可选）' }}
            <span class="link-caret" :class="{ open: showExtra }">▾</span>
          </button>
          <template v-if="showExtra">
            <label v-if="!resume.id" class="field">
              <span>简历文本</span>
              <textarea
                v-model="resumeText"
                rows="3"
                maxlength="8000"
                placeholder="没有简历文件时可直接粘贴要点，AI 会结合你的经历出题"
              ></textarea>
            </label>
            <p v-else class="form-hint">
              已选择上方简历，面试官会读取所选版本的提取文本，此处无需再粘贴简历。
            </p>
            <label v-if="!jd.id" class="field">
              <span>岗位 JD 文本</span>
              <textarea
                v-model="jdText"
                rows="3"
                maxlength="6000"
                placeholder="粘贴岗位 JD，让题目更有针对性"
              ></textarea>
            </label>
            <p v-else class="form-hint">
              已选择上方 JD，面试官会读取所选版本的提取文本，此处无需再粘贴岗位描述。
            </p>
          </template>
        </div>
      </div>
    </div>

    <footer class="form-foot">
      <span class="form-note" :class="{ 'is-error': localError }">
        {{ localError || '建议按「结论、案例、量化结果」组织回答。' }}
      </span>
      <AppButton type="submit" variant="primary" size="lg" :disabled="busy">
        {{ busy ? '面试官正在准备开场…' : '开始面试' }}
      </AppButton>
    </footer>
  </form>
</template>
