<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '../api'
import { notify } from '../ui/feedback'
import { AppButton, AppSelect } from '../ui'
import ResumeLibraryModal from './ResumeLibraryModal.vue'

/**
 * 上传文件选择器（新建面试用，简历 / 岗位 JD 共用一个组件，由 kind 区分）：
 * 从已上传文件中挑选（默认取当前版本，可切换历史版本），也可直接上传新文件 / 上传新版本；
 * 支持展开查看后台提取的文本。v-model 为 `{ id, version }`。
 */
const props = defineProps({
  modelValue: { type: Object, default: () => ({ id: '', version: null }) },
  disabled: { type: Boolean, default: false },
  kind: { type: String, default: 'resume' }, // 'resume' 简历 | 'jd' 岗位描述
})
const emit = defineEmits(['update:modelValue'])

const NONE = ''
const DEFAULT_LIMITS = {
  max_bytes: 5 * 1024 * 1024,
  max_resumes: 10,
  max_versions: 10,
  max_text_chars: 20000,
  extensions: ['pdf', 'docx', 'txt', 'md'],
}

const resumes = ref([])
const limits = ref({ ...DEFAULT_LIMITS })
const detail = ref(null)
const loadingList = ref(true)
const loadingDetail = ref(false)
const uploading = ref('')
const showText = ref(false)
const previewText = ref('')
const previewError = ref('')
const previewLoading = ref(false)
const error = ref('')
const libraryOpen = ref(false)
const fileInput = ref(null)
const fileMode = ref('new')

const resumeId = computed(() => props.modelValue?.id || '')
const resumeVersion = computed(() => props.modelValue?.version ?? null)
const busy = computed(() => props.disabled || !!uploading.value)
const selected = computed(() => resumes.value.find((item) => item.id === resumeId.value) || null)
const docKind = computed(() => (props.kind === 'jd' ? 'jd' : 'resume'))
const label = computed(() => (docKind.value === 'jd' ? 'JD' : '简历'))

const acceptAttr = computed(() => limits.value.extensions.map((ext) => `.${ext}`).join(','))
const extLabel = computed(() =>
  limits.value.extensions.map((ext) => ext.toUpperCase()).join(' / '),
)
const maxSizeLabel = computed(() => formatBytes(limits.value.max_bytes))

const resumeOptions = computed(() => [
  {
    value: NONE,
    label: docKind.value === 'jd' ? '不使用 JD' : '不使用简历',
    desc:
      docKind.value === 'jd'
        ? '不引用已上传 JD，可在下方补充材料粘贴岗位描述'
        : '不引用已上传简历，可在下方补充材料粘贴简历文本',
  },
  ...resumes.value.map((item) => ({
    value: item.id,
    label: item.name,
    desc: `${item.current.filename} · 当前 v${item.current_version}${
      item.version_count > 1 ? ` · ${item.version_count} 个版本` : ''
    } · ${item.current.text_chars} 字`,
  })),
])

const versionsList = computed(() => detail.value?.versions || selected.value?.versions || [])

const versionValue = computed(() => {
  const versions = versionsList.value
  if (!versions.length) return resumeVersion.value ?? null
  if (resumeVersion.value && versions.some((item) => item.version === resumeVersion.value)) {
    return resumeVersion.value
  }
  return detail.value?.current_version || versions[versions.length - 1].version
})

const versionOptions = computed(() =>
  versionsList.value.map((item) => ({
    value: item.version,
    label: `v${item.version}${item.is_current ? '（当前）' : ''} · ${item.filename}`,
    desc: `${formatBytes(item.size_bytes)} · ${item.text_chars} 字 · ${item.created_at}`,
  })),
)

const currentInfo = computed(() => {
  const active = versionsList.value.find((item) => item.version === versionValue.value)
  return active || selected.value?.current || null
})

