# 检索与引用质量评测结果

> 更新日期：2026-12-23 · 评测口径：**严格 Recall@k（只取前 k 条检索切片）+ 证据池命中分开报告**
> 所有数字均为本地复现线上混合检索管线（BM25 + Dense → RRF → Cross-Encoder）的**实测**结果，非估算。

## 一、指标口径说明（先读这一节）

- **`Recall@k`**：严格在 `retrieved[:k]` 个检索切片上计算命中期望页的比例。旧报告写的 `0.86` 实际在未截断的候选集上计算（未严格切 `[:5]`），同一旧 22 题严格口径实测为 **0.841**。
- **`any_page_hit`**：证据池（检索页 + 摘要引用页合并后的整页池）中至少包含 1 个期望页的比例。它**只是“证据沾边率”**，不是 LLM 答案引用准确率。
- **`full_page_hit`**：证据池覆盖该题**全部**期望页的比例。
- **`cross_paper_coverage_at_k`**：跨论文题前 `k` 条检索结果覆盖期望论文的比例，用来检验是否被文件名字母序偏置挤占。
- **负样本题**（`negative: true` 或 `expected` 为空）不参与上述正样本均值，单独计数；其拒答/证据不足声明在答案级评测中统计。
- 结果 JSON 的 `meta` 记录 `dataset_sha256` 与 `chunks_sha256`，保证题集与语料版本可对账。

## 二、评测语料与题集

主语料为线上 `er` 主题真实入库的 2 篇论文（从 Pinecone 恢复，共 **1131 个切片**）：

| 论文 | 页 | 切片 |
|------|----|------|
| The Robots are Here: Navigating the Generative AI Revolution in Computing Education（ITiCSE 2023） | 51 | 783 |
| Robotic Telescopes in Education | 42 | 348 |

题集版本：

- **旧题集** `eval/questions_er.jsonl`：22 题（19 单篇英文 + 3 跨论文英文）。
- **扩充题集 v2** `eval/questions_er_v2.jsonl`：**50 题 = 40 正样本 + 10 库内无答案负样本**。
  - 跨论文题 **12 道**；中文提问英文论文 **5 道**；含多轮追问 `history` 样本。
  - 所有 `expected` 页码均在 `eval/chunks_er.json` 原文切片中逐条核对关键词后标注。
  - 10 道负样本覆盖 CRISPR、mRNA 疫苗、AlphaFold、区块链、量子纠缠、海洋酸化、托卡马克、中微子振荡、海底热液、JWST，均已确认核心术语不在语料正文出现。

## 三、检索基线实测结果

### 1. 旧 22 题：严格口径复算（改动后代码）

结果文件：`eval/baseline_er.json`（明细含 sha256 指纹）。

| 指标 | 数值 | 说明 |
|------|------|------|
| Recall@5（严格前 5 条切片） | **0.841** | 旧口径未严格截断报为 0.864 |
| MRR | **0.733** | |
| 证据池整页召回 | **0.864** | |
| any_page_hit（≥1 期望页） | **0.909** | 即旧称“引用命中率”，非答案引用准确率 |
| full_page_hit（全部期望页） | **0.818** | |
| 跨论文 Recall@5（3 题） | **0.333** | 跨论文样本过少，仅作参考 |
| 跨论文前 5 条论文覆盖率 | **1.000** | 轮转交错改造前实测为 0.50（字母序偏置） |

### 2. 扩充 50 题 v2 题集（当前主基线）

结果文件：`eval/baseline_er_v2.json` 与 `eval/bm25_compare_er_v2.json`。

| 指标 | 数值 |
|------|------|
| 正样本数 / 负样本数 / 跨论文数 | 40 / 10 / 12 |
| Recall@5（严格前 5 条切片） | **0.713** |
| MRR | **0.621** |
| 证据池整页召回 | **0.787** |
| any_page_hit（≥1 期望页） | **0.875** |
| full_page_hit（全部期望页） | **0.700** |
| 单篇子集 Recall@5（28 题） | **0.839** |
| 跨论文子集 Recall@5（12 题） | **0.417** |
| 跨论文前 5 条论文覆盖率 | **1.000** |

