<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { INK, NO_DATA, SEQ_RAMP, STATUS } from '@/theme/chart'
import { seqColor } from '@/utils/colors'
import { formatVolume } from '@/utils/format'
import { loadWorldDots, mapHeight, project, type WorldDots } from './project'

export interface WorldItem { iso3: string; name: string; value: number; surge: boolean }

const props = defineProps<{ items: WorldItem[]; max: number; selected: string | null }>()
const emit = defineEmits<{ select: [iso3: string] }>()

const W = 1000
const geo = shallowRef<WorldDots | null>(null)
const failed = ref(false)
onMounted(async () => {
  try { geo.value = await loadWorldDots() } catch { failed.value = true }
})

const H = computed(() => (geo.value ? mapHeight(W, geo.value.bounds) : 372))
const byIso = computed(() => new Map(props.items.map((i) => [i.iso3, i])))
const radius = computed(() => (geo.value ? (W / (geo.value.bounds.lonMax - geo.value.bounds.lonMin)) * geo.value.step * 0.36 : 1.5))
const denom = computed(() => Math.log1p(Math.max(props.max, 1)))

const dots = computed(() => {
  const g = geo.value
  if (!g) return []
  return g.dots.map(([lon, lat, k]) => {
    const iso = g.isos[k]
    const it = byIso.value.get(iso)
    const [x, y] = project(lon, lat, W, H.value, g.bounds)
    let fill = it && it.value > 0 ? seqColor(Math.log1p(it.value) / denom.value) : NO_DATA
    let opacity = 1
    if (props.selected) {
      if (iso === props.selected) fill = INK
      else opacity = 0.35
    }
    return { x, y, iso, fill, opacity }
  })
})

function centroid(iso: string): [number, number] | null {
  const g = geo.value
  const c = g?.centroids[iso]
  return g && c ? project(c[0], c[1], W, H.value, g.bounds) : null
}

const rings = computed(() => props.items.filter((i) => i.surge).map((i) => {
  const c = centroid(i.iso3)
  return c ? { iso: i.iso3, x: c[0], y: c[1], r: 6 + 14 * Math.sqrt(i.value / Math.max(props.max, 1)) } : null
}).filter((r): r is NonNullable<typeof r> => r !== null))

// Leader-line labels for the top 3 countries; placed in the emptier ocean side and stacked to avoid overlap.
const labels = computed(() => {
  const out: { iso: string; x: number; y: number; lx: number; ly: number; anchor: 'start' | 'end'; text: string }[] = []
  for (const i of [...props.items].sort((a, b) => b.value - a.value).slice(0, 3)) {
    const c = centroid(i.iso3)
    if (!c) continue
    const right = c[0] < W * 0.62
    let ly = Math.max(c[1] - 34, 16)
    while (out.some((o) => Math.abs(o.ly - ly) < 18 && Math.abs(o.lx - (right ? c[0] + 46 : c[0] - 46)) < 160)) ly += 20
    out.push({ iso: i.iso3, x: c[0], y: c[1], lx: right ? c[0] + 46 : c[0] - 46, ly, anchor: right ? 'start' : 'end', text: `${i.name} ${formatVolume(i.value)}` })
  }
  return out
})

const hover = ref<{ x: number; y: number; item: WorldItem | null; iso: string } | null>(null)
const box = ref<HTMLDivElement>()
// keep label text ~11px on screen whatever the rendered map width
const scale = ref(1)
let ro: ResizeObserver | undefined
onMounted(() => {
  ro = new ResizeObserver(([e]) => { scale.value = W / Math.max(e.contentRect.width, 1) })
  ro.observe(box.value!)
})
onBeforeUnmount(() => ro?.disconnect())
function onMove(e: MouseEvent) {
  const t = e.target as SVGElement
  const iso = t.dataset?.iso
  if (!iso) { hover.value = null; return }
  const r = box.value!.getBoundingClientRect()
  hover.value = { x: e.clientX - r.left, y: e.clientY - r.top, iso, item: byIso.value.get(iso) ?? null }
}
function onClick(e: MouseEvent) {
  const iso = (e.target as SVGElement).dataset?.iso
  if (iso && byIso.value.has(iso)) emit('select', iso)
}
const nameOf = (iso: string) => byIso.value.get(iso)?.name ?? iso
</script>

