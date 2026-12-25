<script setup lang="ts">
import { computed, onScopeDispose, ref, watch } from 'vue'
import type { VolumeWarningItem } from '@/api/types'
import { useSequentialCarousel } from '@/composables/useSequentialCarousel'
import { warningGradeColor } from './warningPalette'

const props = defineProps<{
  items: VolumeWarningItem[]; country: string; keyword?: string; scopeLabel?: string; cutoff?: string | null
  loading: boolean; error?: string | null; scopeKey: string; hideScope?: boolean; emptyText?: string; errorText?: string
}>()
const alerts = computed(() => props.items
  .filter(item => !props.keyword || item.keyword === props.keyword)
  .flatMap(item => item.forecast.filter(point => (point.warning_grade ?? 0) >= 2 && !!props.cutoff && point.date > props.cutoff)
    .map(point => ({ ...point, keyword: item.keyword, place: item.country_name || props.country })))
  .sort((a, b) => a.date.localeCompare(b.date) || (b.warning_grade ?? 0) - (a.warning_grade ?? 0)
    || a.place.localeCompare(b.place, 'zh-CN') || a.keyword.localeCompare(b.keyword, 'zh-CN')))
const viewport = ref<HTMLElement>()
const capacity = ref(3)
let viewportObserver: ResizeObserver | undefined
watch(viewport, element => {
  viewportObserver?.disconnect()
  if (!element || typeof ResizeObserver === 'undefined') return
  const measure = () => { capacity.value = Math.max(1, Math.ceil(element.clientHeight / 76)) }
  measure()
  viewportObserver = new ResizeObserver(measure)
  viewportObserver.observe(element)
}, { flush: 'post' })
onScopeDispose(() => viewportObserver?.disconnect())
const { index, moving, hovered, focused, active, trackItems, move } = useSequentialCarousel(alerts, {
  enabled: () => !props.loading && !props.error, scope: () => props.scopeKey,
  capacity: () => capacity.value,
})
const hasForecast = computed(() => props.items.some(item => (!props.keyword || item.keyword === props.keyword)
  && item.forecast.some(point => !!props.cutoff && point.date > props.cutoff && point.warning_grade != null)))
const status = computed(() => props.loading ? '正在读取预警' : props.error ? props.errorText || '预警读取失败'
  : props.emptyText || (hasForecast.value ? '当前筛选暂无预警' : '暂无可用预测'))
</script>

<template>
  <aside class="warning-carousel" :class="{ 'has-warning': active }" :style="{ '--warning-tone': warningGradeColor(active?.warning_grade) }"
    role="region" aria-label="筛选预警轮播" aria-roledescription="轮播" :aria-busy="loading" tabindex="0"
    @mouseenter="hovered = true" @mouseleave="hovered = false" @focusin="focused = true" @focusout="focused = false">
    <header><h3>预警轮播</h3><span v-if="cutoff" class="as-of num">截至 {{ cutoff }}</span></header>
    <div v-if="!hideScope" class="scope"><span>{{ country }}</span><i>/</i><span>{{ keyword || scopeLabel || '全部病原与症状' }}</span></div>
    <div class="grade-guide" aria-label="预警等级"><span v-for="grade in 5" :key="grade" :style="{ '--tone': warningGradeColor(grade) }"><i></i>{{ grade }}级</span></div>
    <div v-if="active" ref="viewport" class="warning-viewport">
      <div class="warning-track" :class="{ 'is-moving': moving }">
        <div v-for="{ item, slot, current, buffer } in trackItems" :key="slot" class="warning-slot" :aria-hidden="buffer || undefined">
          <article class="warning-content" :class="{ 'is-current': current && !buffer }" :style="{ '--tone': warningGradeColor(item.warning_grade) }"
            role="group" :aria-label="`${item.place} · ${item.keyword} · ${item.date} · ${item.warning_grade}级预警`">
            <div class="warning-headline"><span class="warning-icon" aria-hidden="true">!</span><strong class="grade-label">{{ item.warning_grade }}级预警</strong><span class="warning-place">{{ item.place }} · </span><h2 :title="item.keyword">{{ item.keyword }}</h2></div>
            <div class="record-context"><span>预测日期</span><time class="num">{{ item.date }}</time></div>
          </article>
        </div>
      </div>
    </div>
    <div v-else class="quiet-warning" role="status"><span aria-hidden="true">{{ loading ? '·' : error && !errorText ? '!' : '—' }}</span><strong>{{ status }}</strong><p v-if="!hideScope">{{ country }} · {{ keyword || scopeLabel || '全部病原与症状' }}</p></div>
    <footer v-if="active"><button v-if="alerts.length > 1" type="button" aria-label="上一条预警" @click="move(-1)">上一条</button><span v-else>当前预警</span><span class="num">{{ index + 1 }} <i>/ {{ alerts.length }}</i></span><button v-if="alerts.length > 1" type="button" aria-label="下一条预警" @click="move(1)">下一条</button></footer>
  </aside>
