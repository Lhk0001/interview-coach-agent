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
  <div class="card history">
    <h3 class="card-title">历史面试 <span class="count">{{ total }}</span></h3>

    <input
      v-model="query"
      class="history-search"
      type="search"
      placeholder="搜索标题 / 岗位 / 类型…"
      aria-label="搜索历史面试"
      @input="onSearchInput"
    />

    <p v-if="!sessions.length" class="muted">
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
        <div class="history-main">
          <span class="history-title">{{ item.title }}</span>
          <span class="history-meta">
            {{ item.level }} · {{ item.difficulty }} · {{ item.max_questions }} 题 ·
            {{ statusText(item.status) }}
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
            ✎
          </button>
          <button
            type="button"
            class="icon-btn"
            title="删除记录"
            aria-label="删除记录"
            @click.stop="emit('delete', item.id)"
          >
            ×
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
