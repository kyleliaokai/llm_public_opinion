<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, ref } from 'vue'
import SourceBadge from '@/components/common/SourceBadge.vue'
import { DOCS, KB_CATEGORIES } from '@/mock/resources'

const cat = ref<string>('')
const q = ref('')
const selected = ref(DOCS[0])
const list = computed(() => DOCS.filter((d) => (!cat.value || d.cat === cat.value) && (!q.value || d.title.includes(q.value) || d.excerpt.includes(q.value))))
const total = DOCS.reduce((s, d) => s + d.chunks, 0)
</script>

<template>
  <div class="page">
    <header class="page-h">
      <div>
        <h1>领域知识库</h1>
        <p>智能体研判和策略推荐时检索的指南、方案、处置案例与文献。共 {{ DOCS.length }} 份文档，{{ total }} 个知识片段</p>
      </div>
      <div class="h-right">
        <span class="kb-src"><i></i>Dify 知识库未配置，当前为示例文档</span>
        <SourceBadge source="mock" />
        <button class="primary" @click="ElMessage.info('原型：上传后自动切分并写入 Dify 知识库')">上传文档</button>
      </div>
    </header>

    <div class="kb">
      <nav class="cats">
        <a :class="{ on: !cat }" @click="cat = ''">全部<em class="num">{{ DOCS.length }}</em></a>
        <a v-for="c in KB_CATEGORIES" :key="c" :class="{ on: cat === c }" @click="cat = c">{{ c }}<em class="num">{{ DOCS.filter((d) => d.cat === c).length }}</em></a>
      </nav>
      <section class="docs">
        <el-input v-model="q" placeholder="搜索标题或内容" clearable />
        <ul>
          <li v-for="d in list" :key="d.id" :class="{ on: selected.id === d.id }" @click="selected = d">
            <b>{{ d.title }}</b>
            <div class="m"><span>{{ d.cat }}</span><span>{{ d.org }}</span><span class="num">{{ d.updated }}</span><span v-if="d.pathogens.length">{{ d.pathogens.join('、') }}</span></div>
          </li>
          <li v-if="!list.length" class="none">没有匹配的文档，换个关键词试试</li>
        </ul>
      </section>
      <article class="preview">
        <span class="kicker">{{ selected.cat }} · {{ selected.org }}</span>
        <h2>{{ selected.title }}</h2>
        <dl>
          <div><dt>更新</dt><dd class="num">{{ selected.updated }}</dd></div>
          <div><dt>知识片段</dt><dd class="num">{{ selected.chunks }}</dd></div>
          <div><dt>近 30 天被引用</dt><dd class="num">{{ selected.cited }} 次</dd></div>
        </dl>
        <h4>摘录</h4>
        <p class="ex">{{ selected.excerpt }}</p>
        <h4>关联病原</h4>
        <div class="tags"><span v-for="p in selected.pathogens.length ? selected.pathogens : ['通用']" :key="p">{{ p }}</span></div>
        <div class="btns">
          <button @click="ElMessage.info('原型：打开原文')">查看原文</button>
          <button @click="ElMessage.success('已重新切分并更新索引')">重新索引</button>
        </div>
      </article>
    </div>
  </div>
</template>

<style scoped>
.page { padding: 18px 20px 28px; display: flex; flex-direction: column; gap: var(--gap); min-width: 1280px; }
.page-h { display: flex; align-items: flex-end; justify-content: space-between; margin-bottom: 4px; }
.page-h h1 { margin: 0; font-size: 20px; font-weight: 600; }
.page-h p { margin: 4px 0 0; color: var(--ink-2); font-size: 12.5px; }
.h-right { display: flex; align-items: center; gap: 10px; }
.kb-src { font-size: 12px; color: var(--ink-2); display: flex; align-items: center; gap: 6px; }
.kb-src i { width: 7px; height: 7px; border-radius: 50%; background: var(--watch); }
.primary { height: 32px; padding: 0 14px; border-radius: 6px; border: 1px solid var(--ink); background: var(--ink); color: #fff; cursor: pointer; }
.kb { display: grid; grid-template-columns: 170px minmax(0, 1fr) 380px; border: 1px solid var(--line); border-radius: var(--radius); min-height: 620px; }
.cats { border-right: 1px solid var(--line); padding: 12px 8px; display: flex; flex-direction: column; gap: 2px; }
.cats a { display: flex; justify-content: space-between; padding: 7px 10px; border-radius: 6px; font-size: 13px; color: var(--ink-2); cursor: pointer; }
.cats a.on { background: var(--track); color: var(--ink); font-weight: 600; }
.cats em { font-style: normal; color: var(--ink-3); font-size: 12px; }
.docs { padding: 12px 14px; border-right: 1px solid var(--line); }
.docs ul { list-style: none; margin: 10px 0 0; padding: 0; }
.docs li { padding: 10px 10px; border-radius: 6px; cursor: pointer; border-bottom: 1px solid var(--line-soft); }
.docs li:hover { background: #FAFBFC; }
.docs li.on { background: var(--track); }
.docs li b { font-size: 13.5px; font-weight: 600; }
.docs .m { display: flex; gap: 12px; font-size: 11.5px; color: var(--ink-3); margin-top: 3px; }
.docs .none { color: var(--ink-3); cursor: default; text-align: center; padding: 40px; }
.preview { padding: 18px 20px; }
.kicker { font-size: 12px; color: var(--ink-3); }
.preview h2 { font-family: "Songti SC", "STSong", serif; font-size: 22px; margin: 6px 0 14px; line-height: 1.4; }
.preview dl { display: flex; gap: 24px; margin: 0 0 18px; }
.preview dt { font-size: 11px; color: var(--ink-3); }
.preview dd { margin: 2px 0 0; font-size: 16px; }
.preview h4 { font-size: 12.5px; margin: 16px 0 6px; }
.ex { font-family: "Songti SC", "STSong", serif; font-size: 14.5px; line-height: 1.9; margin: 0; border-left: 2px solid var(--line); padding-left: 12px; }
.tags { display: flex; gap: 6px; }
.tags span { font-size: 12px; background: var(--track); border-radius: 4px; padding: 2px 8px; }
.btns { display: flex; gap: 8px; margin-top: 22px; }
.btns button { height: 30px; padding: 0 14px; border: 1px solid var(--line); background: var(--bg); border-radius: 6px; cursor: pointer; font-size: 12.5px; }
</style>
