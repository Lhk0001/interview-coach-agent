<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  sessions: { type: Array, default: () => [] },
  activeId: { type: String, default: '' },
  total: { type: Number, default: 0 },
  page: { type: Number, default: 1 },
  pageSize: { type: Number, default: 20 },
})
const emit = defineEmits(['open', 'delete', 'rename', 'search', 'page'])

const query = ref('')
let searchTimer = null

const totalPages = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)))

function onSearchInput() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    emit('search', query.value.trim())
  }, 300)
}

function statusText(status) {
  if (status === 'finished') return '已完成'
  if (status === 'ongoing') return '进行中'
  return '未开始'
}
</script>

<template>
  <div class="history">
    <div class="card-head">
      <h3 class="card-title">历史面试</h3>
      <span class="count">{{ total }}</span>
    </div>

    <div class="history-search-wrap">
      <svg class="history-search-icon" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
        <circle cx="11" cy="11" r="7" />
        <path d="m20 20-3.2-3.2" />
      </svg>
      <input
        v-model="query"
        class="history-search"
        type="search"
        placeholder="搜索标题 / 岗位 / 类型…"
        aria-label="搜索历史面试"
        @input="onSearchInput"
      />
    </div>

    <p v-if="!sessions.length" class="history-empty">
      {{ query ? '没有匹配的面试记录。' : '还没有面试记录，先开始一场吧。' }}
    </p>
    <ul v-else class="history-list">
      <li
        v-for="item in sessions"
        :key="item.id"
        class="history-item"
        :class="{ active: item.id === activeId, finished: item.status === 'finished' }"
        @click="emit('open', item.id)"
      >
        <span class="history-dot" :class="item.status"></span>
        <div class="history-main">
          <span class="history-title">{{ item.title }}</span>
          <span class="history-meta">
            <span>{{ item.level }}</span>
            <span>{{ item.difficulty }}</span>
            <span>{{ item.max_questions }} 题</span>
            <span>{{ statusText(item.status) }}</span>
          </span>
          <span class="history-time">{{ item.updated_at }}</span>
        </div>
        <div class="history-actions">
          <button
            type="button"
            class="icon-btn"
            title="重命名"
            aria-label="重命名"
            @click.stop="emit('rename', item)"
          >
            <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M12 20h9" />
              <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" />
            </svg>
          </button>
          <button
            type="button"
            class="icon-btn danger"
            title="删除记录"
            aria-label="删除记录"
            @click.stop="emit('delete', item.id)"
          >
            <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v5M14 11v5" />
            </svg>
          </button>
        </div>
      </li>
    </ul>

    <div v-if="totalPages > 1" class="history-pager">
      <button
        type="button"
        class="pager-btn"
        :disabled="page <= 1"
        @click="emit('page', page - 1)"
      >
        上一页
      </button>
      <span class="pager-info">{{ page }} / {{ totalPages }}</span>
      <button
        type="button"
        class="pager-btn"
        :disabled="page >= totalPages"
        @click="emit('page', page + 1)"
      >
        下一页
      </button>
    </div>
  </div>
</template>
