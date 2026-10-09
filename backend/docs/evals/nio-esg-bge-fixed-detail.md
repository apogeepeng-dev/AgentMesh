# 检索评测报告（真实语料）

> 生成时间：2026-10-09 03:01 UTC
> 口径说明：Recall@k 以**标注 quote** 为计数单位（分母与分块策略无关）；
> MRR / nDCG@k / HitRate 以 **chunk** 为计数单位（标准 IR 口径）。详见 `retrieval_metrics.py`。

## 评测配置

| 项 | 值 |
|---|---|
| 主口径 k | 5 |
| k 扫描 | [1, 3, 5] |
| 切块策略 | fixed（chunk_size/overlap = 500/50，max_tokens = 400） |
| Embedding | bge-m3（本地，1024 维，max_length=1024） |
| 向量库 | memory |
| 语料 | 5 篇 / 476 块 |
| 用例数 | 234 |

## 总览（主口径）

| 指标 | 值 |
|---|---|
| Recall@5 | 0.8376 |
| MRR | 0.6376 |
| nDCG@5 | 0.7358 |
| HitRate@5 | 0.8376 |
| 随机基线 Recall@5（估算） | 0.0105 |

## 语料构成

| 来源 | 页数 | 文字页 | 文字页占比 | 清洗后字符 | 页均 | 清洗移除 | 结论 |
|---|---|---|---|---|---|---|---|
| LIMS实验室资质使用手册.pdf | 19 | 18 | 95% | 8636 | 499 | 0.5% | 纳入 |
| LIMS年度试验使用手册.pdf | 7 | 7 | 100% | 3528 | 523 | 0.0% | 纳入 |
| LIMS系统使用操作手册.pdf | 15 | 15 | 100% | 2718 | 228 | 21.2% | 纳入 |
| NIO-2025-ESG-Report-Simplified-Chinese.pdf | 175 | 175 | 100% | 178236 | 1079 | 5.2% | 纳入 |
| 吉利LIMSECV计划操作指南.pdf | 36 | 17 | 47% | 1677 | 97 | 0.0% | 排除 |
| 吉利供应商行为准则-最新中英.pdf | 16 | 16 | 100% | 20572 | 1422 | 1.9% | 纳入 |
| 集团质量管理中心实验室简介.pdf | 10 | 0 | 0% | 0 | 0 | 0.0% | 排除 |

被排除的文档及原因：

- `吉利LIMSECV计划操作指南.pdf`：文字页占比 47% 低于门槛 60%（正文主体为图片）
- `集团质量管理中心实验室简介.pdf`：无文字层（扫描件或纯图片），已跳过

## 标注来源

- 生成方式：llm:deepseek-chat×234
- 审核状态：已审核 0 条 / 未审核 234 条
- 问题与原文的最大公共子串：7 字
- 说明：来源文件 nio-esg.jsonl

> ⚠️ **标注可信度提示**：本报告的标注为**模型自动生成且未经人工审核**。自动提问通常比真人提问更贴近文档，因此这里的分数**偏乐观**，适合做版本间对比（改前/改后），不宜当作对外宣称的绝对效果。建议人工抽检若干条并把 ``reviewed`` 置为 true 后再引用具体数值。

## k 扫描（同一批检索结果的不同 k 口径）

| k | Recall@k | MRR | nDCG@k | HitRate@k | 随机基线 Recall@k |
|---|---|---|---|---|---|
| 1 | 0.5171 | 0.5171 | 0.5171 | 0.5171 | 0.0021 |
| 3 | 0.7393 | 0.6154 | 0.6832 | 0.7393 | 0.0063 |
| 5 | 0.8376 | 0.6376 | 0.7358 | 0.8376 | 0.0105 |

## 分类指标（主口径）

| 业务域 | 查询数 | Recall@5 | MRR | nDCG@5 | HitRate@5 |
|---|---|---|---|---|---|
| AI治理 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| EHS管理 | 1 | 1.0000 | 0.2000 | 0.3869 | 1.0000 |
| ESG披露 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| ESG沟通 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 业务系统 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| 举报奖励 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 乘坐体验 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 乡村儿童关爱 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 产品体验运营 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 产品创新 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 产品安全 | 12 | 0.5833 | 0.3500 | 0.4066 | 0.5833 |
| 产学研合作 | 1 | 1.0000 | 1.0000 | 1.6309 | 1.0000 |
| 人员安全 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 人才发展 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| 人才培养 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 人才招聘 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| 人权管理 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 低碳物流 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| 低碳管理 | 1 | 1.0000 | 0.2000 | 0.3869 | 1.0000 |
| 供应链协作 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| 供应链管理 | 11 | 0.8182 | 0.7727 | 0.8301 | 0.8182 |
| 信息安全 | 3 | 1.0000 | 0.6111 | 0.7103 | 1.0000 |
| 信息安全宣贯 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 儿童权益 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 全球市场拓展 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| 公司治理 | 10 | 0.8000 | 0.5783 | 0.6948 | 0.8000 |
| 公平竞争 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 公益帮扶 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 公益平台 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 公益救灾 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 利益相关方沟通 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 制度管理 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 前瞻性陈述 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 可持续产品 | 1 | 1.0000 | 0.5000 | 1.0178 | 1.0000 |
| 可持续出行 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 可持续发展 | 4 | 0.5000 | 0.5000 | 1.2808 | 0.5000 |
| 可持续发展评估 | 1 | 1.0000 | 0.2000 | 0.3869 | 1.0000 |
| 可持续合规 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 合规举报 | 2 | 1.0000 | 0.6667 | 1.0000 | 1.0000 |
| 合规培训 | 2 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 合规审查 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 合规审计 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 合规治理 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 合规管理 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 合规经营 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 员工关怀 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| 员工发展 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| 员工培训 | 3 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 员工多样化 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 员工晋升 | 1 | 1.0000 | 0.2500 | 0.4307 | 1.0000 |
| 员工权益 | 7 | 0.8571 | 0.7857 | 0.8044 | 0.8571 |
| 员工构成 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 员工沟通 | 2 | 1.0000 | 0.3750 | 0.5308 | 1.0000 |
| 员工活动 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 员工流动率 | 1 | 1.0000 | 0.5000 | 1.1309 | 1.0000 |
| 员工满意度 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 员工激励 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 员工福利 | 2 | 0.5000 | 0.5000 | 0.5000 | 0.5000 |
| 员工管理 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 品牌体验 | 1 | 1.0000 | 0.2000 | 0.3869 | 1.0000 |
| 品牌定位 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| 售后服务 | 2 | 1.0000 | 0.6000 | 0.6934 | 1.0000 |
| 固件升级 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 固废管理 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 培训发展 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 多品牌战略 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 学术活动 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 安全排查 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 安全生产 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 客户服务 | 1 | 1.0000 | 1.0000 | 1.6309 | 1.0000 |
| 应急管理 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 废弃物管理 | 4 | 1.0000 | 0.8000 | 0.8467 | 1.0000 |
| 影响评估 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 循环材料 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 循环经济 | 3 | 0.6667 | 0.4444 | 0.7103 | 0.6667 |
| 招聘制度 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 换电机构 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 换电模式 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 收入韧性 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 数据合规 | 1 | 1.0000 | 0.2000 | 0.3869 | 1.0000 |
| 数据安全 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 数据治理 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 整车安全 | 1 | 1.0000 | 0.2500 | 0.4307 | 1.0000 |
| 整车质检 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 晋升机制 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 智能制造 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 智能感知 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 智能湿滑控制 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 智能驾驶 | 2 | 0.5000 | 0.5000 | 0.5000 | 0.5000 |
| 气候治理 | 2 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 气候风险 | 5 | 1.0000 | 0.9000 | 0.9262 | 1.0000 |
| 水资源管理 | 3 | 1.0000 | 1.0000 | 1.1436 | 1.0000 |
| 汽车产业转型 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 汽车安全 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 汽车标准 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 汽车软件 | 1 | 1.0000 | 0.2500 | 0.4307 | 1.0000 |
| 沟通培训 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 涂装工艺 | 2 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 清洁能源 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 环境管理 | 9 | 0.8889 | 0.6111 | 0.6804 | 0.8889 |
| 生产调度 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 用户与社区 | 1 | 1.0000 | 0.5000 | 1.9485 | 1.0000 |
| 用户共创 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 用户沟通 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 用户社群 | 2 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 电池升级 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 电池安全 | 2 | 0.5000 | 0.5000 | 0.5000 | 0.5000 |
| 电池管理 | 1 | 1.0000 | 1.0000 | 1.5000 | 1.0000 |
| 电池续航 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 知识产权 | 2 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 碰撞测试 | 3 | 1.0000 | 0.8333 | 1.0059 | 1.0000 |
| 碳排放 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 碳排放管理 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 社会招聘 | 1 | 1.0000 | 1.0000 | 1.6309 | 1.0000 |
| 社会责任 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 科技奖励 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 空气净化 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 管理团队 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 系统思维 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 绩效评估 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 绿色物流 | 2 | 1.0000 | 0.6250 | 0.7153 | 1.0000 |
| 绿色环保 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| 绿色能源 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| 绿色运输 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 能效提升 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 能源服务 | 2 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 能源消耗 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 能源管理 | 5 | 1.0000 | 0.7000 | 0.7723 | 1.0000 |
| 营销合规 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 薪酬公平 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 薪酬福利 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 薪酬管理 | 1 | 1.0000 | 0.2000 | 0.3869 | 1.0000 |
| 行业论坛 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 补能网络 | 2 | 1.0000 | 0.5000 | 0.8809 | 1.0000 |
| 被动安全 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 认证证书 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 证书有效期 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 负责任营销 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| 质量与成本 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 质量管理 | 4 | 0.5000 | 0.3000 | 0.3467 | 0.5000 |
| 质量闭环 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 车身工艺 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 轻量化安全 | 1 | 1.0000 | 0.3333 | 0.5000 | 1.0000 |
| 辅助驾驶 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 隐私保护 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 雨洪管理 | 1 | 1.0000 | 0.5000 | 0.6309 | 1.0000 |
| 零填埋认证 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 风险管理 | 2 | 1.0000 | 0.7500 | 0.8155 | 1.0000 |

