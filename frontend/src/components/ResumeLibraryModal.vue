<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'
import { confirmAction, notify, promptAction } from '../ui/feedback'
import { AppButton } from '../ui'

/**
 * 简历 / JD 库管理弹窗（由 kind 区分）：查看每份文档的全部版本、下载任意版本的原始源文件、
 * 切换当前版本、上传新版本、重命名与删除。
 */
const props = defineProps({
  kind: { type: String, default: 'resume' }, // 'resume' 简历 | 'jd' 岗位描述
})
const emit = defineEmits(['close', 'changed'])

const label = computed(() => (props.kind === 'jd' ? 'JD' : '简历'))
const resumes = ref([])
const limits = ref({ max_bytes: 5 * 1024 * 1024, extensions: ['pdf', 'docx', 'txt', 'md'] })
const loading = ref(true)
const error = ref('')
const uploadingId = ref('')
const acting = ref(false)
const fileInput = ref(null)
const uploadTarget = ref(null)

const busy = computed(() => !!uploadingId.value || acting.value)
const acceptAttr = computed(() => limits.value.extensions.map((ext) => `.${ext}`).join(','))

function formatBytes(size) {
  const value = Number(size) || 0
  if (value >= 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} MB`
  if (value >= 1024) return `${Math.round(value / 1024)} KB`
  return `${value} B`
}

async function reload() {
  try {
    const data = await api.listResumes(props.kind)
    resumes.value = data.resumes || []
    if (data.limits) limits.value = { ...limits.value, ...data.limits }
    error.value = ''
  } catch (e) {
    if (e.status !== 401) error.value = e.message || `${label.value}库加载失败，请重试`
  } finally {
    loading.value = false
  }
}

function notifyChanged() {
  emit('changed')
}

async function onRename(item) {
  if (busy.value) return
  const result = await promptAction({
    title: `重命名${label.value}`,
    message: `名称用于在新建面试时区分不同${label.value}，不影响已上传的源文件。`,
    fields: [
      {
        name: 'name',
        label: `${label.value}名称`,
        value: item.name,
        maxlength: 60,
        required: true,
        requiredMessage: `${label.value}名称不能为空`,
        placeholder: props.kind === 'jd' ? '例如：后端开发-JD' : '例如：后端开发-张三',
      },
    ],
    confirmText: '保存名称',
  })
  if (!result) return
  acting.value = true
  try {
    await api.renameResume(item.id, result.name.trim())
    await reload()
    notify(`${label.value}已重命名`)
    notifyChanged()
  } catch (e) {
    if (e.status !== 401) notify(e.message || '重命名失败', 'error', 5000)
  } finally {
    acting.value = false
  }
}

async function onDelete(item) {
  if (busy.value) return
  const ok = await confirmAction({
    title: `删除这份${label.value}？`,
    message: `《${item.name}》的 ${item.version_count} 个版本源文件与提取文本将一并删除，不可恢复；已创建的面试记录不受影响。`,
    confirmText: `删除${label.value}`,
    tone: 'danger',
  })
  if (!ok) return
  acting.value = true
  try {
    await api.deleteResume(item.id)
    await reload()
    notify(`${label.value}已删除`)
    notifyChanged()
  } catch (e) {
    if (e.status !== 401) notify(e.message || '删除失败', 'error', 5000)
  } finally {
    acting.value = false
  }
}

async function onSetCurrent(item, version) {
  if (busy.value) return
  acting.value = true
  try {
    await api.setResumeCurrentVersion(item.id, version)
    await reload()
    notify(`已将 v${version} 设为当前版本`)
    notifyChanged()
  } catch (e) {
    if (e.status !== 401) notify(e.message || '切换版本失败', 'error', 5000)
  } finally {
    acting.value = false
  }
}

function pickVersionFile(item) {
  if (busy.value) return
  uploadTarget.value = item.id
  fileInput.value?.click()
}

async function onFilePicked(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  const resumeId = uploadTarget.value
  uploadTarget.value = null
  if (!file || !resumeId) return
  const ext = file.name.includes('.') ? file.name.split('.').pop().toLowerCase() : ''
  if (!limits.value.extensions.includes(ext)) {
    notify('仅支持 PDF、Word（.docx）、TXT、Markdown 文件', 'error', 5000)
    return
  }
  if (file.size > limits.value.max_bytes) {
    notify(`${label.value}文件不能超过 ${formatBytes(limits.value.max_bytes)}`, 'error', 5000)
    return
  }
  uploadingId.value = resumeId
  try {
    const data = await api.uploadResumeVersion(resumeId, file)
    const updated = data.resume
    await reload()
    notify(`已上传新版本 v${updated.current_version}，并设为当前版本`)
    notifyChanged()
  } catch (e) {
    if (e.status !== 401) notify(e.message || '上传失败，请稍后重试', 'error', 5000)
  } finally {
    uploadingId.value = ''
  }
}

onMounted(reload)
</script>

<template>
  <Teleport to="body">
    <div
      class="modal-mask"
      role="dialog"
      aria-modal="true"
      aria-labelledby="resume-library-title"
      @click.self="!busy && emit('close')"
    >
      <div class="modal-card resume-library-card">
        <div class="modal-head">
          <div>
            <h3 id="resume-library-title">{{ label }}库</h3>
            <p class="muted">
              每份{{ label }}保留全部历史版本的源文件，可随时下载、切换当前版本或上传新版本
            </p>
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
          <p v-if="error" class="form-error">{{ error }}</p>
          <p v-if="loading" class="library-empty">正在加载{{ label }}库…</p>
          <p v-else-if="!resumes.length" class="library-empty">
            还没有上传过{{ label }}。关闭本窗口后，在「{{ label }}」一栏点击「上传{{ label }}」即可上传
            PDF / DOCX / TXT / MD 文件。
          </p>
          <ul v-else class="library-list">
            <li v-for="item in resumes" :key="item.id" class="library-item">
              <div class="library-item-head">
                <div class="library-item-title">
                  <strong>{{ item.name }}</strong>
                  <span class="library-badge">当前 v{{ item.current_version }}</span>
                  <span class="library-item-meta">
                    {{ item.version_count }} 个版本 · 更新于 {{ item.updated_at }}
                  </span>
                </div>
                <AppButton
                  variant="ghost"
                  size="sm"
                  :disabled="busy"
                  @click="pickVersionFile(item)"
                >
                  {{ uploadingId === item.id ? '上传中…' : '上传新版本' }}
                </AppButton>
              </div>

              <ul class="library-versions">
                <li
                  v-for="ver in item.versions"
                  :key="ver.version"
                  class="library-version"
                  :class="{ current: ver.is_current }"
                >
                  <div class="library-version-main">
                    <span class="library-version-tag mono">v{{ ver.version }}</span>
                    <span class="library-version-name">{{ ver.filename }}</span>
                    <span v-if="ver.is_current" class="library-current-tag">当前版本</span>
                  </div>
                  <span class="library-version-meta">
                    {{ formatBytes(ver.size_bytes) }} · {{ ver.text_chars }} 字 · {{ ver.created_at }}
                  </span>
                  <div class="library-version-actions">
                    <AppButton
                      tag="a"
                      variant="ghost"
                      size="sm"
                      :href="api.resumeDownloadUrl(item.id, ver.version)"
                      download
                    >
                      下载源文件
                    </AppButton>
                    <AppButton
                      v-if="!ver.is_current"
                      variant="ghost"
                      size="sm"
                      :disabled="busy"
                      @click="onSetCurrent(item, ver.version)"
                    >
                      设为当前
                    </AppButton>
                  </div>
                </li>
              </ul>

              <div class="library-item-foot">
                <AppButton variant="ghost" size="sm" :disabled="busy" @click="onRename(item)">
                  重命名
                </AppButton>
                <AppButton
                  variant="danger-ghost"
                  size="sm"
                  :disabled="busy"
                  @click="onDelete(item)"
                >
                  删除{{ label }}
                </AppButton>
              </div>
            </li>
          </ul>
        </div>

        <div class="modal-foot">
          <AppButton variant="ghost" :disabled="busy" @click="emit('close')">关闭</AppButton>
        </div>

        <input
          ref="fileInput"
          class="file-hidden"
          type="file"
          :accept="acceptAttr"
          @change="onFilePicked"
        />
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.resume-library-card {
  width: min(680px, 100%);
}

.library-empty {
  margin: 0;
  padding: 22px 12px;
  text-align: center;
  font-size: 13px;
  line-height: 1.7;
  color: var(--muted);
}

.library-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.library-item {
  display: flex;
  flex-direction: column;
  gap: 9px;
  padding: 12px;
  border: 1px solid var(--rule);
  border-radius: var(--radius);
  background: var(--sheet-2);
}

.library-item-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.library-item-title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
  min-width: 0;
}

.library-item-title strong {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink);
  overflow-wrap: anywhere;
}

.library-badge {
  padding: 1px 6px;
  border: 1px solid var(--pen-line);
  border-radius: var(--radius-sm);
  background: var(--pen-wash);
  font-size: 11px;
  font-weight: 500;
  line-height: 1.6;
  color: var(--pen);
  white-space: nowrap;
}

.library-item-meta {
  width: 100%;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.library-versions {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.library-version {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 2px 10px;
  align-items: center;
  padding: 8px 10px;
  border: 1px solid var(--rule);
  border-radius: var(--radius-sm);
  background: var(--sheet);
}

.library-version.current {
  border-color: var(--pen-line);
}

.library-version-main {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.library-version-tag {
  flex: none;
  padding: 0 5px;
  border-radius: var(--radius-sm);
  background: var(--tray);
  font-size: 11px;
  font-weight: 600;
  line-height: 1.7;
  color: var(--ink-2);
}

.library-version.current .library-version-tag {
  background: var(--pen);
  color: #fff;
}

.library-version-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12.5px;
  color: var(--ink);
}

.library-current-tag {
  flex: none;
  font-size: 11px;
  font-weight: 600;
  color: var(--pen);
}

.library-version-meta {
  grid-column: 1;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.library-version-actions {
  grid-column: 2;
  grid-row: 1 / span 2;
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px;
}

.library-item-foot {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
  padding-top: 2px;
}

.file-hidden {
  display: none;
}

@media (max-width: 560px) {
  .library-version {
    grid-template-columns: minmax(0, 1fr);
  }

  .library-version-actions {
    grid-column: 1;
    grid-row: auto;
    justify-content: flex-start;
    margin-top: 4px;
  }

  .library-item-head {
    flex-direction: column;
  }
}
</style>
