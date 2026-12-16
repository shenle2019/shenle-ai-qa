<script setup>
import { onMounted, ref, computed } from 'vue'
import { withBase } from 'vitepress'

const props = defineProps({
  src: { type: String, default: '/perf-lab/summary.json' }
})

const data = ref(null)
const state = ref('loading')

onMounted(async () => {
  try {
    const res = await fetch(withBase(props.src), { cache: 'no-store' })
    if (!res.ok) throw new Error('HTTP ' + res.status)
    data.value = await res.json()
    state.value = data.value ? 'ready' : 'empty'
  } catch (e) {
    state.value = 'empty'
  }
})

const totals = computed(() => (data.value ? data.value.totals : null))
const rows = computed(() => (data.value && data.value.per_endpoint ? data.value.per_endpoint : []))
const gate = computed(() => (data.value && data.value.gate ? data.value.gate : null))
const maxP95 = computed(() => Math.max(1, ...rows.value.map(r => r.p95_ms || 0)))

function pct(v) {
  return (Number(v || 0) * 100).toFixed(1) + '%'
}
function barWidth(v) {
  return Math.min(100, Math.round(((v || 0) / maxP95.value) * 100)) + '%'
}
</script>

<template>
  <div class="perf-report">
    <p v-if="state === 'loading'" class="perf-empty">加载中…</p>
    <p v-else-if="state === 'empty'" class="perf-empty">还没有执行结果。</p>
    <template v-else>
      <div class="perf-head">
        <span class="perf-badge" :class="gate && gate.ok ? 'ok' : 'fail'">
          {{ gate && gate.ok ? '门禁通过' : '门禁未通过' }}
        </span>
        <span class="perf-meta">{{ data.name }} · {{ data.generated_at }}</span>
      </div>
      <ul v-if="gate && !gate.ok" class="perf-fail">
        <li v-for="(f, i) in gate.failures" :key="i">{{ f }}</li>
      </ul>
      <div class="perf-cards">
        <div class="perf-card"><b>{{ totals.requests }}</b><span>请求数</span></div>
        <div class="perf-card"><b>{{ totals.failures }}</b><span>失败数</span></div>
        <div class="perf-card"><b>{{ pct(totals.error_rate) }}</b><span>错误率</span></div>
        <div class="perf-card"><b>{{ totals.p95_ms }} ms</b><span>p95</span></div>
        <div class="perf-card"><b>{{ totals.rps }}</b><span>RPS</span></div>
      </div>
      <table class="perf-table">
        <thead>
          <tr><th>接口</th><th>请求</th><th>失败</th><th>p50</th><th>p95</th><th>p99</th><th>RPS</th><th>p95 对比</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in rows" :key="r.name">
            <td><code>{{ r.name }}</code></td>
            <td>{{ r.requests }}</td>
            <td>{{ r.failures }}</td>
            <td>{{ r.p50_ms }} ms</td>
            <td>{{ r.p95_ms }} ms</td>
            <td>{{ r.p99_ms }} ms</td>
            <td>{{ Number(r.rps).toFixed(2) }}</td>
            <td><span class="perf-bar"><i :style="{ width: barWidth(r.p95_ms) }"></i></span></td>
          </tr>
        </tbody>
      </table>
      <p class="perf-note">数据来自本机 Locust 真实执行，结果文件为 <code>site/public/perf-lab/summary.json</code>。</p>
    </template>
  </div>
</template>

<style scoped>
.perf-report { border: 1px solid var(--vp-c-divider); border-radius: 10px; padding: 16px 18px; margin: 16px 0; }
.perf-empty { color: var(--vp-c-text-2); margin: 0; }
.perf-head { display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }
.perf-badge { padding: 2px 10px; border-radius: 999px; font-size: 13px; font-weight: 600; }
.perf-badge.ok { background: rgba(77, 124, 15, 0.12); color: #3f6b0c; }
.perf-badge.fail { background: rgba(200, 40, 40, 0.12); color: #a12a2a; }
.perf-meta { color: var(--vp-c-text-2); font-size: 13px; }
.perf-fail { color: #a12a2a; margin: 0 0 10px; }
.perf-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 10px; margin: 10px 0 16px; }
.perf-card { border: 1px solid var(--vp-c-divider); border-radius: 8px; padding: 10px 12px; }
.perf-card b { display: block; font-size: 20px; }
.perf-card span { color: var(--vp-c-text-2); font-size: 12px; }
.perf-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.perf-table th, .perf-table td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--vp-c-divider); }
.perf-bar { display: inline-block; width: 100px; height: 8px; background: var(--vp-c-bg-soft); border-radius: 4px; overflow: hidden; }
.perf-bar i { display: block; height: 100%; background: #4d7c0f; }
.perf-note { color: var(--vp-c-text-2); font-size: 12px; margin: 12px 0 0; }
</style>
