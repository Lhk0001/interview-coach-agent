<script setup>
import { dismissToast, toasts } from '../ui/feedback'
</script>

<template>
  <Teleport to="body">
    <div class="toast-stack" role="status" aria-live="polite">
      <TransitionGroup name="toast">
        <div v-for="item in toasts" :key="item.id" class="toast-item" :class="item.tone">
          <span class="toast-dot"></span>
          <span class="toast-text">{{ item.message }}</span>
          <button type="button" class="toast-close" aria-label="关闭提示" @click="dismissToast(item.id)">
            ×
          </button>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>
