<script setup>
defineProps({
  sessions: { type: Array, default: () => [] },
  activeId: { type: String, default: '' },
})
defineEmits(['open', 'delete'])

function statusText(status) {
  if (status === 'finished') return '已完成'
  if (status === 'ongoing') return '进行中'
  return '未开始'
}
</script>

<template>
  <div class="card history">
    <h3 class="card-title">历史面试 <span class="count">{{ sessions.length }}</span></h3>
    <p v-if="!sessions.length" class="muted">还没有面试记录，先开始一场吧。</p>
    <ul v-else class="history-list">
      <li
        v-for="item in sessions"
        :key="item.id"
        class="history-item"
        :class="{ active: item.id === activeId, finished: item.status === 'finished' }"
        @click="$emit('open', item.id)"
      >
        <div class="history-main">
          <span class="history-title">{{ item.title }}</span>
          <span class="history-meta">
            {{ item.level }} · {{ item.difficulty }} · {{ item.max_questions }} 题 ·
            {{ statusText(item.status) }}
          </span>
          <span class="history-time">{{ item.updated_at }}</span>
        </div>
        <button
          type="button"
          class="icon-btn"
          title="删除记录"
          aria-label="删除记录"
          @click.stop="$emit('delete', item.id)"
        >
          ×
        </button>
      </li>
    </ul>
  </div>
</template>
