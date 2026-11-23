<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import RichBlocks from '@/components/common/RichBlocks.vue'
import { contentOf, ORIGIN_NAME, REPORTS, TYPE_NAME } from '@/mock/reports'

const route = useRoute()
const report = computed(() => REPORTS.find((r) => r.id === route.params.id) ?? REPORTS[0])
const blocks = computed(() => contentOf(report.value))
const toc = computed(() => blocks.value.filter((b) => b.type === 'h') as { type: 'h'; text: string; id?: string }[])
const note = ref('')
const reviewed = ref(report.value.reviewed)
const RISK_COLOR: Record<string, string> = { 常态: '#8A93A3', 关注: '#fab219', 预警: '#E5484D', 高: '#E5484D' }

function jump(id?: string) { if (id) document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }
function approve() {
  reviewed.value = true
  ElMessage.success('已提交复核意见，报告可下发')
}
</script>

<template>
  <div class="reader">
    <nav class="toc">
      <router-link :to="{ path: '/reports', query: route.query }" class="back">← 报告列表</router-link>
      <h4>目录</h4>
      <a v-for="h in toc" :key="h.text" @click="jump(h.id)">{{ h.text }}</a>
    </nav>

    <article class="paper">
      <header>
        <span class="kicker">{{ TYPE_NAME[report.type] }} · {{ report.region }}</span>
        <h1>{{ report.title }}</h1>
        <div class="byline">
          <span>舆情垂域大模型 生成</span>
          <span class="num">{{ report.created }}</span>
          <span class="num">统计周期 {{ report.period[0]  }} 至 {{ report.period[1] }}</span>
        </div>
        <div v-if="report.risk" class="abstract" :style="{ '--lv': RISK_COLOR[report.risk] }">
          <b>{{ report.risk === '高' ? '高风险' : report.risk }}</b>
          <p>{{ report.summary }}</p>
        </div>
      </header>
      <RichBlocks :blocks="blocks" class="body" />
    </article>

    <aside class="side">
      <section>
        <h4>导出</h4>
        <div class="btns">
          <button @click="ElMessage.success('已开始下载 Word 文件')">Word</button>
          <button @click="ElMessage.info('请在打印对话框中选择“另存为 PDF”')">PDF</button>
        </div>
      </section>
      <section>
        <h4>专家复核</h4>
        <template v-if="reviewed">
          <div class="rv ok">已复核<span v-if="report.reviewer"> · {{ report.reviewer }}</span></div>
          <p class="rv-note">{{ report.review_note ?? note }}</p>
        </template>
        <template v-else>
          <div class="rv">待复核</div>
          <el-input v-model="note" type="textarea" :rows="4" placeholder="填写复核意见，例如需要补充的数据或修改的结论" />
          <div class="btns">
            <button class="ghost" @click="ElMessage.info('已退回，模型将根据意见重新生成')">退回修改</button>
            <button class="primary" @click="approve">通过并下发</button>
          </div>
        </template>
      </section>
      <section>
        <h4>生成信息</h4>
        <dl>
          <div><dt>来源</dt><dd>{{ ORIGIN_NAME[report.origin] }}</dd></div>
          <div><dt>数据截至</dt><dd class="num">2026-09-11</dd></div>
          <div><dt>病原</dt><dd>{{ report.pathogens.length ? report.pathogens.join('、') : '全部' }}</dd></div>
          <div><dt>Dify 运行</dt><dd class="num">{{ report.run_id }}</dd></div>
          <div><dt>耗时</dt><dd class="num">{{ report.duration_s }} 秒</dd></div>
          <div><dt>消耗</dt><dd class="num">{{ report.tokens.toLocaleString('en-US') }} tokens</dd></div>
        </dl>
      </section>
    </aside>
  </div>
</template>

<style scoped>
.reader { display: grid; grid-template-columns: 200px minmax(0, 760px) 280px; gap: 40px; justify-content: center; padding: 28px 20px 60px; min-width: 1280px; }
.toc { position: sticky; top: 20px; align-self: start; display: flex; flex-direction: column; gap: 2px; }
.back { font-size: 12.5px; color: var(--ink-2); margin-bottom: 18px; }
.back:hover { color: var(--ink); }
.toc h4 { margin: 0 0 6px; font-size: 12px; color: var(--ink-3); font-weight: 500; }
.toc a { font-size: 13px; color: var(--ink-2); padding: 4px 0 4px 10px; border-left: 1px solid var(--line); cursor: pointer; }
.toc a:hover { color: var(--ink); border-left-color: var(--ink); }

.paper header { border-bottom: 1px solid var(--ink); padding-bottom: 18px; margin-bottom: 22px; }
.kicker { font-size: 12px; color: var(--ink-2); }
.paper h1 { font-family: "Songti SC", "STSong", "Noto Serif CJK SC", "Source Han Serif SC", serif; font-size: 30px; line-height: 1.35; font-weight: 700; margin: 8px 0 12px; letter-spacing: .5px; }
.byline { display: flex; gap: 16px; font-size: 12px; color: var(--ink-3); }
.abstract { margin-top: 18px; display: grid; grid-template-columns: auto 1fr; gap: 14px; align-items: baseline; background: #FAFBFC; border-radius: 6px; padding: 12px 16px; }
.abstract b { color: var(--lv); font-size: 15px; }
.abstract p { margin: 0; font-size: 14px; line-height: 1.7; }
.body { font-family: "Songti SC", "STSong", "Noto Serif CJK SC", "Source Han Serif SC", serif; font-size: 15.5px; line-height: 1.95; }
.body :deep(h3) { font-family: var(--font); font-size: 16px; margin-top: 28px; padding-top: 8px; scroll-margin-top: 20px; }
.body :deep(.chart figcaption), .body :deep(.tbl), .body :deep(.risk) { font-family: var(--font); }

.side { position: sticky; top: 20px; align-self: start; display: flex; flex-direction: column; gap: 22px; }
.side h4 { margin: 0 0 8px; font-size: 12.5px; font-weight: 600; }
.btns { display: flex; gap: 8px; margin-top: 8px; }
.btns button { flex: 1; height: 30px; border: 1px solid var(--line); background: var(--bg); border-radius: 6px; cursor: pointer; font-size: 12.5px; color: var(--ink); }
.btns button.primary { background: var(--ink); border-color: var(--ink); color: #fff; }
.rv { font-size: 12px; color: var(--mock-fg); margin-bottom: 8px; }
.rv.ok { color: var(--real-fg); }
.rv-note { font-size: 12.5px; color: var(--ink-2); margin: 0; background: var(--track); border-radius: 6px; padding: 8px 10px; }
.side dl { margin: 0; display: flex; flex-direction: column; gap: 6px; }
.side dl div { display: flex; justify-content: space-between; font-size: 12px; }
.side dt { color: var(--ink-3); }
.side dd { margin: 0; color: var(--ink-2); }
@media print {
  .toc, .side { display: none; }
  .reader { display: block; padding: 0; }
}
</style>
