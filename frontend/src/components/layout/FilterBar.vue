<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useFiltersStore, type Preset } from '@/stores/filters'
import { useMetaStore } from '@/stores/meta'
import { formatVolume } from '@/utils/format'

const filters = useFiltersStore()
const meta = useMetaStore()
const route = useRoute()
const showTime = computed(() => route.meta.filtersTime !== false)

const CATEGORY_LABEL: Record<string, string> = { respiratory: '呼吸道', vector_borne: '虫媒', enteric: '肠道', other: '其他' }

function groupBy<T>(items: T[], key: (t: T) => string): { label: string; items: T[] }[] {
  const map = new Map<string, T[]>()
  for (const it of items) {
    const k = key(it)
    if (!map.has(k)) map.set(k, [])
    map.get(k)!.push(it)
  }
  return [...map.entries()].map(([label, items]) => ({ label, items }))
}

const pathogenGroups = computed(() => groupBy(meta.pathogens, (p) => CATEGORY_LABEL[p.category] ?? p.category))
const countryGroups = computed(() => {
  const sorted = [...meta.countries].sort((a, b) => b.volume - a.volume || a.name_zh.localeCompare(b.name_zh, 'zh'))
  return groupBy(sorted, (c) => c.continent ?? '其他')
})

const pathogens = computed({ get: () => filters.pathogens, set: (v: string[]) => (filters.pathogens = v) })
const country = computed({ get: () => filters.country ?? '', set: (v: string) => filters.setCountry(v || null) })
const province = computed({ get: () => filters.province ?? '', set: (v: string) => filters.setProvince(v || null) })
const range = computed({
  get: () => [filters.start, filters.end] as [string, string],
  set: (v: [string, string] | null) => {
    if (v && v[0] && v[1]) filters.setCustom(v[0], v[1])
    else if (meta.asOf) filters.setPreset('30d', meta.asOf)
  },
})
const presets: { key: Exclude<Preset, 'custom'>; label: string }[] = [
  { key: '30d', label: '近30天' }, { key: '90d', label: '近90天' }, { key: '1y', label: '近1年' }, { key: 'all', label: '全部' },
]
const disabledDate = (d: Date) => !!meta.asOf && d.toISOString().slice(0, 10) > meta.asOf
</script>

<template>
  <div class="filter-bar">
    <span class="fl">病原</span>
    <el-select v-model="pathogens" multiple filterable collapse-tags collapse-tags-tooltip clearable
      placeholder="全部病原" class="sel-pathogen" data-testid="filter-pathogen">
      <el-option-group v-for="g in pathogenGroups" :key="g.label" :label="g.label">
        <el-option v-for="p in g.items" :key="p.code" :label="p.name_zh" :value="p.code">
          <span class="opt"><i class="dot" :style="{ background: p.color ?? '#9AA1AD' }"></i>{{ p.name_zh }}
            <em class="num">{{ formatVolume(p.volume) }}</em></span>
        </el-option>
      </el-option-group>
    </el-select>

    <span class="fl">国家/地区</span>
    <el-select v-model="country" filterable clearable placeholder="全球" class="sel-country" data-testid="filter-country">
      <el-option-group v-for="g in countryGroups" :key="g.label" :label="g.label">
        <el-option v-for="c in g.items" :key="c.iso3" :label="c.name_zh" :value="c.iso3">
          <span class="opt">{{ c.name_zh }}<em class="num">{{ c.volume ? formatVolume(c.volume) : '—' }}</em></span>
        </el-option>
      </el-option-group>
    </el-select>

    <template v-if="filters.country === 'CHN'">
      <span class="fl">省份</span>
      <el-select v-model="province" filterable clearable placeholder="全国" class="sel-province" data-testid="filter-province">
        <el-option v-for="p in meta.provinces" :key="p.code" :label="p.name_zh" :value="p.code">
          <span class="opt">{{ p.name_zh }}<em class="num">{{ formatVolume(p.volume) }}</em></span>
        </el-option>
      </el-select>
    </template>

    <span class="sp"></span>
    <span v-if="!showTime" class="fl">时间：全部历史完整周</span>
    <template v-if="showTime">
    <span class="fl">时间</span>
    <div class="presets">
      <button v-for="p in presets" :key="p.key" class="chip" :class="{ on: filters.preset === p.key }"
        @click="meta.asOf && filters.setPreset(p.key, meta.asOf)">{{ p.label }}</button>
    </div>
    <el-date-picker v-model="range" type="daterange" value-format="YYYY-MM-DD" range-separator="至"
      start-placeholder="开始" end-placeholder="结束" :clearable="false" :disabled-date="disabledDate"
      class="sel-range" :class="{ custom: filters.preset === 'custom' }" />
    </template>
  </div>
</template>

<style scoped>
.filter-bar { display: flex; align-items: center; gap: 8px; padding: 10px 20px; border-bottom: 1px solid var(--line-soft); flex-wrap: wrap; }
.fl { font-size: 12px; color: var(--ink-3); margin-left: 4px; }
.sel-pathogen { width: 260px; }
.sel-country { width: 170px; }
.sel-province { width: 140px; }
.sel-range { width: 240px !important; }
.sp { flex: 1; }
.presets { display: flex; gap: 4px; }
.chip { height: 28px; padding: 0 12px; border: 1px solid var(--line); border-radius: 999px; background: var(--bg); color: var(--ink-2); font-size: 12px; cursor: pointer; }
.chip.on { background: var(--ink); border-color: var(--ink); color: #fff; }
.opt { display: flex; align-items: center; gap: 6px; width: 100%; }
.opt em { margin-left: auto; font-style: normal; color: var(--ink-3); font-size: 11px; }
.dot { width: 8px; height: 8px; border-radius: 2px; display: inline-block; }
</style>
