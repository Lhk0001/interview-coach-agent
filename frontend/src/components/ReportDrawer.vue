<script setup>
import { computed } from 'vue'

const props = defineProps({
  report: { type: Object, required: true },
  session: { type: Object, required: true },
  evaluations: { type: Array, default: () => [] },
})
defineEmits(['close', 'restart'])

const dimensions = computed(() => Object.entries(props.report.dimensions || {}))
const evalByIndex = computed(() => {
  const map = {}
  for (const item of props.evaluations) {
    map[item.question_index] = item
  }
  return map
})

const scoreClass = computed(() => {
  const score = props.report.overall_score
  if (score >= 80) return 'high'
  if (score >= 60) return 'mid'
  return 'low'
})

const levelText = computed(() => {
  const score = props.report.overall_score
  if (score >= 85) return '表现优秀'
  if (score >= 70) return '表现良好'
  if (score >= 55) return '基本合格'
  return '仍需加强'
})

function barClass(value) {
  if (value >= 80) return 'high'
  if (value >= 60) return 'mid'
  return 'low'
}
</script>

<template>
  <div class="drawer-mask" @click.self="$emit('close')">
    <aside class="drawer" role="dialog" aria-label="面试复盘报告">
      <header class="drawer-head">
        <div>
          <h2>面试复盘报告</h2>
          <p class="muted">{{ session.title }}</p>
        </div>
        <button type="button" class="icon-btn" aria-label="关闭报告" @click="$emit('close')">
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
            <path d="M6 6l12 12M18 6 6 18" />
          </svg>
        </button>
      </header>

      <div class="drawer-body">
        <section class="report-hero">
          <div class="hero-score" :class="scoreClass">
            <strong>{{ report.overall_score }}</strong>
            <span>综合得分</span>
          </div>
          <div class="hero-info">
            <span class="level-pill" :class="scoreClass">{{ levelText }}</span>
            <div class="tags">
              <span>{{ session.job_role }}</span>
              <span>{{ session.level }}</span>
              <span>{{ session.interview_type }}</span>
              <span>{{ session.difficulty }}</span>
            </div>
            <p class="hero-summary">{{ report.summary }}</p>
          </div>
          <div class="seal-wrap" aria-hidden="true">
            <div class="seal">
              <div>
                <span>已完成</span>
                <small>面试记录</small>
              </div>
            </div>
          </div>
        </section>

        <section class="report-section">
          <h3>能力维度</h3>
          <div class="dims">
            <div v-for="[name, value] in dimensions" :key="name" class="dim">
              <span class="dim-name">{{ name }}</span>
              <div class="dim-track">
                <div class="dim-fill" :class="barClass(value)" :style="{ width: `${value}%` }"></div>
              </div>
              <span class="dim-val">{{ value }}</span>
            </div>
          </div>
        </section>

        <section class="report-section report-two-col">
          <div class="report-card good">
            <h4>核心优势</h4>
            <ul>
              <li v-for="(item, index) in report.strengths" :key="index">{{ item }}</li>
            </ul>
          </div>
          <div class="report-card bad">
            <h4>主要短板</h4>
            <ul>
              <li v-for="(item, index) in report.weaknesses" :key="index">{{ item }}</li>
            </ul>
          </div>
        </section>

        <section class="report-section">
          <h3>改进建议</h3>
          <ol class="suggestions">
            <li v-for="(item, index) in report.suggestions" :key="index">{{ item }}</li>
          </ol>
        </section>

        <section class="report-section">
          <h3>逐题回顾</h3>
          <div
            v-for="item in report.question_summaries"
            :key="item.index"
            class="review-card"
          >
            <div class="review-head">
              <span class="review-index">第 {{ item.index }} 题</span>
              <span class="review-score" :class="barClass(item.score)">{{ item.score }} 分</span>
            </div>
            <p class="review-question">{{ item.question }}</p>
            <p class="review-comment">{{ item.comment }}</p>
            <details
              v-if="evalByIndex[item.index] && evalByIndex[item.index].reference_answer"
              class="ref-answer"
            >
              <summary>查看参考回答要点</summary>
              <p>{{ evalByIndex[item.index].reference_answer }}</p>
            </details>
          </div>
        </section>
      </div>

      <footer class="drawer-foot">
        <a
          class="btn btn-ghost"
          :href="`/api/sessions/${session.id}/report/export`"
          download
          aria-label="导出 Markdown 报告"
        >
          导出 Markdown
        </a>
        <button type="button" class="btn btn-ghost" @click="$emit('close')">关闭</button>
        <button type="button" class="btn btn-primary" @click="$emit('restart')">再来一场</button>
      </footer>
    </aside>
  </div>
</template>
