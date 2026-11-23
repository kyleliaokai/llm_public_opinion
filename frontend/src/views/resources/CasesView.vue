<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import SourceBadge from '@/components/common/SourceBadge.vue'
import { CASES, STRATEGIES } from '@/mock/resources'

const router = useRouter()
const tab = ref<'cases' | 'strategies'>('cases')
// “按当前态势匹配”：演示用的匹配结果
const situation = { title: '广东基孔肯雅热声量突增', tags: ['伊蚊传播', '城市社区', '新发输入'] }
const matched = computed(() => CASES.map((c) => ({ c, score: c.tags.filter((t) => situation.tags.includes(t)).length / situation.tags.length }))
  .filter((m) => m.score > 0).sort((a, b) => b.score - a.score))
</script>

<template>
  <div class="page">
    <header class="page-h">
      <div>
        <h1>历史案例与策略库</h1>
        <p>策略推荐时检索相似疫情与处置经验，按适用条件匹配当前风险</p>
      </div>
      <div class="tabs">
        <button :class="{ on: tab === 'cases' }" @click="tab = 'cases'">历史案例 {{ CASES.length }}</button>
        <button :class="{ on: tab === 'strategies' }" @click="tab = 'strategies'">策略 {{ STRATEGIES.length }}</button>
      </div>
    </header>

    <section class="match">
      <div class="m-l">
        <span class="lbl">按当前态势匹配</span>
        <b>{{ situation.title }}</b>
        <div class="tags"><span v-for="t in situation.tags" :key="t">{{ t }}</span></div>
      </div>
      <ol class="m-r">
        <li v-for="m in matched" :key="m.c.id">
          <span class="score num">{{ Math.round(m.score * 100) }}%</span>
          <span class="bar"><i :style="{ width: m.score * 100 + '%' }"></i></span>
          <b>{{ m.c.title }}</b><em>{{ m.c.period }}</em>
        </li>
      </ol>
      <button class="go" @click="router.push({ path: '/agent', query: { ask: '研判广东基孔肯雅热的风险' } })">交给智能体生成策略</button>
      <SourceBadge source="mock" class="badge" />
    </section>

    <div v-if="tab === 'cases'" class="cases">
      <article v-for="c in CASES" :key="c.id" class="case">
        <header><b>{{ c.title }}</b><span class="num">{{ c.period }}</span></header>
        <div class="meta"><span>{{ c.pathogen }}</span><span>{{ c.region }}</span><span>{{ c.scale }}</span></div>
        <h5>处置措施</h5>
        <ol><li v-for="m in c.measures" :key="m">{{ m }}</li></ol>
        <h5>效果</h5>
        <p>{{ c.outcome }}</p>
        <div class="tags"><span v-for="t in c.tags" :key="t">{{ t }}</span></div>
      </article>
    </div>

    <el-table v-else :data="STRATEGIES" class="strat">
      <el-table-column prop="name" label="策略" width="200" />
      <el-table-column prop="when" label="适用条件" min-width="360" />
      <el-table-column label="病原" width="200"><template #default="{ row }">{{ row.pathogens.join('、') }}</template></el-table-column>
      <el-table-column prop="evidence" label="依据" width="180" />
    </el-table>
  </div>
</template>

<style scoped>
.page { padding: 18px 20px 28px; display: flex; flex-direction: column; gap: var(--gap); min-width: 1280px; }
.page-h { display: flex; align-items: flex-end; justify-content: space-between; margin-bottom: 4px; }
.page-h h1 { margin: 0; font-size: 20px; font-weight: 600; }
.page-h p { margin: 4px 0 0; color: var(--ink-2); font-size: 12.5px; }
.tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--line); }
.tabs button { border: none; background: none; padding: 6px 14px; font-size: 13px; color: var(--ink-2); cursor: pointer; }
.tabs button.on { color: var(--ink); font-weight: 600; box-shadow: inset 0 -2px 0 var(--ink); }
.match { position: relative; border: 1px solid var(--line); border-radius: var(--radius); padding: 16px 18px; display: grid; grid-template-columns: 280px 1fr auto; gap: 28px; align-items: center; }
.badge { position: absolute; top: 10px; right: 12px; }
.lbl { font-size: 12px; color: var(--ink-3); display: block; }
.m-l b { font-size: 16px; display: block; margin: 4px 0 8px; }
.m-r { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.m-r li { display: grid; grid-template-columns: 40px 120px auto 1fr; gap: 10px; align-items: center; font-size: 13px; }
.score { font-weight: 600; }
.m-r .bar { height: 6px; background: var(--track); border-radius: 3px; overflow: hidden; }
.m-r .bar i { display: block; height: 100%; background: var(--primary); }
.m-r em { font-style: normal; font-size: 12px; color: var(--ink-3); }
.go { height: 32px; padding: 0 14px; border-radius: 6px; border: 1px solid var(--ink); background: var(--ink); color: #fff; cursor: pointer; margin-top: 18px; }
.tags { display: flex; gap: 4px; flex-wrap: wrap; }
.tags span { font-size: 11px; background: var(--track); border-radius: 3px; padding: 1px 6px; color: var(--ink-2); }
.cases { display: grid; grid-template-columns: repeat(2, 1fr); gap: var(--gap); }
.case { border: 1px solid var(--line); border-radius: var(--radius); padding: 14px 16px; }
.case header { display: flex; justify-content: space-between; align-items: baseline; }
.case header b { font-size: 15px; }
.case header span { font-size: 12px; color: var(--ink-3); }
.meta { display: flex; gap: 12px; font-size: 12px; color: var(--ink-2); margin: 4px 0 6px; }
.case h5 { margin: 10px 0 4px; font-size: 12px; }
.case ol { margin: 0; padding-left: 18px; font-size: 13px; line-height: 1.8; }
.case p { margin: 0 0 10px; font-size: 13px; color: var(--ink-2); }
.strat { border: 1px solid var(--line); border-radius: var(--radius); }
</style>
