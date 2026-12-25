import { reactive } from 'vue'

/** 全局对话框状态（确认框 / 表单输入框），由 DialogHost 渲染 */
export const dialog = reactive({
  open: false,
  mode: 'confirm', // 'confirm' | 'form'
  title: '',
  message: '',
  tone: 'default', // 'default' | 'danger'
  confirmText: '确定',
  cancelText: '取消',
  fields: [],
  error: '',
  validate: null,
  resolve: null,
})

function openDialog(options) {
  return new Promise((resolve) => {
    dialog.open = true
    dialog.mode = options.mode || 'confirm'
    dialog.title = options.title || ''
    dialog.message = options.message || ''
    dialog.tone = options.tone || 'default'
    dialog.confirmText = options.confirmText || '确定'
    dialog.cancelText = options.cancelText || '取消'
    dialog.fields = (options.fields || []).map((field) => ({
      type: 'text',
      placeholder: '',
      maxlength: 120,
      value: '',
      ...field,
    }))
    dialog.validate = options.validate || null
    dialog.error = ''
    dialog.resolve = resolve
  })
}

/** 确认框：确定返回 true，取消返回 false */
export function confirmAction(options) {
  return openDialog({ ...options, mode: 'confirm' })
}

/**
 * 表单输入框：确定返回 { [name]: value }，取消返回 null
 * fields: [{ name, label, type?, placeholder?, value?, required?, requiredMessage?, minLength?, minMessage?, maxlength? }]
 * validate?: (values) => string | null  返回非空字符串表示校验失败
 */
export function promptAction(options) {
  return openDialog({ ...options, mode: 'form' })
}

export function closeDialog(result) {
  const resolver = dialog.resolve
  dialog.open = false
  dialog.resolve = null
  dialog.error = ''
  if (resolver) resolver(result)
}

/* ------------------------------ Toast ------------------------------ */

export const toasts = reactive([])
let toastSeq = 0

export function dismissToast(id) {
  const index = toasts.findIndex((item) => item.id === id)
  if (index > -1) toasts.splice(index, 1)
}

export function notify(message, tone = 'success', duration = 3200) {
  if (!message) return
  const id = ++toastSeq
  toasts.push({ id, message, tone })
  if (toasts.length > 4) toasts.shift()
  window.setTimeout(() => dismissToast(id), duration)
}