## 未完全命中的查询（badcase 候选）

共 38 条：

| 用例 | 业务域 | 查询 | 未覆盖的标注 |
|---|---|---|---|
| NIO-2025-ESG-Report-Simplified-Chinese-06 | 社会责任 | 蔚来认为持久的商业成功需要建立在哪些负责的基础之上？ | `必须建立在对用户负责、对社会负责、对未来负责的基础之上` |
| NIO-2025-ESG-Report-Simplified-Chinese-07 | 产品安全 | 蔚来在智能驾驶和电池热管理方面，依据什么标准来定义可靠性？ | `蔚来均以行业最高冗余标准定义可靠性` |
| NIO-2025-ESG-Report-Simplified-Chinese-11 | 公司治理 | 蔚来由多少位专家组成的委员会来保障技术应用合规可靠并具前瞻性？ | `由近 30 位专家领航，确保技术应用的合规、可靠与前瞻。` |
| NIO-2025-ESG-Report-Simplified-Chinese-12 | 用户社群 | 蔚来用户社群每周平均开展多少场活动，参与人数达到多少？ | `平均每周举办活动超过 1,300 场，参与用户超过 2 万人` |
| NIO-2025-ESG-Report-Simplified-Chinese-45 | 能源服务 | 蔚来为将来接入电网需求响应和车网互动等高级能源服务做了哪些技术准备？ | `也为未来参与电网需求响应、车网互动（V2G, Vehicle to Grid）等高级能源服务奠定技术基础。` |
| NIO-2025-ESG-Report-Simplified-Chinese-49 | 产品安全 | 蔚来在可持续发展报告中，将哪些内容归入配附件部分？ | `配附件
安全
标识
安全
网络
安全` |
| NIO-2025-ESG-Report-Simplified-Chinese-50 | 产品安全 | 蔚来在电池从原材料到整个系统的制造过程中，采用了什么措施来保证各环节符合设计要求并且可以追溯？ | `原材料、电芯到整个电池系统，均采用最严格的标准及控制计划，确保各环节都满足设计要求且可追溯。` |
| NIO-2025-ESG-Report-Simplified-Chinese-51 | 产品安全 | 蔚来在车辆内部安装了哪种系统，能够实时监测底盘状况并智能调整悬架高度来避免碰撞？ | `可实时监控车辆底盘状态与路况，并智能调节悬架高度以预防磕碰` |
| NIO-2025-ESG-Report-Simplified-Chinese-53 | 换电机构 | 蔚来在换电机构设计上遵循了哪些原则，并设定了哪些设计目标？ | `蔚来严格遵循安全、质量、体验原则，制定了可靠性、方便性以及耐久性等换电机构设计目标。` |
| NIO-2025-ESG-Report-Simplified-Chinese-55 | 电池安全 | 电池在极端条件下会不会从车身上掉下来，以及换电操作能重复多少次、覆盖多少里程？ | `在极限工况下，电池不会从车身脱离` |
| NIO-2025-ESG-Report-Simplified-Chinese-56 | 人员安全 | 蔚来在可持续发展报告中，把人员安全放在哪个目录下？ | `人员安全。` |
| NIO-2025-ESG-Report-Simplified-Chinese-72 | 用户沟通 | 蔚来通过哪些渠道与用户互动并收集反馈意见？ | `公司网站及社交媒体新闻` |
| NIO-2025-ESG-Report-Simplified-Chinese-79 | 循环经济 | 企业在电池从生产到回收的整个过程中进行管理，同时推动资源高效利用与循环经济，这属于哪个议题？ | `E5 资源利用与循环经济 • 电池全生命周期管理` |
| NIO-2025-ESG-Report-Simplified-Chinese-80 | 智能驾驶 | 蔚来在智能辅助驾驶方面采取了哪些措施来提升用户体验？ | `蔚来持续升级智能辅助驾驶技术架构，并开展智能辅助驾驶芯片自研，为用户带来更安全、更舒适、更便捷的智能驾驶使用体验。` |
| NIO-2025-ESG-Report-Simplified-Chinese-109 | 质量管理 | 蔚来在报告期内获得了哪些质量方面的认可？ | `报告期内，蔚来的质量管理及表现获得国内外权威机构认可，获得多项质量奖项。` |
| NIO-2025-ESG-Report-Simplified-Chinese-112 | 质量管理 | 在新能源汽车领域，质量管控通常涵盖哪些具体方面？ | `软件系统质量 充换电系统质量 整车质量 智能硬件质量 电驱系统质量 电池系统质量 前期开发质量 合作伙伴质量 制造物流质量 用户服务质量` |
| NIO-2025-ESG-Report-Simplified-Chinese-115 | 质量与成本 | 蔚来在哪些方面持续达成并优化了量与成本指标？ | `量与成本指标持续达成与优化。` |
| NIO-2025-ESG-Report-Simplified-Chinese-120 | 可持续发展 | 蔚来在2025年的可持续发展报告里，有哪些主要板块和亮点内容？ | `目录 可持续发展管理 品质与共创 包容与共荣 合规与治理 附录用户与社区 环境与自然创新与循环专题致辞关于本报告 你好，我是可持续的蔚来 542025 可持续发展亮点` |
| NIO-2025-ESG-Report-Simplified-Chinese-148 | 供应链管理 | 在合作伙伴正式合作之前，企业会从哪些核心方面对其进行综合评估？ | `对潜在合作伙伴的质量能力、工程能力、供应能力、财务状况、运营与商务风险等核心维度开展综合评估` |
| NIO-2025-ESG-Report-Simplified-Chinese-167 | 行业论坛 | 蔚来在CNCC上组织了哪类主题的论坛活动？ | `蔚来举办 CNCC 智能电动汽车论坛` |
| NIO-2025-ESG-Report-Simplified-Chinese-180 | 可持续出行 | 蔚来在哪些地区加快换电线路建设，以提升当地新能源车主的补能体验？ | `蔚来加速建设布局高海拔地区换电线路，为该地区新能源用户提供更加稳定、便捷的补能服务。` |
| NIO-2025-ESG-Report-Simplified-Chinese-189 | 培训发展 | 蔚来在提升顾问团队服务能力时，围绕哪三个方向开展培训，并采用什么方式结合？ | `围绕岗位能力、产品理解与驾驶技能三大方向，结合线上学习与线下实训` |
| NIO-2025-ESG-Report-Simplified-Chinese-193 | 产品体验运营 | 蔚来在用户反馈和产品体验运营方面建立了什么机制，由哪些团队共同参与？ | `公司已建立覆盖公司层面的产品体验运营机制，由用户运营、产品及研发团队共同参` |
| NIO-2025-ESG-Report-Simplified-Chinese-194 | 用户社群 | 蔚来是如何借助社群与用户建立联系并让用户参与品牌建设的？ | `阳光、活跃、高黏性的社群是蔚来与用户沟通的桥梁。` |
| NIO-2025-ESG-Report-Simplified-Chinese-208 | 能源服务 | 企业在完善充电桩和换电站等设施、探索V2G技术应用方面，主要目的是什么？ | `持续完善充电桩与换电站等基础设施布局，提升能源服务可得性与体验；并探索V2G 等技术应用，支持电网调度、增强用能稳定性。` |
| NIO-2025-ESG-Report-Simplified-Chinese-221 | 供应链管理 | 企业如何通过材料回收和供应链协作来减少材料相关的碳排放？ | `建立材料闭环回收体系，提升再生材料使用比例，并向供应链合作伙伴传递低碳开发要求` |
| NIO-2025-ESG-Report-Simplified-Chinese-261 | 产品安全 | 如何通过系统化手段对整车全生命周期内的有害物质进行合规监控，从而保障产品满足环保法规并降低用户健康风险？ | `将复杂的有害物质要求通过数据管理形式配置在系统内，并结合预置风险分析逻辑开展管控，可高效实现整车全生命周期的有害物质合规监控与保障` |
| NIO-2025-ESG-Report-Simplified-Chinese-264 | 员工权益 | 蔚来在雇佣员工时，需要遵守哪些国家和地区的法律法规？ | `蔚来始终坚持依法合规雇佣，严格遵守中国境内《中华人民共和国劳动法》《中华人民共和国劳动合同法》，以及德国《工作时间法》《最低工资法》《德国民法典》等运营地` |
| NIO-2025-ESG-Report-Simplified-Chinese-269 | 薪酬福利 | 公司为员工提供的薪酬水平在行业中处于什么位置，能否满足员工家庭的基本生活开支？ | `公司薪酬策略对标行业市场薪酬中位值及以上水平，员工平均月度综合收入（含基本工资、绩效奖金等）持续高于当地社会平均工资的合理区间，基本覆盖员工及其家庭在衣食住行、教育医疗等方面的基本生活需求` |
| NIO-2025-ESG-Report-Simplified-Chinese-270 | 员工福利 | 2025年员工体检中，除了常规项目外，还增加了哪些需要自己付费的专项检查组合，以及面向家属的新套餐有哪些？ | `2025 年度体检新增自费加项包（心脏关爱加项包、三高预警加项包、肺部深度筛查加项包）与新增家属套餐（关爱父母精选套餐、关爱父母尊享套餐）` |
| NIO-2025-ESG-Report-Simplified-Chinese-271 | 人权管理 | 蔚来如何对待举报人，以及多久公开一次人权管理方面的进展？ | `我们严禁任何形式的、对举报人的打击报复行为。蔚来定期通过官网及ESG报告披露人权管理进展。` |
| NIO-2025-ESG-Report-Simplified-Chinese-312 | 应急管理 | 蔚来在应急管理方面建立了怎样的组织架构，并针对哪些重点风险场景进行应对？ | `公司已建立职责清晰的应急管理架构，并围绕生产安全事件、火灾、交通事故等重点风险场` |
| NIO-2025-ESG-Report-Simplified-Chinese-330 | 公益帮扶 | 蔚来在安徽开展了哪些与公益和帮扶相关的行动？ | `蔚来发起“榫卯图书馆”公益项目 蔚来赴安徽调研与精准帮扶实践` |
| NIO-2025-ESG-Report-Simplified-Chinese-374 | 数据治理 | 蔚来在数据治理方面采用了什么设计理念，并据此明确了哪些流程？ | `全面融入“隐私保护默认设计”（Privacy by Design）理念，明确投诉处理机制、个人信息主体权利响应流程，数据出境流程，数据对外披露流程` |
| NIO-2025-ESG-Report-Simplified-Chinese-379 | 环境管理 | 某公司披露的温室气体排放数据中，范围一的排放量在最近三个报告期分别是多少吨二氧化碳当量？ | `温室气体排放量 （范围一） tCO2e 30,607.64  28,826.07  1,781.57  29,738.10  27,561.23  2,176.87  27,555.35` |
| NIO-2025-ESG-Report-Simplified-Chinese-387 | 员工多样化 | 在员工多样化统计中，男性员工和女性员工的人数分别是多少？ | `男性 人 26,952  33,843  23,020` |
| NIO-2025-ESG-Report-Simplified-Chinese-392 | 可持续发展 | 企业在可持续发展方面的战略规划、治理架构以及与利益相关方的交流分别对应哪些章节编号？ | `1.1 可持续发展战略 2 - 22` |
| NIO-2025-ESG-Report-Simplified-Chinese-394 | 公司治理 | 在合规与治理方面，公司治理中关于董事会构成有哪些具体指标？ | `董事会独立性
女性董事占比` |

