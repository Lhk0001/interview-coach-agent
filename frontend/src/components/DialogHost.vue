<script setup>
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { closeDialog, dialog } from '../ui/feedback'
import { AppButton } from '../ui'

const formEl = ref(null)
const firstFieldEl = ref(null)

function setFirstField(el) {
  firstFieldEl.value = el
}

function onGlobalKeydown(event) {
  if (event.key === 'Escape' && dialog.open) {
    event.preventDefault()
    cancel()
  }
}

onMounted(() => window.addEventListener('keydown', onGlobalKeydown))
onUnmounted(() => window.removeEventListener('keydown', onGlobalKeydown))

watch(
  () => dialog.open,
  async (open) => {
    if (!open) return
    await nextTick()
    if (dialog.mode === 'form' && firstFieldEl.value) {
      firstFieldEl.value.focus()
      firstFieldEl.value.select?.()
    } else if (formEl.value) {
      formEl.value.querySelector('.dialog-confirm')?.focus()
    }
  },
)

function cancel() {
  closeDialog(dialog.mode === 'confirm' ? false : null)
}

function submit() {
  if (dialog.mode === 'confirm') {
    closeDialog(true)
    return
  }
  const values = {}
  for (const field of dialog.fields) {
    const raw = String(field.value ?? '').trim()
    if (field.required && !raw) {
      dialog.error = field.requiredMessage || `请填写${field.label}`
      return
    }
    if (field.minLength && raw.length < field.minLength) {
      dialog.error = field.minMessage || `${field.label}至少 ${field.minLength} 位`
      return
    }
    values[field.name] = field.type === 'password' ? String(field.value ?? '') : raw
  }
  if (dialog.validate) {
    const message = dialog.validate(values)
    if (message) {
      dialog.error = message
      return
    }
  }
  dialog.error = ''
  closeDialog(values)
}

function onKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault()
    cancel()
  }
}
</script>

<template>
  <Teleport to="body">
    <Transition name="dialog">
      <div v-if="dialog.open" class="dialog-mask" @click.self="cancel" @keydown="onKeydown">
        <form
          ref="formEl"
          class="dialog-card"
          :class="dialog.tone"
          role="dialog"
          aria-modal="true"
          :aria-label="dialog.title"
          @submit.prevent="submit"
        >
          <header class="dialog-head">
            <div class="dialog-icon" :class="dialog.tone">
              <svg v-if="dialog.tone === 'danger'" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M12 9v4M12 17h.01" />
                <path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" />
              </svg>
              <svg v-else viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M12 8v4M12 16h.01" />
                <circle cx="12" cy="12" r="9" />
              </svg>
            </div>
            <div>
              <h3 class="dialog-title">{{ dialog.title }}</h3>
              <p v-if="dialog.message" class="dialog-message">{{ dialog.message }}</p>
            </div>
          </header>

          <div v-if="dialog.mode === 'form'" class="dialog-body">
            <label v-for="(field, index) in dialog.fields" :key="field.name" class="field">
              <span>{{ field.label }}</span>
              <input
                :ref="index === 0 ? setFirstField : undefined"
                v-model="field.value"
                class="field-input"
                :type="field.type"
                :maxlength="field.maxlength"
                :placeholder="field.placeholder"
                :autocomplete="field.type === 'password' ? 'off' : 'off'"
                spellcheck="false"
              />
            </label>
            <p v-if="dialog.error" class="form-error">{{ dialog.error }}</p>
          </div>

          <footer class="dialog-foot">
            <AppButton variant="ghost" @click="cancel">{{ dialog.cancelText }}</AppButton>
            <AppButton
              type="submit"
              class="dialog-confirm"
              :variant="dialog.tone === 'danger' ? 'danger' : 'primary'"
            >
              {{ dialog.confirmText }}
            </AppButton>
          </footer>
        </form>
      </div>
    </Transition>
  </Teleport>
</template>