</template>

<style scoped>
/* Advance one record while keeping a buffer below the visible viewport. */
.warning-carousel { display: flex; flex-direction: column; min-height: 0; min-width: 0; border: 1px solid #E4E9F2; border-radius: 10px; padding: 18px 20px; background: white; box-shadow: 0 2px 7px rgba(34,53,92,.025); }
.warning-carousel.has-warning { border-color: #E4E9F2; }
.warning-carousel:focus-visible { outline: 2px solid var(--warning-tone); outline-offset: 2px; }
header { display: flex; align-items: center; justify-content: space-between; gap: 8px; }h3 { font-size: 14px; font-weight: 600; margin: 0; }.as-of { color: var(--ink-3); font-size: 10px; }
.scope { display: flex; flex-wrap: wrap; gap: 6px; color: var(--ink-2); font-size: 11px; padding: 12px 0; border-bottom: 1px solid var(--line-soft); }.scope i { color: #CDD3DF; font-style: normal; }
.grade-guide { display: flex; justify-content: space-between; gap: 6px; padding: 12px 0 6px; }.grade-guide > span { display: flex; align-items: center; gap: 4px; font-size: 10px; color: var(--ink-2); }.grade-guide i { width: 9px; height: 9px; border-radius: 50%; background: var(--tone); box-shadow: 0 0 0 2px color-mix(in srgb, var(--tone) 14%, white); }
.warning-viewport { flex: 1; min-height: 0; overflow: hidden; margin: 8px -3px; padding: 0 3px; }
.warning-track { display: flex; flex-direction: column; height: 76px; }
.warning-track.is-moving { transform: translateY(-100%); transition: transform .45s ease-in-out; }
.warning-slot { flex: 0 0 100%; box-sizing: border-box; padding: 5px 0; min-height: 0; }
.warning-content { height: 100%; box-sizing: border-box; display: flex; flex-direction: column; justify-content: center; gap: 6px; padding: 10px 10px; border: 1px solid color-mix(in srgb, var(--tone) 55%, white); border-left: 4px solid var(--tone); border-radius: 8px; background: color-mix(in srgb, var(--tone) 13%, white); color: color-mix(in srgb, var(--tone) 80%, #8B1020); overflow: hidden; }
.warning-content.is-current { background: color-mix(in srgb, var(--tone) 22%, white); border-color: var(--tone); border-left-color: var(--tone); }
.warning-headline { display: flex; align-items: center; gap: 5px; min-width: 0; white-space: nowrap; font-size: 12px; line-height: 18px; font-weight: 600; }.warning-icon { display: grid; place-items: center; flex: 0 0 17px; height: 17px; border-radius: 50%; background: var(--tone); color: white; font-size: 12px; font-weight: 700; }.grade-label { flex-shrink: 0; font-size: inherit; }.warning-place { flex-shrink: 0; }
h2 { font-size: 12px; line-height: 18px; font-weight: 650; margin: 0; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.record-context { display: flex; align-items: center; gap: 6px; padding-left: 22px; color: inherit; font-size: 10px; line-height: 1.2; }.record-context time { font-size: 10px; }
footer { display: flex; align-items: center; justify-content: space-between; font-size: 11px; color: var(--ink-2); padding-top: 10px; border-top: 1px solid var(--line-soft); }footer i { color: var(--ink-3); font-style: normal; }footer button { background: none; border: 0; padding: 0; font: inherit; color: inherit; cursor: pointer; }footer button:focus-visible { outline: 2px solid var(--warning-tone); outline-offset: 2px; }
.quiet-warning { display: flex; flex-direction: column; align-items: center; justify-content: center; flex: 1; text-align: center; }.quiet-warning > span { display: grid; place-items: center; width: 54px; height: 54px; border-radius: 50%; color: #7DA191; background: #F0F6F3; font-size: 25px; margin-bottom: 18px; }.quiet-warning strong { font-size: 15px; font-weight: 500; color: var(--ink-2); }.quiet-warning p { font-size: 11px; color: var(--ink-3); margin-top: 9px; }
@media (max-width: 960px) { .warning-carousel { min-height: 420px; } }
@media (prefers-reduced-motion: reduce) { .warning-track.is-moving { transition: none; } }
</style>