function formatBytes(size) {
  const value = Number(size) || 0
  if (value >= 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} MB`
  if (value >= 1024) return `${Math.round(value / 1024)} KB`
  return `${value} B`
}

function update(nextId, nextVersion) {
  emit('update:modelValue', { id: nextId || '', version: nextVersion ?? null })
}

async function loadResumes() {
  loadingList.value = true
  try {
    const data = await api.listResumes(docKind.value)
    resumes.value = data.resumes || []
    if (data.limits) limits.value = { ...DEFAULT_LIMITS, ...data.limits }
  } catch (e) {
    if (e.status !== 401) error.value = `${label.value}列表加载失败，请刷新重试`
  } finally {
    loadingList.value = false
  }
}

async function loadDetail(id) {
  if (!id) {
    detail.value = null
    return
  }
  loadingDetail.value = true
  try {
    detail.value = (await api.getResume(id)).resume
  } catch (e) {
    detail.value = null
    if (e.status === 404) {
      update('', null)
      notify(`所选${label.value}已不存在，请重新选择`, 'error')
      await loadResumes()
    } else if (e.status !== 401) {
      error.value = e.message || `${label.value}读取失败`
    }
  } finally {
    loadingDetail.value = false
  }
}

async function loadPreview() {
  if (!resumeId.value || !versionValue.value) return
  previewLoading.value = true
  previewError.value = ''
  try {
    if (
      detail.value &&
      versionValue.value === detail.value.current_version &&
      detail.value.text_content
    ) {
      previewText.value = detail.value.text_content
    } else {
      const data = await api.getResumeVersion(resumeId.value, versionValue.value)
      previewText.value = data.version.text_content || ''
    }
  } catch (e) {
    if (e.status !== 401) previewError.value = e.message || '提取文本加载失败，请重试'
  } finally {
    previewLoading.value = false
  }
}

function onResumeChange(id) {
  error.value = ''
  showText.value = false
  previewText.value = ''
  previewError.value = ''
  if (!id) {
    detail.value = null
    update('', null)
    return
  }
  if (detail.value && detail.value.id !== id) detail.value = null
  const item = resumes.value.find((entry) => entry.id === id)
  update(id, item ? item.current_version : null)
}

function onVersionChange(version) {
  update(resumeId.value, version)
}

function toggleText() {
  showText.value = !showText.value
  if (showText.value) loadPreview()
}

function pickFile(mode) {
  if (busy.value) return
  error.value = ''
  fileMode.value = mode
  fileInput.value?.click()
}

async function onFilePicked(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  error.value = ''
  const ext = file.name.includes('.')
    ? file.name.split('.').pop().toLowerCase()
    : ''
  if (!limits.value.extensions.includes(ext)) {
    error.value = '仅支持 PDF、Word（.docx）、TXT、Markdown 文件'
    return
  }
  if (file.size > limits.value.max_bytes) {
    error.value = `${label.value}文件不能超过 ${maxSizeLabel.value}`
    return
  }
  const mode = fileMode.value
  uploading.value = mode
  try {
    if (mode === 'version' && resumeId.value) {
      const data = await api.uploadResumeVersion(resumeId.value, file)
      const updated = data.resume
      await loadResumes()
      detail.value = updated
      showText.value = false
      previewText.value = ''
      update(updated.id, updated.current_version)
      notify(`已上传新版本 v${updated.current_version}，并设为当前版本`)
    } else {
      const data = await api.uploadResume(file, '', docKind.value)
      const created = data.resume
      await loadResumes()
      detail.value = created
      showText.value = false
      previewText.value = ''
      update(created.id, created.current_version)
      notify(`已上传「${created.name}」并提取 ${created.current.text_chars} 字`)
    }
  } catch (e) {
    if (e.status !== 401) error.value = e.message || '上传失败，请稍后重试'
  } finally {
    uploading.value = ''
  }
}

async function onLibraryChanged() {
  await loadResumes()
  if (!resumeId.value) return
  if (!resumes.value.some((item) => item.id === resumeId.value)) {
    detail.value = null
    update('', null)
    return
  }
  await loadDetail(resumeId.value)
  if (detail.value?.current_version) {
    update(resumeId.value, detail.value.current_version)
  }
  if (showText.value) await loadPreview()
}

watch(resumeId, (id) => {
  showText.value = false
  previewText.value = ''
  previewError.value = ''
  if (!id) {
    detail.value = null
    return
  }
  if (!detail.value || detail.value.id !== id) detail.value = null
  loadDetail(id)
})

watch(versionValue, () => {
  if (showText.value) loadPreview()
})

onMounted(async () => {
  await loadResumes()
  if (resumeId.value) await loadDetail(resumeId.value)
})
</script>

<template>
  <div class="resume-picker">
    <div class="resume-pick-row">
      <AppSelect
        :model-value="resumeId"
        :options="resumeOptions"
        :placeholder="loadingList ? `正在加载${label}…` : `不使用${label}`"
        :aria-label="`选择已上传的${label}`"
        :disabled="busy || loadingList"
        @update:model-value="onResumeChange"
      />
      <AppButton variant="ghost" :disabled="busy" @click="pickFile('new')">
        {{ uploading === 'new' ? '解析中…' : `上传${label}` }}
      </AppButton>
    </div>

    <div class="resume-meta-row">
      <span class="form-hint">
        支持 {{ extLabel }}，单个文件 ≤ {{ maxSizeLabel }}；{{ label }}源文件会保留，可随时下载与切换版本
      </span>
      <button type="button" class="link-btn" :disabled="busy" @click="libraryOpen = true">
        {{ label }}库（{{ resumes.length }}）
      </button>
    </div>

    <p v-if="error" class="form-error">{{ error }}</p>

    <div v-if="selected" class="resume-card">
      <div class="resume-card-top">
        <div class="resume-file">
          <svg
            class="resume-file-icon"
            viewBox="0 0 24 24"
            width="15"
            height="15"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
            <path d="M14 3v5h5M9 13h6M9 17h4" />
          </svg>
          <div class="resume-file-main">
            <span class="resume-file-name">
              {{ currentInfo?.filename || selected.current.filename }}
            </span>
            <span class="resume-file-meta">
              v{{ versionValue }} · {{ formatBytes(currentInfo?.size_bytes) }} · 已提取
              {{ currentInfo?.text_chars ?? 0 }} 字
              <template v-if="currentInfo?.truncated">
                （超出 {{ limits.max_text_chars }} 字已截断）
              </template>
              <template v-if="loadingDetail"> · 读取中…</template>
            </span>
          </div>
        </div>
        <AppButton variant="ghost" size="sm" :disabled="busy" @click="pickFile('version')">
          {{ uploading === 'version' ? '上传中…' : '上传新版本' }}
        </AppButton>
      </div>

      <div v-if="versionsList.length > 1" class="resume-version-row">
        <span class="resume-version-label">使用版本</span>
        <div class="resume-version-select">
          <AppSelect
            :model-value="versionValue"
            :options="versionOptions"
            :aria-label="`${label}版本`"
            :disabled="busy"
            @update:model-value="onVersionChange"
          />
        </div>
      </div>

      <div class="resume-card-actions">
        <button
          type="button"
          class="link-btn"
          :aria-expanded="showText"
          @click="toggleText"
        >
          {{ showText ? '收起提取文本' : '查看提取文本' }}
          <span class="link-caret" :class="{ open: showText }">▾</span>
        </button>
        <span v-if="previewLoading" class="form-hint">正在读取…</span>
      </div>

      <template v-if="showText">
        <p v-if="previewError" class="form-error">{{ previewError }}</p>
        <pre v-else class="resume-text">{{ previewText || '（暂无文本）' }}</pre>
      </template>
    </div>

    <input
      ref="fileInput"
      class="file-hidden"
      type="file"
      :accept="acceptAttr"
      @change="onFilePicked"
    />

    <ResumeLibraryModal
      v-if="libraryOpen"
      :kind="docKind"
      @close="libraryOpen = false"
      @changed="onLibraryChanged"
    />
  </div>
</template>

<style scoped>
.resume-picker {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.resume-pick-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
}

.resume-meta-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 4px 12px;
}

.resume-meta-row .link-btn {
  font-size: 12.5px;
}

.link-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
  text-decoration: none;
}

.resume-card {
  display: flex;
  flex-direction: column;
  gap: 9px;
  padding: 10px 12px;
  border: 1px solid var(--rule);
  border-radius: var(--radius);
  background: var(--sheet-2);
}

.resume-card-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.resume-file {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  min-width: 0;
}

.resume-file-icon {
  flex: none;
  margin-top: 2px;
  color: var(--pen);
}

.resume-file-main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.resume-file-name {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.45;
  color: var(--ink);
  overflow-wrap: anywhere;
}

.resume-file-meta {
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.resume-version-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.resume-version-label {
  flex: none;
  font-size: 12px;
  color: var(--muted);
}

.resume-version-select {
  flex: 1;
  min-width: 0;
}

.resume-card-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 22px;
}

.resume-text {
  max-height: 190px;
  margin: 0;
  padding: 10px 12px;
  overflow-y: auto;
  border: 1px solid var(--rule);
  border-radius: var(--radius-sm);
  background: var(--sheet);
  font-family: var(--font-sans);
  font-size: 12.5px;
  line-height: 1.72;
  color: var(--ink-2);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.file-hidden {
  display: none;
}

@media (max-width: 720px) {
  .resume-pick-row {
    grid-template-columns: minmax(0, 1fr);
  }

  .resume-card-top {
    flex-direction: column;
  }
}
</style>
