<script setup>
import { computed } from 'vue'

/**
 * 统一按钮。替代散落的 `class="btn btn-primary ..."` 写法：
 * 变体与尺寸走 props，页面只保留业务语义类名（如 `auth-submit`、`btn-send`）。
 * 默认 type="button"，避免放在 <form> 里误触发提交；提交按钮显式写 type="submit"。
 */
const props = defineProps({
  /** primary 实底主操作；ghost 线框次操作；danger 实底危险；danger-ghost 危险文字按钮 */
  variant: {
    type: String,
    default: 'primary',
    validator: (value) => ['primary', 'ghost', 'danger', 'danger-ghost'].includes(value),
  },
  /** sm 紧凑（表格/内联）｜md 默认｜lg 强调 */
  size: {
    type: String,
    default: 'md',
    validator: (value) => ['sm', 'md', 'lg'].includes(value),
  },
  /** 占满整行 */
  block: { type: Boolean, default: false },
  /** 渲染标签：button（默认）或 a（链接按钮，如导出下载） */
  tag: { type: String, default: 'button' },
  /** 仅 tag="button" 时生效 */
  type: { type: String, default: 'button' },
})

const variantClass = computed(
  () =>
    ({
      primary: 'btn-primary',
      ghost: 'btn-ghost',
      danger: 'btn-danger',
      'danger-ghost': 'btn-ghost danger',
    })[props.variant],
)

const classes = computed(() => [
  variantClass.value,
  props.size !== 'md' ? `btn-${props.size}` : '',
  props.block ? 'btn-block' : '',
])
</script>

<template>
  <component :is="tag" class="btn" :class="classes" :type="tag === 'button' ? type : undefined">
    <slot />
  </component>
</template>

<style scoped>
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid transparent;
  border-radius: var(--radius);
  padding: 8px 14px;
  font-size: 13px;
  font-weight: 500;
  line-height: 1.4;
  text-decoration: none;
  white-space: nowrap;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}

.btn-primary {
  background: var(--pen);
  border-color: var(--pen);
  color: #fff;
}

.btn-primary:hover:not(:disabled) {
  background: var(--pen-strong);
  border-color: var(--pen-strong);
}

.btn-ghost {
  background: var(--sheet);
  border-color: var(--rule);
  color: var(--ink-2);
}

.btn-ghost:hover:not(:disabled) {
  border-color: var(--rule-strong);
  color: var(--ink);
}

.btn-ghost.danger {
  color: var(--fail);
}

.btn-ghost.danger:hover:not(:disabled) {
  border-color: var(--fail-line);
  background: var(--fail-wash);
}

.btn-danger {
  background: var(--fail);
  border-color: var(--fail);
  color: #fff;
}

.btn-danger:hover:not(:disabled) {
  background: var(--seal-fill);
  border-color: var(--seal-fill);
}

.btn-block {
  width: 100%;
}

.btn-sm {
  padding: 5px 10px;
  font-size: 12px;
}

.btn-lg {
  padding: 10px 22px;
  font-size: 14px;
}
</style>
