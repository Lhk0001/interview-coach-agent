<script setup>
import { computed, nextTick, ref } from 'vue'

/**
 * 标签选择：少量选项（3~6 个）的单选标签组，如面试类型。
 * 比下拉更直观、比分段更宽松（可换行）；语义为 radiogroup，方向键切换。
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
  <div class="chips" role="radiogroup" :aria-label="ariaLabel || undefined">
    <button
      v-for="(item, index) in items"
      :key="item.value"
      :ref="(el) => setButton(index, el)"
      type="button"
      role="radio"
      class="chip"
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
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding-top: 2px;
}

.chip {
  padding: 5px 12px;
  border: 1px solid var(--rule);
  border-radius: var(--radius);
  background: var(--sheet);
  font-size: 13px;
  color: var(--ink-2);
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}

.chip:hover:not(:disabled) {
  border-color: var(--rule-strong);
  color: var(--ink);
}

.chip.active {
  background: var(--pen);
  border-color: var(--pen);
  color: #fff;
}
</style>
