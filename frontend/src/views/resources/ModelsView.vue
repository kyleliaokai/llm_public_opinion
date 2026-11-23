<script setup lang="ts">
import { ElMessage } from 'element-plus'
import SourceBadge from '@/components/common/SourceBadge.vue'
import { models } from '@/mock/resources'

const list = models()
const STATUS: Record<string, string> = { online: '运行中', training: '训练中', todo: '待接入' }
</script>

<template>
  <div class="page">
    <header class="page-h">
      <div>
        <h1>预测模型池</h1>
        <p>风险研判调用的领域小模型。{{ list.filter((m) => m.status === 'online').length }} 个运行中，其余在训练或等待数据接入</p>
      </div>
      <button class="primary" @click="ElMessage.info('原型：登记新模型的接口与版本')">登记模型</button>
    </header>

    <div class="grid">
      <article v-for="m in list" :key="m.id" class="card" :class="m.status">
        <header>
          <span class="st">{{ STATUS[m.status] }}</span>
          <SourceBadge :source="m.real ? 'real' : 'mock'" />
        </header>
        <h3>{{ m.name }}</h3>
        <dl>
          <div><dt>病种</dt><dd>{{ m.disease }}</dd></div>
          <div><dt>地区</dt><dd>{{ m.region }}</dd></div>
          <div><dt>指标</dt><dd>{{ m.indicator }}</dd></div>
          <div><dt>预测步长</dt><dd>{{ m.horizon }}</dd></div>
        </dl>
        <div class="metric">
          <template v-if="m.mae1 !== null">
            <b class="num">{{ m.mae1.toFixed(2) }}</b><span>提前 1 周平均绝对误差（百分点）</span>
          </template>
          <template v-else><span class="next">{{ m.next }}</span></template>
        </div>
        <div class="inputs"><span v-for="i in m.inputs" :key="i">{{ i }}</span></div>
        <footer>
          <code>{{ m.version }}</code>
          <button v-if="m.status === 'online'" @click="ElMessage.info('原型：查看回测明细')">回测明细</button>
        </footer>
      </article>
    </div>
  </div>
</template>

<style scoped>
.page { padding: 18px 20px 28px; display: flex; flex-direction: column; gap: var(--gap); min-width: 1280px; }
.page-h { display: flex; align-items: flex-end; justify-content: space-between; margin-bottom: 4px; }
.page-h h1 { margin: 0; font-size: 20px; font-weight: 600; }
.page-h p { margin: 4px 0 0; color: var(--ink-2); font-size: 12.5px; }
.primary { height: 32px; padding: 0 14px; border-radius: 6px; border: 1px solid var(--ink); background: var(--ink); color: #fff; cursor: pointer; }
.grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--gap); }
.card { border: 1px solid var(--line); border-radius: var(--radius); padding: 14px 16px; display: flex; flex-direction: column; gap: 10px; }
.card.todo { border-style: dashed; }
.card header { display: flex; justify-content: space-between; align-items: center; }
.st { font-size: 11px; padding: 0 6px; border-radius: 4px; line-height: 18px; }
.online .st { color: var(--real-fg); background: var(--real-bg); }
.training .st { color: var(--mock-fg); background: var(--mock-bg); }
.todo .st { color: var(--ink-3); background: var(--track); }
.card h3 { margin: 0; font-size: 15px; font-weight: 600; }
.card dl { display: grid; grid-template-columns: 1fr 1fr; gap: 6px 12px; margin: 0; }
.card dt { font-size: 11px; color: var(--ink-3); }
.card dd { margin: 0; font-size: 12.5px; }
.metric { border-top: 1px solid var(--line-soft); padding-top: 10px; display: flex; align-items: baseline; gap: 8px; min-height: 44px; }
.metric b { font-size: 28px; font-weight: 300; }
.metric span { font-size: 11.5px; color: var(--ink-2); }
.metric .next { color: var(--ink-3); font-size: 12.5px; }
.inputs { display: flex; gap: 4px; flex-wrap: wrap; }
.inputs span { font-size: 11px; background: var(--track); border-radius: 3px; padding: 1px 6px; color: var(--ink-2); }
.card footer { display: flex; justify-content: space-between; align-items: center; margin-top: auto; }
.card code { font-family: inherit; font-size: 11px; color: var(--ink-3); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 70%; }
.card footer button { border: 1px solid var(--line); background: var(--bg); border-radius: 6px; padding: 3px 10px; font-size: 12px; cursor: pointer; }
</style>
