# 检索质量评测结果（在实际部署的库上实测）

> 生成日期：2026-12-22 · 评测口径：**实测**（本地复现线上检索管线，非估算）
> 主数据 = 线上 `er` 主题真实入库的两篇论文；另附 education robot 扩展集作稳健性佐证。

## 一、评测设置（主数据）

- **语料**：线上 `er` 主题真实入库的 2 篇论文，从 Pinecone 恢复，共 **1131 个切片**：
  | 论文 | 页 | 切片 |
  |------|----|------|
  | The Robots are Here: Navigating the Generative AI Revolution in Computing Education（ITiCSE 2023） | 51 | 783 |
  | Robotic Telescopes in Education | 42 | 348 |
- **题集**：`eval/questions_er.jsonl`，**22 题**（19 单篇 + 3 跨论文），每题标注期望证据页。
  题目用英文——系统 BM25 与 Embedding 均英文导向，英文题公平衡量管线能力。
- **指标**（页级，1 基页码）：`Recall@5`、`MRR`、`整页召回`、`引用命中率`。

## 二、核心结果（主数据）

### 1. BM25 切词修复：优化前后对比（`compare_bm25.py`）

早期 BM25 按**单个字符**切分，英文关键词匹配失效；修复后按词切分
（英文按词、中文二元组、去停用词）。同一题集、纯 BM25 检索对照：

| 指标 | 优化前（按字符） | 优化后（按词） | 提升 |
|------|-----------------|---------------|------|
| Recall@5 | 0.00 | **0.77** | **+0.77** |
| MRR | 0.00 | **0.66** | **+0.66** |

> 汇报亮点：**修复前 BM25 几乎检索不到目标证据（0%），修复后 Recall@5 达 77%。**

### 2. 完整混合检索基线（`run_local.py`）

BM25 + Dense 向量 → RRF 融合 → Cross-Encoder 重排（与线上一致）：

| 指标 | 数值 |
|------|------|
| Recall@5 | **0.86** |
| MRR | **0.77** |
| 整页召回 | **0.85** |
| 引用命中率 | **0.96**（22 题中 21 题命中） |

> 汇报亮点：**完整管线 Recall@5 达 86%，96% 的问题能给出可核对的页码证据。**

## 三、稳健性佐证（education robot 扩展集）

另用 3 篇教育机器人论文（Robotic Telescopes / Mobile Robots in Education / Lego EV3，
550 切片、25 题，`questions.jsonl`）独立复测，结论一致：

| 指标 | BM25 修复前 → 后 | 完整混合基线 |
|------|-----------------|-------------|
| Recall@5 | 0.08 → 0.74 | 0.85 |
| MRR | 0.09 → 0.69 | 0.83 |
| 引用命中率 | — | 0.96 |

两套语料、两套题集结论一致，说明提升不是偶然。

## 四、复现方式

```bash
# 主数据：从线上恢复真实库切片（需 PINECONE_API_KEY）
python eval/prepare_data.py --topic er --out eval/chunks_er.json
python eval/compare_bm25.py --chunks eval/chunks_er.json --dataset eval/questions_er.jsonl --out eval/bm25_compare_er.json
python eval/run_local.py  --chunks eval/chunks_er.json --dataset eval/questions_er.jsonl --out eval/baseline_er.json
python eval/make_charts.py                       # 默认出真实库图表（_er 后缀）
# 扩展集（无需密钥）
python eval/fetch_papers.py --ids 1702.04835 1710.03064 1610.09610 --out eval/chunks_edu.json
python eval/make_charts.py --bm25 bm25_compare.json --baseline baseline.json --suffix ""
```

模型下载若受阻：设 `HF_ENDPOINT=https://hf-mirror.com` 与 `HF_HUB_DISABLE_XET=1`，并临时关闭代理。

## 五、口径与边界（汇报时如实说明）

- 本地用 `InMemoryVectorStore` 复现线上检索/重排逻辑，未走 Pinecone 网络往返，耗时不代表线上延迟。
- 题集为人工标注期望页，主数据 22 题，属**领域内小规模评测**；扩大题集可进一步稳固结论。
- 中文提问检索英文论文偏弱（Embedding 仅英文），是已知限制，列为后续多语言升级方向。
