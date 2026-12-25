<script setup>
import { computed } from 'vue'

const props = defineProps({
  evaluation: { type: Object, required: true },
})

const dimensionEntries = computed(() => Object.entries(props.evaluation.dimensions || {}))

const scoreClass = computed(() => {
  const score = props.evaluation.score
  if (score >= 80) return 'high'
  if (score >= 60) return 'mid'
  return 'low'
})

function barClass(value) {
  if (value >= 80) return 'high'
  if (value >= 60) return 'mid'
  return 'low'
}
</script>

<template>
  <div class="eval-card">
    <div class="eval-head">
      <div class="eval-title">
        <span class="eval-label">本题评分</span>
        <strong class="eval-score" :class="scoreClass">
          {{ evaluation.score }}<small>分</small>
        </strong>
      </div>
      <span class="verdict" :class="evaluation.verdict">
        <i></i>{{ evaluation.verdict === 'followup' ? '继续追问' : '本题通过' }}
      </span>
    </div>

    <div class="dims">
      <div v-for="[name, value] in dimensionEntries" :key="name" class="dim">
        <span class="dim-name">{{ name }}</span>
        <div class="dim-track">
          <div class="dim-fill" :class="barClass(value)" :style="{ width: `${value}%` }"></div>
        </div>
        <span class="dim-val">{{ value }}</span>
      </div>
    </div>

    <div class="eval-grid">
      <div class="eval-block good">
        <h5>亮点</h5>
        <ul>
          <li v-for="(item, index) in evaluation.strengths" :key="index">{{ item }}</li>
        </ul>
      </div>
      <div class="eval-block bad">
        <h5>不足</h5>
        <ul>
          <li v-for="(item, index) in evaluation.weaknesses" :key="index">{{ item }}</li>
        </ul>
      </div>
    </div>

    <details v-if="evaluation.reference_answer" class="ref-answer">
      <summary>查看参考回答要点</summary>
      <p>{{ evaluation.reference_answer }}</p>
    </details>
  </div>
</template>