纯 BM25 切词对照（`compare_bm25.py`，同一 v2 题集）：按字符切词 Recall@5 = **0.025**、MRR = **0.025**；按词切词 Recall@5 = **0.633**、MRR = **0.532**。

> 注意：BM25 `0.00 → 0.77`（旧 22 题实测 `0.000 → 0.765`）只是**历史切词缺陷修复的前后对照**，不能当作当前检索系统进步幅度宣传。当前跨论文页级 Recall@5 仍偏弱（0.417），主要受跨论文问题表述抽象、单页多主题竞争影响；前 5 条论文覆盖率已达 1.0，说明轮转交错消除了“某篇论文完全进不了前 5”的结构性偏置，下一步是提升组内页码命中精度，而不是继续加配额规则。

> 切分对照结论（2026-12-23，离线 5 组实验，未改主链路）：用桌面原 PDF 重切 600 字得到 1133 块，Recall@5 / 跨论文 Recall@5 与线上基线完全一致（0.7125 / 0.4167），排除解析器差异；按章节切 900 字（overlap 120）得到 645 块后，总体 Recall@5 降至 **0.604**、跨论文降至 **0.264**；加 `[Section: ...]` 前缀后为 **0.658 / 0.361**（仅 MRR 0.621→0.640 略升），仍全面低于基线。因此**否决章节感知切分**，不再微调 chunk_size / overlap 攻跨论文指标。问答内核随后在检索层引入跨论文比较题的子查询分解（见第四节）。

## 四、答案级引用评测（第二批新增）

入口：`eval/run_qa_eval.py`，直接调用与线上共用的 `services.qa.run_qa`。

确定性指标（无需 LLM judge）：

- `invalid_citation_leak_rate`：经代码清洗后的最终答案里仍出现账本外 `[S#]` 的答案比例（设计目标恒为 **0**，单测已覆盖兜底失效时的抓漏逻辑）。
- `raw_invalid_citation_rate`：模型原始输出曾编造账本外 `[S#]` 的答案比例（衡量模型幻觉频率与代码兜底价值）。
- `cited_expected_page_hit_rate`：正样本有效 `[S#]` 引用至少命中 1 个期望证据页的比例（仅统计有引用的回答）。
- `negative_unsupported_marker_rate`：负样本回答明确声明“未见/未覆盖/证据不足”的比例。

加 `--judge` 时额外用 `temperature=0.0` 的 LLM 按固定 rubric 输出 `judge_citation_support_rate`（引用支持率）与 `judge_negative_abstention_correct_rate`（负样本拒答正确率）。

### 实测结果（DeepSeek `deepseek-chat`，50 题全量，`--judge --workers 4`）

结果文件：`eval/qa_eval_v2.json`（含每题清洗后答案、原始无效编号明细、耗时与 sha256 指纹，`meta.llm_judge = true`）。评测前摘要统一预热生成并禁用上云，未写入 Pinecone。

当前主链路包含**跨论文比较题子查询分解**（`services/qa.py`）：全库范围 `chat` 模式下，先用低温 LLM 判断是否为跨论文比较题并给出每篇论文一条英文关键词检索式（非比较题或解析失败自动回退原全库检索）；将原全库结果按论文分组，与该篇子查询检索结果做篇内 RRF 融合，再按篇轮转交错。纯检索层（`run_local.py`）不走该逻辑，基线仍为 0.713 / 跨论文 0.417。

