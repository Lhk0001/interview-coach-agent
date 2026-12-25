<script setup>
import { computed, nextTick, ref } from 'vue'

/**
 * 分段选择：2~4 个短选项的单选控件（如级别、难度）。
 * 选项一眼可见、一次点击完成；不适用长列表（用 AppSelect）。
 * 键盘：←/→/↑/↓ 切换并选中，Home/End 到首尾；语义为 radiogroup。
 */
const props = defineProps({
  modelValue: { type: [String, Number], default: '' },
  /** 字符串数组，或 { value, label } 数组 */
  options: { type: Array, required: true },
  disabled: { type: Boolean, default: false },
  ariaLabel: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue', 'change'])

const items = computed(() =>
  props.options.map((item) =>
    typeof item === 'object' && item !== null
      ? { value: item.value, label: item.label ?? String(item.value) }
      : { value: item, label: String(item) },
  ),
)

const currentIndex = computed(() => items.value.findIndex((item) => item.value === props.modelValue))
const tabbableIndex = computed(() => (currentIndex.value >= 0 ? currentIndex.value : 0))

const buttons = ref([])
function setButton(index, el) {
  buttons.value[index] = el
}

function select(index) {
  const item = items.value[index]
  if (!item || props.disabled) return
  if (item.value !== props.modelValue) {
    emit('update:modelValue', item.value)
    emit('change', item.value)
  }
  nextTick(() => buttons.value[index]?.focus())
}

function onKeydown(event, index) {
  const total = items.value.length
  let next = -1
  if (event.key === 'ArrowRight' || event.key === 'ArrowDown') next = (index + 1) % total
  else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') next = (index - 1 + total) % total
  else if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = total - 1
  if (next < 0) return
  event.preventDefault()
  select(next)
}
</script>

<template>
  <div class="segmented" role="radiogroup" :aria-label="ariaLabel || undefined">
    <button
      v-for="(item, index) in items"
      :key="item.value"
      :ref="(el) => setButton(index, el)"
      type="button"
      role="radio"
      class="segment"
      :class="{ active: item.value === modelValue }"
      :aria-checked="item.value === modelValue"
      :tabindex="index === tabbableIndex ? 0 : -1"
      :disabled="disabled"
      @click="select(index)"
      @keydown="onKeydown($event, index)"
    >
      {{ item.label }}
    </button>
  </div>
</template>

<style scoped>
.segmented {
  display: inline-flex;
  gap: 2px;
  width: fit-content;
  padding: 2px;
  border: 1px solid var(--rule);
  border-radius: var(--radius);
  background: var(--tray);
}

.segment {
  min-width: 56px;
  padding: 5px 14px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  font-size: 13px;
  line-height: 1.5;
  color: var(--muted);
  transition: background-color 0.15s ease, color 0.15s ease, box-shadow 0.15s ease;
}

.segment:hover:not(:disabled):not(.active) {
  color: var(--ink);
}

.segment.active {
  background: var(--sheet);
  font-weight: 600;
  color: var(--ink);
  box-shadow: var(--shadow-raised), 0 0 0 1px var(--rule);
}

.segment:focus-visible {
  outline: 2px solid var(--pen);
  outline-offset: 1px;
}
</style>