<template>
  <div ref="box" class="world-map" @mouseleave="hover = null">
    <div v-if="failed" class="map-err">地图数据加载失败</div>
    <svg v-else :viewBox="`0 0 ${W} ${H}`" preserveAspectRatio="xMidYMid meet" role="img" aria-label="全球舆情声量点阵地图"
      @mousemove="onMove" @click="onClick">
      <g>
        <circle v-for="(d, i) in dots" :key="i" :cx="d.x" :cy="d.y" :r="radius" :fill="d.fill" :fill-opacity="d.opacity"
          :data-iso="d.iso" class="dot" />
      </g>
      <g pointer-events="none">
        <g v-for="r in rings" :key="r.iso">
          <circle :cx="r.x" :cy="r.y" :r="r.r" :fill="STATUS.alert" fill-opacity="0.10" :stroke="STATUS.alert" stroke-width="1" />
          <circle :cx="r.x" :cy="r.y" r="2.5" :fill="STATUS.alert" />
        </g>
        <g v-for="l in labels" :key="l.iso">
          <circle :cx="l.x" :cy="l.y" r="2" :fill="INK" />
          <polyline :points="`${l.x},${l.y} ${l.lx},${l.ly + 4} ${l.lx + (l.anchor === 'end' ? -6 : 6)},${l.ly + 4}`" fill="none" :stroke="INK" stroke-width="0.7" />
          <text :x="l.lx + (l.anchor === 'end' ? -9 : 9)" :y="l.ly + 8" :text-anchor="l.anchor" class="lbl"
            :style="{ fontSize: 11 * scale + 'px', strokeWidth: 3 * scale + 'px' }">{{ l.text }}</text>
        </g>
      </g>
    </svg>
    <div class="legend">
      <span>低</span>
      <i v-for="c in SEQ_RAMP" :key="c" :style="{ background: c }"></i>
      <span>高</span>
      <span class="surge"><b></b>声量突增</span>
    </div>
    <div v-if="hover" class="tip" :style="{ left: hover.x + 12 + 'px', top: hover.y + 12 + 'px' }">
      <b>{{ nameOf(hover.iso) }}</b>
      <span class="num">{{ hover.item ? formatVolume(hover.item.value) + ' 条' : '暂无数据' }}</span>
      <em v-if="hover.item?.surge">▲ 突增</em>
    </div>
  </div>
</template>

<style scoped>
.world-map { position: relative; width: 100%; }
svg { width: 100%; height: auto; display: block; }
.dot { cursor: pointer; }
.lbl { font-size: 11px; font-weight: 600; fill: var(--ink); paint-order: stroke; stroke: #fff; stroke-width: 3px; stroke-linejoin: round; }
.legend { position: absolute; left: 0; bottom: 0; display: flex; align-items: center; gap: 2px; font-size: 11px; color: var(--ink-2); background: rgba(255, 255, 255, .85); padding: 2px 4px; border-radius: 4px; }
.legend i { width: 14px; height: 6px; display: inline-block; }
.legend span { margin: 0 4px; }
.legend .surge { display: inline-flex; align-items: center; gap: 4px; margin-left: 10px; }
.legend .surge b { width: 10px; height: 10px; border-radius: 50%; border: 1px solid var(--alert); background: rgba(229, 72, 77, .1); }
.tip { position: absolute; pointer-events: none; background: #fff; border: 1px solid var(--line); border-radius: 8px; padding: 6px 10px; font-size: 12px; box-shadow: 0 4px 16px rgba(14, 23, 38, .08); display: flex; gap: 8px; align-items: baseline; white-space: nowrap; z-index: 2; }
.tip em { font-style: normal; color: var(--alert); font-weight: 600; }
.map-err { padding: 60px; text-align: center; color: var(--ink-3); }
</style>