| 指标 | 实测值 | 较子查询改造前（同题同管线） |
|------|--------|------|
| **清洗后无效引用泄漏率** `invalid_citation_leak_rate` | **0.000**（0 / 50） | 0.000 → 0.000，达标 |
| **模型原始无效引用率** `raw_invalid_citation_rate` | **0.000**（0 / 50） | 0.000 → 0.000，本批模型未编过账本外编号 |
| 正样本引用率 `positive_citation_rate` | **1.000**（40 / 40） | 1.000 → 1.000 |
| 引用页命中期望页率 `cited_expected_page_hit_rate` | **0.875**（35 / 40） | 0.825（33/40）→ **0.875** |
| 负样本证据不足声明率 `negative_unsupported_marker_rate` | **1.000**（10 / 10） | 1.000 → 1.000 |
| **Judge 引用支持率** `judge_citation_support_rate` | **0.931**（未四舍五入 0.9313） | 0.920（0.9205）→ **0.931**（judge 为 DeepSeek 低温自评，非人工盲评） |
| **Judge 负样本拒答正确率** | **1.000**（10 / 10） | 1.000 → 1.000 |
| 证据池切片级 `recall@5` / `mrr`（正样本 40 题） | **0.750 / 0.686** | 0.725 / 0.623 → **0.750 / 0.686** |
| 端到端单题平均耗时 | **约 6.65 秒**（全 50 题均值；正样本均值约 7.44 秒） | 全题均值 5.72 秒 → 6.65 秒（跨论文题多一次规划调用，均值约 10.1s → 13.5s） |

跨论文子集（12 题）同题对比：

- 证据池 `recall@5` **0.417 → 0.500**，`mrr` **0.350 → 0.561**，`any_page_hit` **0.833 → 0.917**；引用页命中期望页率 **0.750 → 0.833**，judge 支持率 **0.839 → 0.896**。典型改善：`x-12`（总体结论对比）judge **0.55 → 0.95**，`x-06`（局限与效度对比）**0.72 → 0.85**；非跨论文 28 题证据池召回完全不变（Recall@5 0.857），judge 支持率 0.955→0.946 属低温自评正常波动（`gen-04` 0.6→0.9，`gen-13` 0.9→0.75）。
- 剩余 5 道「引用了证据但未落在期望页」的真实短板：
  - **个别抽象跨论文题仍未覆盖**：`x-09`（混合中文追问，考点分散在两篇的具体页）证据池 recall@5 仍为 0；子查询用了英文关键词且拆得很长，反而稀释了原问题里的独特线索（如 `171 students`、`57 instructors` 在 `x-10` 中被长检索式冲淡）。
  - **部分「未命中期望页」是期望页标注单一或模型诚实降级**：`zh-gen-2`（三个数据库）与 `zh-gen-3`（量化变化）模型明确写了「在本次提供的原文证据中未见」，只引用相邻页线索，没有硬编答案——这比强行给错引用更安全。
  - `gen-11`（APPS strict accuracy）模型从非期望页引用了 **10.8%** 而非期望页数值，属于跨表格页检索错位导致的具体数值风险，核对关键数字时仍需点开来源卡片确认。

## 五、复现命令

```bash
# 1. 旧 22 题严格口径检索基线（离线本地模型，无需 Pinecone）
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python eval/run_local.py \
  --chunks eval/chunks_er.json --dataset eval/questions_er.jsonl \
  --out eval/baseline_er.json

# 2. v2 扩充 50 题检索基线与 BM25 对照
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python eval/run_local.py \
  --chunks eval/chunks_er.json --dataset eval/questions_er_v2.jsonl --out eval/baseline_er_v2.json
python eval/compare_bm25.py \
  --chunks eval/chunks_er.json --dataset eval/questions_er_v2.jsonl --out eval/bm25_compare_er_v2.json

# 3. 答案级 [S#] 引用评测（需要 DEEPSEEK_API_KEY；加 --judge 开启 LLM 评审）
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python eval/run_qa_eval.py \
  --chunks eval/chunks_er.json --dataset eval/questions_er_v2.jsonl \
  --judge --workers 4 --out eval/qa_eval_v2.json
```

## 六、边界与已知限制

- 本地用 `InMemoryVectorStore` 复现线上检索/重排逻辑，未走 Pinecone 网络往返，耗时不代表线上延迟。
- 当前负样本“证据不足标记”用关键词匹配，只能作粗筛；严格判定以 `--judge` 的 LLM rubric 为准。
- `all-MiniLM-L6-v2` 为英文模型，中文提问英文论文的切片级 Recall@5 偏弱（v2 中 4 道中文单篇题有 3 道前 5 条未命中，但整页证据池仍有 3 道覆盖期望页），多语言 Embedding 属于第三批候选改造项，需先以本基线对比再决定是否更换。
