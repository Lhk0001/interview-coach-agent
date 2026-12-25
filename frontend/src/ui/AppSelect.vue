<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'

/**
 * 下拉选择器：替代原生 <select>，弹出层可被完整设计，
 * 支持键盘操作、typeahead、点击外部关闭与 ARIA combobox 语义。
 * 选项：字符串，或 { value, label, desc? }
 */
const props = defineProps({
  modelValue: { type: [String, Number], default: '' },
  options: { type: Array, required: true },
  placeholder: { type: String, default: '请选择' },
  disabled: { type: Boolean, default: false },
  ariaLabel: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue', 'change'])

const id = useId()
const listboxId = `${id}-listbox`
const optId = (index) => `${id}-opt-${index}`

const items = computed(() =>
  props.options.map((item) =>
    typeof item === 'object' && item !== null
      ? {
          value: item.value,
          label: item.label ?? String(item.value),
          desc: item.desc || '',
        }
      : { value: item, label: String(item), desc: '' },
  ),
)

const selectedIndex = computed(() => items.value.findIndex((item) => item.value === props.modelValue))
const selectedOption = computed(() => items.value[selectedIndex.value] || null)

const triggerRef = ref(null)
const panelRef = ref(null)
const open = ref(false)
const activeIndex = ref(-1)
const panelStyle = ref({})

let typeBuffer = ''
let typeTimer = 0

function place() {
  const trigger = triggerRef.value
  if (!trigger) return
  const rect = trigger.getBoundingClientRect()
  const gap = 6
  const margin = 8
  const width = Math.min(Math.max(rect.width, 240), Math.min(420, window.innerWidth - margin * 2))
  const left = Math.min(Math.max(rect.left, margin), window.innerWidth - width - margin)
  const panel = panelRef.value
  const height = panel ? panel.offsetHeight : 0
  let top = rect.bottom + gap
  if (panel && top + height > window.innerHeight - margin && rect.top - gap - height > margin) {
    top = rect.top - gap - height
  }
  panelStyle.value = { left: `${Math.round(left)}px`, top: `${Math.round(top)}px`, width: `${Math.round(width)}px` }
}

function onDocPointerDown(event) {
  const target = event.target
  if (triggerRef.value?.contains(target)) return
  if (panelRef.value?.contains(target)) return
  close()
}

function onWindowResize() {
  place()
}

function bindListeners() {
  document.addEventListener('mousedown', onDocPointerDown, true)
  window.addEventListener('resize', onWindowResize)
  window.addEventListener('scroll', onWindowResize, true)
}

function unbindListeners() {
  document.removeEventListener('mousedown', onDocPointerDown, true)
  window.removeEventListener('resize', onWindowResize)
  window.removeEventListener('scroll', onWindowResize, true)
}

function scrollActiveIntoView() {
  if (activeIndex.value < 0) return
  const el = panelRef.value?.querySelector(`#${CSS.escape(optId(activeIndex.value))}`)
  el?.scrollIntoView({ block: 'nearest' })
}

function openMenu(direction = 1) {
  if (props.disabled || open.value) return
  triggerRef.value?.focus({ preventScroll: true })
  open.value = true
  activeIndex.value =
    selectedIndex.value >= 0
      ? selectedIndex.value
      : direction > 0
        ? 0
        : Math.max(0, items.value.length - 1)
  bindListeners()
  nextTick(() => {
    place()
    scrollActiveIntoView()
  })
}

function close() {
  if (!open.value) return
  open.value = false
  activeIndex.value = -1
  unbindListeners()
}

function toggle() {
  if (open.value) close()
  else openMenu()
}

function setActive(index) {
  const total = items.value.length
  if (!total) return
  activeIndex.value = Math.min(total - 1, Math.max(0, index))
  nextTick(scrollActiveIntoView)
}

function move(delta) {
  const total = items.value.length
  if (!total) return
  const current = activeIndex.value < 0 ? (delta > 0 ? -1 : 0) : activeIndex.value
  setActive((current + delta + total) % total)
}

function choose(index) {
  const item = items.value[index]
  if (!item) return
  const changed = item.value !== props.modelValue
  emit('update:modelValue', item.value)
  if (changed) emit('change', item.value)
  close()
}

function typeahead(char) {
  window.clearTimeout(typeTimer)
  typeBuffer += char.toLowerCase()
  typeTimer = window.setTimeout(() => {
    typeBuffer = ''
  }, 650)
  const total = items.value.length
  if (!total) return
  const start = activeIndex.value >= 0 ? activeIndex.value + 1 : 0
  for (let step = 0; step < total; step += 1) {
    const index = (start + step) % total
    if (items.value[index].label.toLowerCase().startsWith(typeBuffer)) {
      setActive(index)
      return
    }
  }
}

function onKeydown(event) {
  if (props.disabled) return
  const key = event.key
  if (!open.value) {
    if (key === 'ArrowDown' || key === 'ArrowUp' || key === 'Enter' || key === ' ') {
      event.preventDefault()
      openMenu(key === 'ArrowUp' ? -1 : 1)
    }
    return
  }
  switch (key) {
    case 'ArrowDown':
      event.preventDefault()
      move(1)
      break
    case 'ArrowUp':
      event.preventDefault()
      move(-1)
      break
    case 'Home':
      event.preventDefault()
      setActive(0)
      break
    case 'End':
      event.preventDefault()
      setActive(items.value.length - 1)
      break
    case 'Enter':
    case ' ':
      event.preventDefault()
      choose(activeIndex.value)
      break
    case 'Escape':
      event.preventDefault()
      event.stopPropagation()
      close()
      break
    case 'Tab':
      close()
      break
    default:
      if (key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
        event.preventDefault()
        typeahead(key)
      }
  }
}

watch(
  () => props.disabled,
  (disabled) => {
    if (disabled) close()
  },
)

onBeforeUnmount(() => {
  unbindListeners()
  window.clearTimeout(typeTimer)
})
</script>

<template>
  <button
    :id="id"
    ref="triggerRef"
    type="button"
    class="select-trigger"
    :class="{ 'is-open': open, 'is-placeholder': !selectedOption }"
    role="combobox"
    aria-haspopup="listbox"
    :aria-expanded="open"
    :aria-controls="listboxId"
    :aria-activedescendant="open && activeIndex >= 0 ? optId(activeIndex) : undefined"
    :aria-label="ariaLabel || undefined"
    :disabled="disabled"
    @click="toggle"
    @keydown="onKeydown"
  >
    <span class="select-value">{{ selectedOption ? selectedOption.label : placeholder }}</span>
    <svg
      class="select-caret"
      viewBox="0 0 24 24"
      width="14"
      height="14"
      fill="none"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <path d="m6 9 6 6 6-6" />
    </svg>
  </button>

  <Teleport to="body">
    <Transition name="select-pop">
      <div v-if="open" ref="panelRef" class="select-panel" :style="panelStyle">
        <ul :id="listboxId" class="select-list" role="listbox" :aria-label="ariaLabel || undefined" tabindex="-1">
          <li
            v-for="(item, index) in items"
            :id="optId(index)"
            :key="item.value"
            role="option"
            class="select-option"
            :class="{ 'is-active': index === activeIndex, 'is-selected': item.value === modelValue }"
            :aria-selected="item.value === modelValue"
            @mouseenter="activeIndex = index"
            @mousedown.prevent
            @click="choose(index)"
          >
            <span class="select-option-main">
              <span class="select-option-label">{{ item.label }}</span>
              <span v-if="item.desc" class="select-option-desc">{{ item.desc }}</span>
            </span>
            <svg
              v-if="item.value === modelValue"
              class="select-check"
              viewBox="0 0 24 24"
              width="14"
              height="14"
              fill="none"
              stroke="currentColor"
              stroke-width="2.2"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path d="m5 12.5 4.5 4.5L19 7.5" />
            </svg>
          </li>
        </ul>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.select-trigger {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  min-height: 38px;
  padding: 8px 10px;
  border: 1px solid var(--rule);
  border-radius: var(--radius);
  background: var(--sheet);
  font-size: 13.5px;
  line-height: 1.55;
  color: var(--ink);
  text-align: left;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.select-trigger:hover:not(:disabled) {
  border-color: var(--rule-strong);
}

.select-trigger:focus-visible,
.select-trigger.is-open {
  outline: none;
  border-color: var(--pen);
  box-shadow: var(--focus-ring);
}

.select-trigger:disabled {
  background: var(--sheet-2);
  color: var(--muted);
  cursor: not-allowed;
}

.select-trigger.is-placeholder .select-value {
  color: var(--faint);
}

.select-value {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.select-caret {
  flex: none;
  color: var(--muted);
  transition: transform 0.18s var(--ease), color 0.15s ease;
}

.select-trigger.is-open .select-caret {
  color: var(--pen);
  transform: rotate(180deg);
}

.select-panel {
  position: fixed;
  z-index: 80;
  padding: 4px;
  border: 1px solid var(--rule);
  border-radius: var(--radius);
  background: var(--sheet);
  box-shadow: var(--shadow-menu);
}

.select-list {
  display: flex;
  flex-direction: column;
  gap: 1px;
  max-height: 292px;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
  outline: none;
}

.select-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 9px;
  border-radius: var(--radius-sm);
  font-size: 13.5px;
  line-height: 1.45;
  color: var(--ink-2);
  cursor: pointer;
  transition: background-color 0.1s ease, color 0.1s ease;
}

.select-option.is-active {
  background: var(--pen-wash);
  color: var(--ink);
}

.select-option.is-selected {
  color: var(--pen);
  font-weight: 600;
}

.select-option-main {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.select-option-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.select-option-desc {
  font-size: 11.5px;
  font-weight: 400;
  line-height: 1.5;
  color: var(--muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.select-option.is-active .select-option-desc {
  color: var(--ink-2);
}

.select-check {
  flex: none;
  color: var(--pen);
}

.select-pop-enter-active,
.select-pop-leave-active {
  transition: opacity 0.14s ease, transform 0.16s var(--ease);
}

.select-pop-enter-from,
.select-pop-leave-to {
  opacity: 0;
  transform: translateY(-5px) scale(0.985);
}
</style>
