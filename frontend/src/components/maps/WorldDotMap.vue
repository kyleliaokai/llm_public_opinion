<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { INK, NO_DATA } from '@/theme/chart'
import { volumeBreaks, volumeColor } from '@/utils/colors'
import { formatVolume } from '@/utils/format'
import { loadWorldDots, mapHeight, project, type WorldDots } from './project'
import VolumeLegend from './VolumeLegend.vue'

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
const breaks = computed(() => volumeBreaks(props.items.map((i) => i.value)))

const dots = computed(() => {
  const g = geo.value
  if (!g) return []
  return g.dots.map(([lon, lat, k]) => {
    const iso = g.isos[k]
    const it = byIso.value.get(iso)
    const [x, y] = project(lon, lat, W, H.value, g.bounds)
    const fill = it && it.value > 0 ? volumeColor(it.value, breaks.value) : NO_DATA
    const opacity = props.selected && iso !== props.selected ? 0.3 : 1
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
          <circle :cx="r.x" :cy="r.y" :r="r.r" fill="none" stroke="#fff" stroke-width="3.5" />
          <circle :cx="r.x" :cy="r.y" :r="r.r" fill="none" :stroke="INK" stroke-width="1.4" />
          <circle :cx="r.x" :cy="r.y" :r="r.r" fill="none" :stroke="INK" stroke-width="1" class="pulse" />
        </g>
        <g v-for="l in labels" :key="l.iso">
          <circle :cx="l.x" :cy="l.y" r="2" :fill="INK" />
          <polyline :points="`${l.x},${l.y} ${l.lx},${l.ly + 4} ${l.lx + (l.anchor === 'end' ? -6 : 6)},${l.ly + 4}`" fill="none" :stroke="INK" stroke-width="0.7" />
          <text :x="l.lx + (l.anchor === 'end' ? -9 : 9)" :y="l.ly + 8" :text-anchor="l.anchor" class="lbl"
            :style="{ fontSize: 11 * scale + 'px', strokeWidth: 3 * scale + 'px' }">{{ l.text }}</text>
        </g>
      </g>
    </svg>
    <VolumeLegend class="legend" :breaks="breaks" />
    <div v-if="hover" class="tip" :style="{ left: hover.x + 12 + 'px', top: hover.y + 12 + 'px' }">
      <b>{{ nameOf(hover.iso) }}</b>
      <span class="num">{{ hover.item ? formatVolume(hover.item.value) + ' 条' : '暂无数据' }}</span>
      <em v-if="hover.item?.surge">▲ 突增</em>
      <i v-if="hover.item" class="sw" :style="{ background: volumeColor(hover.item.value, breaks) }"></i>
    </div>
  </div>
</template>

<style scoped>
.world-map { position: relative; width: 100%; }
svg { width: 100%; height: auto; display: block; }
.dot { cursor: pointer; }
.lbl { font-size: 11px; font-weight: 600; fill: var(--ink); paint-order: stroke; stroke: #fff; stroke-width: 3px; stroke-linejoin: round; }
.legend { position: absolute; left: 0; bottom: 0; }
.pulse { transform-box: fill-box; transform-origin: center; animation: pulse 2.4s ease-out infinite; }
@keyframes pulse { from { transform: scale(1); opacity: .7; } to { transform: scale(1.8); opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .pulse { animation: none; opacity: 0; } }
.tip { position: absolute; pointer-events: none; background: #fff; border: 1px solid var(--line); border-radius: 8px; padding: 6px 10px; font-size: 12px; box-shadow: 0 4px 16px rgba(14, 23, 38, .08); display: flex; gap: 8px; align-items: baseline; white-space: nowrap; z-index: 2; }
.tip em { font-style: normal; color: var(--alert); font-weight: 600; }
.tip .sw { width: 10px; height: 10px; border-radius: 50%; align-self: center; order: -1; }
.map-err { padding: 60px; text-align: center; color: var(--ink-3); }
</style>