## 逐查询明细（主口径）

| 用例 | 查询 | Recall | RR | nDCG | 命中 | top-1 chunk |
|---|---|---|---|---|---|---|
| NIO-2025-ESG-Report-Simplified-Chinese-01 | 蔚来在2025年发布的这份报告，其正式名称是什么？ | 1.00 | 1.00 | 1.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-0` |
| NIO-2025-ESG-Report-Simplified-Chinese-02 | 蔚来在可持续发展中，如何通过创新推动资源循环利用？ | 1.00 | 1.00 | 1.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-8` |
| NIO-2025-ESG-Report-Simplified-Chinese-03 | 哪些词语或表达方式可以帮助识别前瞻性陈述？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-2` |
| NIO-2025-ESG-Report-Simplified-Chinese-04 | 这家公司在编写报告时，除了参照IFRS S2，还参考了哪些国际议题并结合自身什么情况？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-2` |
| NIO-2025-ESG-Report-Simplified-Chinese-05 | 读者可以通过什么邮箱地址向蔚来反馈意见，以帮助改进ESG报告和表现？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-3` |
| NIO-2025-ESG-Report-Simplified-Chinese-06 | 蔚来认为持久的商业成功需要建立在哪些负责的基础之上？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-7` |
| NIO-2025-ESG-Report-Simplified-Chinese-07 | 蔚来在智能驾驶和电池热管理方面，依据什么标准来定义可靠性？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-133` |
| NIO-2025-ESG-Report-Simplified-Chinese-08 | 企业采取多品牌战略，主要是为了达成什么目标？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-13` |
| NIO-2025-ESG-Report-Simplified-Chinese-11 | 蔚来由多少位专家组成的委员会来保障技术应用合规可靠并具前瞻性？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-328` |
| NIO-2025-ESG-Report-Simplified-Chinese-12 | 蔚来用户社群每周平均开展多少场活动，参与人数达到多少？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-194` |
| NIO-2025-ESG-Report-Simplified-Chinese-13 | 蔚来旗下各品牌分别面向什么市场定位？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-13` |
| NIO-2025-ESG-Report-Simplified-Chinese-20 | 蔚来在可持续发展方面有哪些管理内容？ | 1.00 | 1.00 | 2.56 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-18` |
| NIO-2025-ESG-Report-Simplified-Chinese-22 | 蔚来在2025年的可持续发展成果中，哪个板块涉及用户与社区？ | 1.00 | 0.50 | 1.95 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-194` |
| NIO-2025-ESG-Report-Simplified-Chinese-23 | 蔚来在能源管理方面通过了哪项体系认证，覆盖了哪些工厂和场地？ | 1.00 | 0.25 | 0.43 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-223` |
| NIO-2025-ESG-Report-Simplified-Chinese-24 | 这家公司在全球范围内有多少名员工（包括全职和兼职）？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-23` |
| NIO-2025-ESG-Report-Simplified-Chinese-28 | 天工、魔方、天瞳、天探分别对应哪些智能制造相关的系统或平台？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-27` |
| NIO-2025-ESG-Report-Simplified-Chinese-31 | 怎样让多辆车一起喷漆，既满足个性化需求又实现批量生产，还能保证客户准时取车？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-29` |
| NIO-2025-ESG-Report-Simplified-Chinese-32 | 同色连续喷涂时，平均每批车辆数从多少台增加到多少台，效率提升了多少？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-29` |
| NIO-2025-ESG-Report-Simplified-Chinese-33 | 在汽车涂装生产中，分色存储区采用平面库布局时，车辆排序面临什么困难，导致面漆换色频率大约被限制在多少台每次？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-29` |
| NIO-2025-ESG-Report-Simplified-Chinese-34 | 蔚来自研的智能检验系统叫什么名字，它能在多短时间内完成多少个检测项目和细分检查点？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-32` |
| NIO-2025-ESG-Report-Simplified-Chinese-37 | 在质量管理中，不合格项被发现后如何实时同步到天探系统，并生成问题记录？返工处理完成后如果验证未通过，会有什么后果？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-35` |
| NIO-2025-ESG-Report-Simplified-Chinese-38 | 蔚来超感系统采用什么布局和设计来减少视觉盲区并提升环境感知？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-37` |
| NIO-2025-ESG-Report-Simplified-Chinese-40 | 蔚来在提示用户规范使用智能辅助驾驶功能时，强调了哪些关键概念？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-128` |
| NIO-2025-ESG-Report-Simplified-Chinese-43 | 蔚来在高速公路上建成了怎样的换电网络布局？ | 1.00 | 0.50 | 1.13 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-172` |
| NIO-2025-ESG-Report-Simplified-Chinese-44 | 蔚来在第四代换电站的顶部安装了多少面积的光伏组件？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-43` |
| NIO-2025-ESG-Report-Simplified-Chinese-45 | 蔚来为将来接入电网需求响应和车网互动等高级能源服务做了哪些技术准备？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-44` |
| NIO-2025-ESG-Report-Simplified-Chinese-46 | 蔚来在报告期末累计建成了多少换电站和充电桩，并且参与了哪些地区的电力市场服务？ | 1.00 | 0.25 | 0.43 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-42` |
| NIO-2025-ESG-Report-Simplified-Chinese-49 | 蔚来在可持续发展报告中，将哪些内容归入配附件部分？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-0` |
| NIO-2025-ESG-Report-Simplified-Chinese-50 | 蔚来在电池从原材料到整个系统的制造过程中，采用了什么措施来保证各环节符合设计要求并且可以追溯？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-174` |
| NIO-2025-ESG-Report-Simplified-Chinese-51 | 蔚来在车辆内部安装了哪种系统，能够实时监测底盘状况并智能调整悬架高度来避免碰撞？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-100` |
| NIO-2025-ESG-Report-Simplified-Chinese-53 | 蔚来在换电机构设计上遵循了哪些原则，并设定了哪些设计目标？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-6` |
| NIO-2025-ESG-Report-Simplified-Chinese-55 | 电池在极端条件下会不会从车身上掉下来，以及换电操作能重复多少次、覆盖多少里程？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-49` |
| NIO-2025-ESG-Report-Simplified-Chinese-56 | 蔚来在可持续发展报告中，把人员安全放在哪个目录下？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-24` |
| NIO-2025-ESG-Report-Simplified-Chinese-58 | 为什么乘用车追尾卡车时容易造成严重伤亡？ | 1.00 | 0.25 | 0.43 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-57` |
| NIO-2025-ESG-Report-Simplified-Chinese-59 | 在车辆发生低速碰撞时，如何通过车身设计来减少关键部件的损伤并节省车主的修理开销？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-57` |
| NIO-2025-ESG-Report-Simplified-Chinese-63 | 蔚来如何将ESG核心议题融入战略与业务，从而巩固公司长期发展的治理根基？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-61` |
| NIO-2025-ESG-Report-Simplified-Chinese-66 | 企业里负责ESG事务的决策、规划与执行三个层级分别由哪些机构承担？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-65` |
| NIO-2025-ESG-Report-Simplified-Chinese-68 | 蔚来通过哪些方式与不同利益相关方保持日常沟通？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-66` |
| NIO-2025-ESG-Report-Simplified-Chinese-70 | 企业在高校合作伙伴方面关注哪些议题，又通过什么方式沟通回应？ | 1.00 | 1.00 | 1.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-67` |
| NIO-2025-ESG-Report-Simplified-Chinese-71 | 企业在电池从生产到回收的整个过程中进行管理，属于哪个可持续发展议题？ | 1.00 | 1.00 | 1.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-174` |
| NIO-2025-ESG-Report-Simplified-Chinese-72 | 蔚来通过哪些渠道与用户互动并收集反馈意见？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-66` |
| NIO-2025-ESG-Report-Simplified-Chinese-75 | 在评估相关影响时，哪个维度用来体现不同时间段内出现的几率，而哪个维度需要全面权衡？ | 1.00 | 0.20 | 0.39 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-73` |
| NIO-2025-ESG-Report-Simplified-Chinese-76 | 在评估某个议题对社会和环境造成的影响时，可以划分出哪些不同规模的影响等级？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-73` |
| NIO-2025-ESG-Report-Simplified-Chinese-77 | 蔚来在双重重要性分析中，除了识别风险与影响，还纳入了哪些已在运营和治理中落地的管控与减缓手段来评估降低效果？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-74` |
| NIO-2025-ESG-Report-Simplified-Chinese-79 | 企业在电池从生产到回收的整个过程中进行管理，同时推动资源高效利用与循环经济，这属于哪个议题？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-174` |
| NIO-2025-ESG-Report-Simplified-Chinese-80 | 蔚来在智能辅助驾驶方面采取了哪些措施来提升用户体验？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-39` |
| NIO-2025-ESG-Report-Simplified-Chinese-85 | 蔚来在报告期末拥有的专利中，已获得授权的数量是多少？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-82` |
| NIO-2025-ESG-Report-Simplified-Chinese-86 | 蔚来在海外商标维权方面取得了哪些司法成果？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-82` |
| NIO-2025-ESG-Report-Simplified-Chinese-88 | 2025年蔚来在省部级科技奖励和行业权威技术奖方面取得了什么成果？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-84` |
| NIO-2025-ESG-Report-Simplified-Chinese-89 | 蔚来在推进车辆轻量化时，如何同时保障碰撞安全性能？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-58` |
| NIO-2025-ESG-Report-Simplified-Chinese-90 | 乐道 L90 的电池容量和综合续航里程分别是多少，能效表现如何？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-86` |
| NIO-2025-ESG-Report-Simplified-Chinese-91 | 蔚来全新ES8的白车身重量和扭转刚度分别是多少？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-87` |
| NIO-2025-ESG-Report-Simplified-Chinese-92 | 蔚来在2025年与哪些伙伴合作，推动什么材料的规模化回收利用？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-88` |
| NIO-2025-ESG-Report-Simplified-Chinese-94 | 萤火虫车型使用的Clean+织物材料中，回收成分占多大比例？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-86` |
| NIO-2025-ESG-Report-Simplified-Chinese-97 | 换电电池包的快换接口耐久测试次数相比国家标准提高了多少？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-93` |
| NIO-2025-ESG-Report-Simplified-Chinese-99 | 铝材料循环利用累计减少了多少吨碳排放？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-88` |
| NIO-2025-ESG-Report-Simplified-Chinese-101 | 哪家企业发布了关于汽车产业绿色低碳循环智能化转型的蓝皮书？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-97` |
| NIO-2025-ESG-Report-Simplified-Chinese-102 | 哪家汽车品牌率先通过自主研发实现了大规模整车固件空中升级？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-98` |
| NIO-2025-ESG-Report-Simplified-Chinese-103 | 车辆在通过狭窄路段时，如何让驾驶员不用低头就能看清轮毂周围情况？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-99` |
| NIO-2025-ESG-Report-Simplified-Chinese-104 | 车辆在湿滑路面上行驶时，有哪些功能可以主动介入以减弱横向水滑并提升平顺性？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-100` |
| NIO-2025-ESG-Report-Simplified-Chinese-106 | 全新ES8如何让第二排和第三排的乘客都能享受到舒适的乘坐感受？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-132` |
| NIO-2025-ESG-Report-Simplified-Chinese-107 | 蔚来在人工智能方面坚持什么理念，并建立了怎样的治理与防护体系来保障技术合规可靠可控？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-105` |
| NIO-2025-ESG-Report-Simplified-Chinese-108 | 智能座舱如何保障用户隐私数据在手机、车机和云端之间的安全？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-104` |
| NIO-2025-ESG-Report-Simplified-Chinese-109 | 蔚来在报告期内获得了哪些质量方面的认可？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-106` |
| NIO-2025-ESG-Report-Simplified-Chinese-110 | 蔚来在2025年获得了什么奖项，并且公司内部哪个角色负责质量战略制定、重大质量投资决策以及跨部门协调？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-106` |
| NIO-2025-ESG-Report-Simplified-Chinese-112 | 在新能源汽车领域，质量管控通常涵盖哪些具体方面？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-117` |
| NIO-2025-ESG-Report-Simplified-Chinese-115 | 蔚来在哪些方面持续达成并优化了量与成本指标？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-31` |
| NIO-2025-ESG-Report-Simplified-Chinese-117 | 蔚来在2025年的可持续发展报告里，有哪些值得关注的表现？ | 1.00 | 1.00 | 2.56 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-0` |
| NIO-2025-ESG-Report-Simplified-Chinese-120 | 蔚来在2025年的可持续发展报告里，有哪些主要板块和亮点内容？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-0` |
| NIO-2025-ESG-Report-Simplified-Chinese-122 | 蔚来在质量管理方面获得了哪项体系认证？ | 1.00 | 0.20 | 0.39 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-117` |
| NIO-2025-ESG-Report-Simplified-Chinese-129 | 公司治理架构中，决策层、运营层和执行层分别由哪些人员或角色负责？ | 1.00 | 0.25 | 0.43 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-64` |
| NIO-2025-ESG-Report-Simplified-Chinese-131 | 蔚来在车身结构上采取了哪些措施来保障乘员舱安全？ | 1.00 | 0.20 | 0.39 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-104` |
| NIO-2025-ESG-Report-Simplified-Chinese-134 | 蔚来汽车如何通过备份系统在主系统失效时保障驾驶安全？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-130` |
| NIO-2025-ESG-Report-Simplified-Chinese-135 | 蔚来ET9在车身结构上采用了什么设计，使其抗扭性能显著优于同级别车型？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-131` |
| NIO-2025-ESG-Report-Simplified-Chinese-136 | 全新 ES8 在安全设计上如何确保事故后车门能及时打开？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-132` |
| NIO-2025-ESG-Report-Simplified-Chinese-137 | 在电池安全设计上，企业如何通过测试工况库和设计标准来超越行业与国标要求？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-48` |
| NIO-2025-ESG-Report-Simplified-Chinese-139 | 车内空气净化系统能过滤掉哪些微小颗粒和螨虫，又具备什么功能来去除细菌、霉菌和异味？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-135` |
| NIO-2025-ESG-Report-Simplified-Chinese-140 | 乐道 L90 是按照哪些安全评测体系的最高要求进行开发的？ | 1.00 | 0.25 | 0.43 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-220` |
| NIO-2025-ESG-Report-Simplified-Chinese-142 | 车辆安全测试中，涉及50公里时速的碰撞项目有哪些？ | 1.00 | 1.00 | 1.39 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-138` |
| NIO-2025-ESG-Report-Simplified-Chinese-143 | 在车辆安全测试中，针对不同速度下正面偏置碰撞和侧面柱碰分别采用了哪些具体参数？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-138` |
| NIO-2025-ESG-Report-Simplified-Chinese-144 | 在车辆碰撞测试中，针对侧面和后方分别采用了哪些速度与重叠比例的移动壁障工况？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-140` |
| NIO-2025-ESG-Report-Simplified-Chinese-145 | 车辆在侧碰翻滚后，电池包在哪些方面表现出色，并且高压系统会怎样？ | 1.00 | 0.25 | 0.43 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-49` |
| NIO-2025-ESG-Report-Simplified-Chinese-146 | 蔚来打算在哪几年间把近地化合作伙伴的占比提高到多少？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-142` |
| NIO-2025-ESG-Report-Simplified-Chinese-148 | 在合作伙伴正式合作之前，企业会从哪些核心方面对其进行综合评估？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-145` |
| NIO-2025-ESG-Report-Simplified-Chinese-149 | 蔚来对合作伙伴在量产阶段会开展哪些审核来保障供应稳定与高质量？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-119` |
| NIO-2025-ESG-Report-Simplified-Chinese-150 | 在供应链质量保障与持续优化方面，企业需要从哪些能力维度来构建指标框架？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-146` |
| NIO-2025-ESG-Report-Simplified-Chinese-153 | 蔚来对供应链合作伙伴提出了哪些可持续方面的要求？ | 1.00 | 1.00 | 1.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-149` |
| NIO-2025-ESG-Report-Simplified-Chinese-155 | 蔚来在日常经营中如何推动供应链合作伙伴构成的多样化，并为哪些类型的企业创造更多发展机会？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-151` |
| NIO-2025-ESG-Report-Simplified-Chinese-156 | 蔚来在开展可持续发展方面的通用尽职调查时，主要参考了哪些国际组织的公约或准则？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-152` |
| NIO-2025-ESG-Report-Simplified-Chinese-157 | 蔚来在报告期内依据哪些标准，对合作伙伴的可持续评估体系进行了升级？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-153` |
| NIO-2025-ESG-Report-Simplified-Chinese-158 | 在评估合作伙伴时，宏观层面需要考察哪些与制造地及行业特性相关的风险因素？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-154` |
| NIO-2025-ESG-Report-Simplified-Chinese-159 | 企业如何与核心伙伴实现信息互通来降低供应中断风险并提升链条抗压能力？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-155` |
| NIO-2025-ESG-Report-Simplified-Chinese-161 | 蔚来在推动产业链发展方面，如何与合作伙伴开展协同创新？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-142` |
| NIO-2025-ESG-Report-Simplified-Chinese-166 | 中国计算机领域规格最高、参与人数最多的学术会议是什么？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-162` |
| NIO-2025-ESG-Report-Simplified-Chinese-167 | 蔚来在CNCC上组织了哪类主题的论坛活动？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-161` |
| NIO-2025-ESG-Report-Simplified-Chinese-168 | 蔚来为支持高校车队参加国际比赛设立了什么奖项？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-164` |
| NIO-2025-ESG-Report-Simplified-Chinese-169 | 线控转向系统的规范化定义是由哪项国家标准提出的，该标准何时开始正式实施？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-165` |
| NIO-2025-ESG-Report-Simplified-Chinese-171 | 蔚来在补能方面追求的核心目标是什么？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-6` |
| NIO-2025-ESG-Report-Simplified-Chinese-173 | 蔚来在换电模式下，用户如何根据不同的出行需求调整电池配置？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-169` |
| NIO-2025-ESG-Report-Simplified-Chinese-174 | 蔚来累计为用户提供了多少次电池升级服务？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-170` |
| NIO-2025-ESG-Report-Simplified-Chinese-179 | 通过换电体系对不同容量电池进行大均衡，能带来哪些环保效益？ | 1.00 | 0.50 | 1.02 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-169` |
| NIO-2025-ESG-Report-Simplified-Chinese-180 | 蔚来在哪些地区加快换电线路建设，以提升当地新能源车主的补能体验？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-170` |
| NIO-2025-ESG-Report-Simplified-Chinese-181 | 公司针对营销内容制定了什么合规风控文件，并对常见营销形式有哪些要求？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-177` |
| NIO-2025-ESG-Report-Simplified-Chinese-182 | 蔚来法务部针对营销宣传合规，面向全体员工开展了什么形式的培训活动？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-343` |
| NIO-2025-ESG-Report-Simplified-Chinese-187 | 截至报告期末，蔚来在全球累计布局了多少家服务中心？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-183` |
| NIO-2025-ESG-Report-Simplified-Chinese-188 | 蔚来通过哪些方式为用户提供车辆维修保养和应急充电服务？ | 1.00 | 0.20 | 0.39 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-180` |
| NIO-2025-ESG-Report-Simplified-Chinese-189 | 蔚来在提升顾问团队服务能力时，围绕哪三个方向开展培训，并采用什么方式结合？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-185` |
| NIO-2025-ESG-Report-Simplified-Chinese-190 | 蔚来在2025年如何围绕服务质量和客户保护来完善满意度管理？ | 1.00 | 1.00 | 1.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-186` |
| NIO-2025-ESG-Report-Simplified-Chinese-193 | 蔚来在用户反馈和产品体验运营方面建立了什么机制，由哪些团队共同参与？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-189` |
| NIO-2025-ESG-Report-Simplified-Chinese-194 | 蔚来是如何借助社群与用户建立联系并让用户参与品牌建设的？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-194` |
| NIO-2025-ESG-Report-Simplified-Chinese-196 | 蔚来打造的生活方式品牌，其目标是什么？ | 1.00 | 0.20 | 0.39 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-11` |
| NIO-2025-ESG-Report-Simplified-Chinese-197 | 2025年NIO Life与创客团队合作开展了几个项目，推出了哪些产品？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-192` |
| NIO-2025-ESG-Report-Simplified-Chinese-198 | 蔚来社区里由用户共同参与、整合餐饮、玩乐和住宿等商家资源来提供多种优惠体验的项目叫什么？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-193` |
| NIO-2025-ESG-Report-Simplified-Chinese-201 | 蔚来建立气候治理架构的目的是什么？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-196` |
| NIO-2025-ESG-Report-Simplified-Chinese-204 | 企业如何提升自身在气候变化方面的管理能力，并定期向哪个机构汇报相关工作进展？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-199` |
| NIO-2025-ESG-Report-Simplified-Chinese-205 | 企业为应对极端天气事件频发等急性气候风险，采取了哪些应对举措？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-200` |
| NIO-2025-ESG-Report-Simplified-Chinese-206 | 企业面对营业收入下滑和气候信息披露要求收紧，可以采取哪些措施来增强收入韧性？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-204` |
| NIO-2025-ESG-Report-Simplified-Chinese-208 | 企业在完善充电桩和换电站等设施、探索V2G技术应用方面，主要目的是什么？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-172` |
| NIO-2025-ESG-Report-Simplified-Chinese-209 | 当跨境数据合规要求趋严时，企业可能面临哪些管理上的挑战？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-202` |
| NIO-2025-ESG-Report-Simplified-Chinese-210 | 企业如何在全球市场中保持竞争优势并拓展新的增长空间？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-206` |
| NIO-2025-ESG-Report-Simplified-Chinese-212 | 企业在环境与减排方面如何争取政策支持并降低温室气体排放？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-207` |
| NIO-2025-ESG-Report-Simplified-Chinese-213 | 蔚来在能源结构优化和制造工厂减排方面采取了哪些措施来提升可再生能源使用？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-208` |
| NIO-2025-ESG-Report-Simplified-Chinese-214 | 蔚来第四代换电站配备的光伏组件面积和年发电量大约是多少？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-43` |
| NIO-2025-ESG-Report-Simplified-Chinese-216 | 针对蔚来公司开展物理风险情景分析时，采用了联合国政府间气候变化专门委员会提出的哪几种典型浓度路径与代表性浓度路径组合情景？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-212` |
| NIO-2025-ESG-Report-Simplified-Chinese-217 | 企业在气候相关风险识别中，将风险划分为哪两大类，并具体归集了哪些风险类型？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-212` |
| NIO-2025-ESG-Report-Simplified-Chinese-218 | 在应对气候变化时，需要采取哪些风险防控和应急管理手段来增强适应能力？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-213` |
| NIO-2025-ESG-Report-Simplified-Chinese-219 | 蔚来在哪些省市评估了换电站的气候风险，以便提前发现自然灾害并融入后续研发？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-214` |
| NIO-2025-ESG-Report-Simplified-Chinese-221 | 企业如何通过材料回收和供应链协作来减少材料相关的碳排放？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-88` |
| NIO-2025-ESG-Report-Simplified-Chinese-222 | 在制造园区内，如何通过数字化手段推动物流运输与仓储的能效管理，并集成光伏与储能技术？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-243` |
| NIO-2025-ESG-Report-Simplified-Chinese-225 | 企业在低碳发展方面参与了哪些国际互认机制，并推动了什么理念？ | 1.00 | 0.20 | 0.39 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-197` |
| NIO-2025-ESG-Report-Simplified-Chinese-226 | 蔚来在报告期内采用了哪项国际标准来量化与报告温室气体排放？ | 1.00 | 0.25 | 0.43 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-221` |
| NIO-2025-ESG-Report-Simplified-Chinese-227 | 蔚来2024年和2025年基于位置的自身运营温室气体排放量分别是多少吨二氧化碳当量？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-222` |
| NIO-2025-ESG-Report-Simplified-Chinese-229 | 哪些工厂和试验室获得了三星级零填埋认证？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-224` |
| NIO-2025-ESG-Report-Simplified-Chinese-230 | 蔚来在制造端用什么指标衡量能源绩效，并借助自研系统实现哪些数据的精细采集与动态监测？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-225` |
| NIO-2025-ESG-Report-Simplified-Chinese-232 | 总装车间和E1工厂分别采取了哪些措施来降低能耗、提升能源使用效率？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-227` |
| NIO-2025-ESG-Report-Simplified-Chinese-235 | 蔚来为管理水资源设定了什么量化指标，并如何跟踪其表现？ | 1.00 | 1.00 | 1.43 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-230` |
| NIO-2025-ESG-Report-Simplified-Chinese-236 | 2025年哪些工厂的中水回用量合计超过13万立方米？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-231` |
| NIO-2025-ESG-Report-Simplified-Chinese-238 | 蔚来在F3工厂推进海绵工厂建设时，采取了哪些因地制宜的设施布局，主要想达到什么效果？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-233` |
| NIO-2025-ESG-Report-Simplified-Chinese-239 | 把废弃的杯子重新利用，是用什么方式让环保理念变成实际行动的？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-237` |
| NIO-2025-ESG-Report-Simplified-Chinese-240 | 公司如何优化办公点老旧设备的能效，并在上海试验室推进光伏用电？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-234` |
| NIO-2025-ESG-Report-Simplified-Chinese-241 | 蔚来在环境合规方面依据哪部法律来管理固体废物污染？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-236` |
| NIO-2025-ESG-Report-Simplified-Chinese-242 | 含油金属屑和废胶包装桶分别采用了什么处理方式来实现环保合规？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-237` |
| NIO-2025-ESG-Report-Simplified-Chinese-244 | 在 EDS 产线的 EOL 台架测试中，预检和终检油站系统如何协同实现油品循环利用，从而降低废润滑油产生量？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-239` |
| NIO-2025-ESG-Report-Simplified-Chinese-246 | 蔚来在废弃物管理方面设定了什么年度目标，并如何落实到各运营场所？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-241` |
| NIO-2025-ESG-Report-Simplified-Chinese-248 | 2025年，哪座工厂的仓库顶部安装了4.9兆瓦光伏？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-243` |
| NIO-2025-ESG-Report-Simplified-Chinese-250 | 企业如何借助项目采购和合作管理，带动合作伙伴一起增强绿色运输能力？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-245` |
| NIO-2025-ESG-Report-Simplified-Chinese-251 | 蔚来在报告期内的干线运输装载率是多少，累计减碳量达到多少吨？ | 1.00 | 0.25 | 0.43 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-221` |
| NIO-2025-ESG-Report-Simplified-Chinese-252 | 2025年，哪些车型借助共享包装减少了多少碳排放？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-247` |
| NIO-2025-ESG-Report-Simplified-Chinese-258 | 欧盟针对报废汽车和化学品管理分别出台了哪两部法规？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-392` |
| NIO-2025-ESG-Report-Simplified-Chinese-260 | 企业如何确保不合格的零部件和整车不进入市场？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-255` |
| NIO-2025-ESG-Report-Simplified-Chinese-261 | 如何通过系统化手段对整车全生命周期内的有害物质进行合规监控，从而保障产品满足环保法规并降低用户健康风险？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-255` |
| NIO-2025-ESG-Report-Simplified-Chinese-262 | 蔚来在打造怎样的工作氛围时，还强调为员工提供健康与安全方面的保障？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-303` |
| NIO-2025-ESG-Report-Simplified-Chinese-263 | 蔚来在报告期末的员工构成中，女性人数和占比分别是多少？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-383` |
| NIO-2025-ESG-Report-Simplified-Chinese-264 | 蔚来在雇佣员工时，需要遵守哪些国家和地区的法律法规？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-259` |
| NIO-2025-ESG-Report-Simplified-Chinese-265 | 公司为落实多元包容理念，出台了哪些文件并将原则融入哪些规范？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-260` |
| NIO-2025-ESG-Report-Simplified-Chinese-266 | 蔚来在保障员工对歧视和骚扰问题知情与申诉方面，除了明确制度、举报途径和管理办法外，还采取了哪些持续性的职场行为规范措施？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-260` |
| NIO-2025-ESG-Report-Simplified-Chinese-267 | 蔚来在禁止使用童工方面，依据哪些国际公约和原则，并采取了什么具体管理措施？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-262` |
| NIO-2025-ESG-Report-Simplified-Chinese-269 | 公司为员工提供的薪酬水平在行业中处于什么位置，能否满足员工家庭的基本生活开支？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-293` |
| NIO-2025-ESG-Report-Simplified-Chinese-270 | 2025年员工体检中，除了常规项目外，还增加了哪些需要自己付费的专项检查组合，以及面向家属的新套餐有哪些？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-310` |
| NIO-2025-ESG-Report-Simplified-Chinese-271 | 蔚来如何对待举报人，以及多久公开一次人权管理方面的进展？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-266` |
| NIO-2025-ESG-Report-Simplified-Chinese-272 | 蔚来为了保障应聘者在招聘过程中受到公平对待，制定并执行了哪些制度文件？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-267` |
| NIO-2025-ESG-Report-Simplified-Chinese-274 | 蔚来在2025年通过哪种招聘方式收到了超过一百万份来自世界各地的求职简历？ | 1.00 | 1.00 | 1.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-269` |
| NIO-2025-ESG-Report-Simplified-Chinese-275 | 报告期内有多少名员工成功获得了职位晋升？ | 1.00 | 0.25 | 0.43 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-23` |
| NIO-2025-ESG-Report-Simplified-Chinese-277 | 蔚来在推行多品牌战略时，如何根据各子品牌的不同发展阶段和用人需求来安排人才招聘？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-272` |
| NIO-2025-ESG-Report-Simplified-Chinese-283 | 员工绩效评估中，EI和VI分别侧重什么，以及如何保证评估结果的客观公正？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-276` |
| NIO-2025-ESG-Report-Simplified-Chinese-284 | 公司在调整组织架构时，为保障员工合法权益提供了什么样的安置方案？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-278` |
| NIO-2025-ESG-Report-Simplified-Chinese-285 | 蔚来为员工职业规划搭建的体系叫什么，覆盖多少个职位类别？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-290` |
| NIO-2025-ESG-Report-Simplified-Chinese-286 | 蔚来在报告期内对哪些职业发展、组织架构及指数说明类制度进行了修订完善？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-280` |
| NIO-2025-ESG-Report-Simplified-Chinese-287 | 销售顾问的晋升周期和评估频率是如何安排的？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-281` |
| NIO-2025-ESG-Report-Simplified-Chinese-289 | 蔚来通过什么方式帮助员工不断进步，并促使他们把价值观落实到平时的工作中？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-283` |
| NIO-2025-ESG-Report-Simplified-Chinese-290 | 蔚来通过什么方式从全体员工中选出12名价值践行者？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-284` |
| NIO-2025-ESG-Report-Simplified-Chinese-294 | 哪些课程涉及了解他人性格与行为风格？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-288` |
| NIO-2025-ESG-Report-Simplified-Chinese-296 | 蔚来为一线员工提供了哪些学历和技能方面的支持？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-279` |
| NIO-2025-ESG-Report-Simplified-Chinese-297 | 什么样的学习旅程设计能帮助参与者从个人角度转变为系统思考，并掌握组织运作与团队配合的规律？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-291` |
| NIO-2025-ESG-Report-Simplified-Chinese-299 | 在薪酬评估中，如何从制度设计上降低主观因素导致的性别薪酬差异？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-293` |
| NIO-2025-ESG-Report-Simplified-Chinese-301 | 决定员工薪酬水平的四个关键维度分别是什么？ | 1.00 | 0.20 | 0.39 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-275` |
| NIO-2025-ESG-Report-Simplified-Chinese-302 | 公司为员工提供了哪些便利与关爱方面的福利？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-297` |
| NIO-2025-ESG-Report-Simplified-Chinese-304 | 蔚来如何通过沟通机制来加强员工对公司的认同感？ | 1.00 | 0.25 | 0.43 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-298` |
| NIO-2025-ESG-Report-Simplified-Chinese-306 | 蔚来2024年面向全球员工发放了多少份满意度调查问卷，参与率和有效问卷回收率分别是多少？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-300` |
| NIO-2025-ESG-Report-Simplified-Chinese-308 | 蔚来在周年庆期间如何实现全球办公空间的氛围联动，并开展了什么员工沟通活动？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-302` |
| NIO-2025-ESG-Report-Simplified-Chinese-309 | 蔚来在2025年举办的员工活动覆盖了多少个办公点位，累计参与人次是多少？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-302` |
| NIO-2025-ESG-Report-Simplified-Chinese-312 | 蔚来在应急管理方面建立了怎样的组织架构，并针对哪些重点风险场景进行应对？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-363` |
| NIO-2025-ESG-Report-Simplified-Chinese-313 | 公司建立了什么体系来覆盖全部业务场景并控制风险、提升绩效？ | 1.00 | 0.20 | 0.39 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-309` |
| NIO-2025-ESG-Report-Simplified-Chinese-314 | 蔚来开展的专项排查行动覆盖了哪些安全风险领域？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-308` |
| NIO-2025-ESG-Report-Simplified-Chinese-316 | 蔚来为员工家属提供了哪些健康相关的套餐和加项服务？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-310` |
| NIO-2025-ESG-Report-Simplified-Chinese-321 | 蔚来用户基金会通过什么方式推动公益项目走向规范化和长期化？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-315` |
| NIO-2025-ESG-Report-Simplified-Chinese-327 | 蔚来为应对气候变化的公益行动中，投入了多少资金用于地震应急救助？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-321` |
| NIO-2025-ESG-Report-Simplified-Chinese-330 | 蔚来在安徽开展了哪些与公益和帮扶相关的行动？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-321` |
| NIO-2025-ESG-Report-Simplified-Chinese-331 | 针对乡村留守儿童和困境儿童，每年计划提供多少次服务？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-325` |
| NIO-2025-ESG-Report-Simplified-Chinese-332 | 蔚来公司的董事会下设了哪些专门委员会来协助其履行职责？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-326` |
| NIO-2025-ESG-Report-Simplified-Chinese-333 | 蔚来在挑选和任命董事时，除了能力之外还会考虑哪些方面的多样性？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-327` |
| NIO-2025-ESG-Report-Simplified-Chinese-334 | 公司董事会目前有多少名成员，其中独立董事占多大比例？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-328` |
| NIO-2025-ESG-Report-Simplified-Chinese-336 | 公司从哪几个维度推进风险管理，并采用哪些方式开展相关工作？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-332` |
| NIO-2025-ESG-Report-Simplified-Chinese-338 | 汽车企业在应对地缘政治和科技方面的风险时，采取了哪些措施，并如何安排审计工作？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-332` |
| NIO-2025-ESG-Report-Simplified-Chinese-339 | 公司如何检验合规与风险管理培训的学习效果，并对优秀者采取什么措施？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-333` |
| NIO-2025-ESG-Report-Simplified-Chinese-340 | 蔚来在开展业务时，需要遵循哪些法律法规？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-326` |
| NIO-2025-ESG-Report-Simplified-Chinese-343 | 公司如何确保各运营基地的合规管理团队有效履职，以及由哪个部门向董事会和首席合规官报告商业道德风险？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-337` |
| NIO-2025-ESG-Report-Simplified-Chinese-345 | 报告期内，公司有没有出现违反公平竞争的行为或相关法律纠纷？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-339` |
| NIO-2025-ESG-Report-Simplified-Chinese-347 | 公司对全体在职人员包括正式、实习和第三方员工，每年安排多长时间的培训，并且没有通过的人会有什么后果？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-341` |
| NIO-2025-ESG-Report-Simplified-Chinese-349 | 企业如何确保第三方员工与内部员工在合规培训上遵循相同标准？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-343` |
| NIO-2025-ESG-Report-Simplified-Chinese-350 | 公司为员工、合作伙伴等提供了哪些反映不当行为或合规问题的途径？ | 1.00 | 1.00 | 1.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-344` |
| NIO-2025-ESG-Report-Simplified-Chinese-352 | 蔚来员工举报后，涉案人员被移交司法机关且涉及金额超过五百万元，举报人经过什么机构批准可以获得奖金？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-345` |
| NIO-2025-ESG-Report-Simplified-Chinese-353 | 在蔚来，用户可以通过哪些渠道提交合规方面的举报？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-345` |
| NIO-2025-ESG-Report-Simplified-Chinese-355 | 公司在新国标发布后第一时间做了什么来确保整车和OTA升级等模块的信息安全合规？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-358` |
| NIO-2025-ESG-Report-Simplified-Chinese-360 | 某认证证书的主证书编号是多少，初始注册日期是哪天？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-354` |
| NIO-2025-ESG-Report-Simplified-Chinese-362 | 这份证书从哪一天开始生效，到哪一天失效，并且需要满足什么条件才能持续有效？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-356` |
| NIO-2025-ESG-Report-Simplified-Chinese-363 | 国际标准化组织发布的哪两项管理体系分别涉及信息安全和隐私保护？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-352` |
| NIO-2025-ESG-Report-Simplified-Chinese-367 | 如何借助自然语言处理与知识图谱技术，帮助安全分析师提高合规审查的准确度和自动化程度？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-361` |
| NIO-2025-ESG-Report-Simplified-Chinese-368 | 某企业业务覆盖了哪些核心系统，涉及多少服务器和终端设备？ | 1.00 | 0.33 | 0.50 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-340` |
| NIO-2025-ESG-Report-Simplified-Chinese-371 | 报告期内，公司在数据安全和网络安全方面是否出现过事故或受到处罚？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-364` |
| NIO-2025-ESG-Report-Simplified-Chinese-372 | 蔚来在第三方数据处理中，如何确保对方在整个流程里受到约束、能够被追责并接受核验？ | 1.00 | 0.20 | 0.39 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-370` |
| NIO-2025-ESG-Report-Simplified-Chinese-373 | 公司通过哪些方式让全体员工持续接受信息安全方面的日常提醒与学习？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-366` |
| NIO-2025-ESG-Report-Simplified-Chinese-374 | 蔚来在数据治理方面采用了什么设计理念，并据此明确了哪些流程？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-350` |
| NIO-2025-ESG-Report-Simplified-Chinese-375 | 处理个人敏感信息时，在存储、共享、披露以及保存时长方面分别有哪些要求？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-368` |
| NIO-2025-ESG-Report-Simplified-Chinese-379 | 某公司披露的温室气体排放数据中，范围一的排放量在最近三个报告期分别是多少吨二氧化碳当量？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-221` |
| NIO-2025-ESG-Report-Simplified-Chinese-380 | 基于市场的范围一和范围二温室气体排放合计是多少吨二氧化碳当量？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-373` |
| NIO-2025-ESG-Report-Simplified-Chinese-382 | 天然气在非可再生能源中的总消耗量，按制造与非制造分类，三个统计周期分别是多少兆瓦时？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-376` |
| NIO-2025-ESG-Report-Simplified-Chinese-384 | 公司每百万营收对应的工业废水排放量在三年间分别是多少？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-379` |
| NIO-2025-ESG-Report-Simplified-Chinese-385 | 这家公司有害废弃物的总量和强度分别是多少？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-379` |
| NIO-2025-ESG-Report-Simplified-Chinese-386 | 工业用水的循环使用比例达到了多少？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-380` |
| NIO-2025-ESG-Report-Simplified-Chinese-387 | 在员工多样化统计中，男性员工和女性员工的人数分别是多少？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-382` |
| NIO-2025-ESG-Report-Simplified-Chinese-388 | 公司管理团队中女性所占比例分别是多少？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-23` |
| NIO-2025-ESG-Report-Simplified-Chinese-389 | 按性别划分，男性员工的总流动率分别是多少？ | 1.00 | 0.50 | 1.13 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-382` |
| NIO-2025-ESG-Report-Simplified-Chinese-390 | 2023年至2025年间，高级管理或专业人员中参加培训的员工比例分别是多少？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-384` |
| NIO-2025-ESG-Report-Simplified-Chinese-391 | 劳务派遣员工在二十万工时下的损工事故率是多少？ | 1.00 | 1.00 | 1.00 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-385` |
| NIO-2025-ESG-Report-Simplified-Chinese-392 | 企业在可持续发展方面的战略规划、治理架构以及与利益相关方的交流分别对应哪些章节编号？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-67` |
| NIO-2025-ESG-Report-Simplified-Chinese-393 | 在环境管理方面，涉及哪些认证以及对应的条款编号？ | 1.00 | 0.25 | 0.43 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-388` |
| NIO-2025-ESG-Report-Simplified-Chinese-394 | 在合规与治理方面，公司治理中关于董事会构成有哪些具体指标？ | 0.00 | 0.00 | 0.00 | ❌ | `NIO-2025-ESG-Report-Simplified-Chinese-327` |
| NIO-2025-ESG-Report-Simplified-Chinese-395 | 在废弃物产生总量的统计中，涉及了哪些编号？ | 1.00 | 0.20 | 0.39 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-379` |
| NIO-2025-ESG-Report-Simplified-Chinese-396 | 哪些标准或法规涉及汽车软件升级的通用技术要求？ | 1.00 | 0.25 | 0.43 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-392` |
| NIO-2025-ESG-Report-Simplified-Chinese-397 | 哪些国际标准或国内法规涉及隐私保护、合规管理以及公司治理方面的要求？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-392` |
| NIO-2025-ESG-Report-Simplified-Chinese-398 | 在涉及未成年人保护以及企业运营合规的领域，哪些国际公约、国内法律和规范性文件被同时列出？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-392` |
| NIO-2025-ESG-Report-Simplified-Chinese-399 | 蔚来在员工回聘和内部招聘方面分别有哪些制度文件？ | 1.00 | 0.50 | 0.63 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-269` |
| NIO-2025-ESG-Report-Simplified-Chinese-400 | 蔚来在董事会构成、供应链责任、组织管理、员工平等、贸易合规和薪酬治理等方面制定了哪些内部制度文件？ | 1.00 | 0.20 | 0.39 | ✅ | `NIO-2025-ESG-Report-Simplified-Chinese-395` |
