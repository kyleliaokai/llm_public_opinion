// 领域知识库的示例文档（Dify 知识库接入后替换）。处置案例也作为文档收录，供策略推荐检索。

export const KB_CATEGORIES = ['防控指南', '诊疗方案', '处置案例', '病原知识', '政策文件', '研究文献'] as const
export interface Doc { id: string; title: string; cat: (typeof KB_CATEGORIES)[number]; pathogens: string[]; org: string; updated: string; chunks: number; cited: number; excerpt: string }
export const DOCS: Doc[] = [
  { id: 'd1', title: '基孔肯雅热防控技术指南', cat: '防控指南', pathogens: ['基孔肯雅热'], org: '国家疾控局', updated: '2025-07-28', chunks: 86, cited: 23,
    excerpt: '基孔肯雅热主要通过伊蚊叮咬传播。防控以媒介控制为核心：清除积水、杀灭成蚊、防止叮咬。出现发热、关节痛、皮疹并有流行区旅行史者应及时就医。' },
  { id: 'd2', title: '登革热诊疗方案（2024 年版）', cat: '诊疗方案', pathogens: ['登革热'], org: '国家卫生健康委', updated: '2024-06-12', chunks: 64, cited: 11,
    excerpt: '登革热临床表现为发热、头痛、肌肉关节痛、皮疹等，重症可出现出血和休克。早期识别预警指征对降低病死率至关重要。' },
  { id: 'd3', title: '流行性感冒诊疗方案（2025 年版）', cat: '诊疗方案', pathogens: ['流感'], org: '国家卫生健康委', updated: '2025-10-15', chunks: 72, cited: 31,
    excerpt: '流感季节应加强重点人群疫苗接种。高危人群出现流感样症状，应尽早使用抗病毒药物，不必等待病原学检测结果。' },
  { id: 'd4', title: '人感染禽流感防控方案', cat: '防控指南', pathogens: ['禽流感'], org: '国家疾控局', updated: '2025-03-02', chunks: 58, cited: 7,
    excerpt: '加强活禽市场管理与环境监测，对禽类密切接触人员开展健康监测。发现聚集性病例时立即开展流行病学调查。' },
  { id: 'd5', title: '呼吸道合胞病毒感染诊疗指南', cat: '诊疗方案', pathogens: ['呼吸道合胞病毒'], org: '中华医学会', updated: '2024-11-20', chunks: 41, cited: 5,
    excerpt: 'RSV 是婴幼儿下呼吸道感染的主要病原，老年人和基础疾病患者同样为高危人群。' },
  { id: 'd6', title: '新型冠状病毒变异株 NB.1.8.1 风险评估', cat: '病原知识', pathogens: ['新冠'], org: '中国疾控中心', updated: '2025-05-30', chunks: 23, cited: 14,
    excerpt: '现有证据显示 NB.1.8.1 致病力和重症率与既往流行株相比无显著变化，现有检测手段仍然有效。' },
  { id: 'd7', title: '突发公共卫生事件舆情应对工作规范', cat: '政策文件', pathogens: [], org: '国家卫生健康委', updated: '2023-09-01', chunks: 39, cited: 19,
    excerpt: '舆情应对坚持及时、准确、公开原则。重大事件应在 5 小时内发布权威信息，24 小时内举行新闻发布会。' },
  { id: 'd8', title: '基于社交媒体的传染病早期预警方法综述', cat: '研究文献', pathogens: ['流感', '新冠'], org: '中华流行病学杂志', updated: '2024-02-18', chunks: 52, cited: 9,
    excerpt: '社交媒体讨论量与流感样病例监测数据存在 1–2 周的领先关系，结合临床数据可提高短期预测准确度。' },
  { id: 'c1', title: '2014 年广东登革热疫情处置总结', cat: '处置案例', pathogens: ['登革热'], org: '广东省疾控中心', updated: '2015-03-20', chunks: 34, cited: 8,
    excerpt: '7–11 月报告病例超过 4 万例。全市开展爱国卫生运动清除积水，社区每日监测蚊媒密度，医疗机构对发热病人开展登革热筛查，每日发布疫情与防蚊指引；11 月起病例显著下降。' },
  { id: 'c2', title: '2025 年佛山基孔肯雅热本地疫情处置', cat: '处置案例', pathogens: ['基孔肯雅热'], org: '佛山市疾控中心', updated: '2025-09-30', chunks: 28, cited: 15,
    excerpt: '5 区累计报告超过 4000 例。重点区域应急灭蚊、病例防蚊隔离、统一发布病例数与就医指引，并向周边省份推送风险提示；8 月下旬起新增病例回落。' },
  { id: 'c3', title: '2025–2026 年冬春季流感高峰应对', cat: '处置案例', pathogens: ['流感'], org: '国家疾控局', updated: '2026-03-15', chunks: 31, cited: 10,
    excerpt: '学校晨午检与停课标准、重点人群疫苗接种动员、发热门诊扩容和抗病毒药物储备同步推进，6 周后回落至常态。' },
  { id: 'c4', title: '新冠变异株 NB.1.8.1 波次舆情应对', cat: '处置案例', pathogens: ['新冠'], org: '中国疾控中心', updated: '2025-07-10', chunks: 19, cited: 6,
    excerpt: '及时发布致病力评估，重点人群加强免疫，养老机构开展健康监测；未出现医疗资源紧张，舆情总体平稳。' },
  { id: 'd9', title: '伊蚊媒介监测与控制技术方案', cat: '防控指南', pathogens: ['登革热', '基孔肯雅热', '寨卡'], org: '中国疾控中心', updated: '2025-04-10', chunks: 47, cited: 12,
    excerpt: '布雷图指数大于 20 时应开展应急灭蚊；城市社区以清除小型积水容器为重点。' },
]

