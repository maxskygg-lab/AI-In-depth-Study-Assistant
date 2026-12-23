# 📖 学术文献研读智能体

基于 **RAG + 混合检索重排** 的学术文献检索与深度研读工具（Streamlit 网页应用）。
把 arXiv 检索、Semantic Scholar 引用数据、PDF 入库、多论文对比问答、文献关系图谱整合在一个页面里，
覆盖「找论文 → 读论文 → 问论文 → 记笔记」的完整科研流程。

> 项目曾用名「AI 深度研读助手 v5（DeepSeek Kernel）」，仓库曾用名 `AI-v5-DeepSeek-Kernel-`；详细目录规范、命名约定与完整文件树见 [docs/README.md](docs/README.md)。

[![CI](https://github.com/maxskygg-lab/AI-In-depth-Study-Assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/maxskygg-lab/AI-In-depth-Study-Assistant/actions/workflows/ci.yml)

**在线体验**：<https://znxrlnv5dlnfxrhmvhhqhe.streamlit.app/>

![界面概览](docs/assets/overview.png)

---

## 最近更新

| 日期 | 变更 |
|------|------|
| 2026-12 | **证据与引用闭环改造**：问答核心抽为无 Streamlit 依赖的 `services/qa.py` + `services/evidence.py`；检索页保底、摘要引用页补槽的证据池；`[S#]` 编号账本与代码级无效引用剔除，后端真实来源卡片；追问改写双路召回、摘要按主题与内容签名缓存；跨论文轮转交错消除文件名字母序偏置；评测改为严格 Recall@5 并区分 `any_page_hit`/`full_page_hit`，新增 50 题 v2 题集（含中文与负样本）与答案级引用评测。 |
| 2026-12 | **界面视觉升级**：重建整套设计系统。页首改为全页唯一的深色 hero 锚点，确立 `canvas → surface → raised → hero` 四层高度模型；阴影统一为「发丝描边 + 接触阴影 + 环境阴影」三段式；修正了 Streamlit 1.37 容器选择器误伤导致的「框中框」问题，并恢复了此前从未生效的提示条语义色。 |
| 2026-11 | 权重可调的相关性/引用量配比、检索结果导出与批量下载 |
| 2026-10 | 主题级云端持久化：主题注册表、笔记、页级清单分别落库，刷新或换设备后自动恢复 |

---

## 应用场景

| 项目 | 说明 |
|------|------|
| 服务对象 | 科研人员、研究生，以及需要短时间内读懂多篇论文的人 |
| 典型场景 | 文献调研（找论文、看引用脉络）、单篇精读（提问并核对页码）、多篇对比（对比矩阵与综述）、结论沉淀（笔记） |
| 解决的问题 | 检索、筛选、对比、核对出处全靠手工；直接把 PDF 丢给通用聊天模型容易编造、且无法定位到具体页码 |

### 试用步骤

1. **学术检索 & 图谱**：输入关键词（如 `robot education`），可展开高级筛选选择学科或期刊/会议，点击检索；结果按相关性、引用量、时效性加权排序，并可查看引文图谱。
2. **研读空间**：在左侧新建研究主题并上传 PDF（可多篇），系统逐页解析、切块入库，同时生成页级清单。
3. **提问**：选择「单篇精读」或「全库对比」后直接提问，回答会给出论文与页码；展开「资料体检」可查看总页数、空页、低质量页与切片数。
4. **我的笔记**：把结论保存为笔记。刷新页面或换设备后，主题、已入库论文、笔记与页级清单都会从云端恢复。

---

## 核心功能

| 标签页 | 能力 | 说明 |
|--------|------|------|
| 🔍 学术检索 & 图谱 | 关键词检索、权重调节、引用量/质量排序、关系图谱 | 语义相关度与引用量可在 0–100% 间自由配比；节点图展示引用与关联文献 |
| 📖 研读空间 | PDF 入库、页级清单、资料体检、单篇精读、多篇对比、综述生成 | 按「研究主题」隔离的独立向量空间，支持跨论文对比与结构化综述 |
| 📌 我的笔记 | 标签化笔记、按主题/标签筛选 | 研读过程中的结论可沉淀为可检索笔记 |

**研读空间的关键设计**

- **主题级空间隔离**：每个主题对应一个独立的 Pinecone namespace，数据互不干扰
- **混合检索**：BM25 稀疏检索 + Dense 向量检索，经 RRF 融合后再用 Cross-Encoder 精排
- **跨论文覆盖**：跨论文模式下先按 Cross-Encoder 分数在论文组内排序，再按各组最高分轮转交错取段，保证前 `k` 条尽量覆盖所有相关论文（不受文件名字母序影响），参考文献页降权
- **跨论文比较子查询分解**：全库问答中由低温模型识别比较题并输出 `{paper, query}` 配对（按文件名归组，避免问题提及顺序导致子查询配反论文），与原全库结果按篇内 RRF 融合后再轮转（非比较题与解析失败自动回退）；50 题实测引用页命中率 0.825→0.925，跨论文证据池 Recall@5 0.417→0.597
- **页级清单**：逐页解析后记录总页数、有文本页、空页、文本过短页、疑似乱码页、切片数与被丢弃的过短切片数
- **资料体检**：直接读取页级清单输出确定性报告，不依赖模型判断；摘要引用页覆盖率一并统计
- **页级证据与引用回取**：摘要中的页码会被解析并取回原文，命中片段与引用片段统一扩展为整页证据池，使结论可定位到论文与页码
- **结构化摘要（Digest）**：每篇论文生成带页码的结构化摘要并缓存复用
- **云端持久化**：主题列表（注册表）、笔记、页级清单分别写入独立 namespace，刷新或换设备后自动恢复；主题保存时与云端合并，避免旧会话覆盖新主题；注册表缺失时可从论文元数据反向发现主题
- **入库去重**：按文件内容指纹识别同一篇论文，改名后重复上传会被跳过；同名重新上传会替换旧切片。删除主题时同步清空其云端切片与页级清单
- **多轮追问**：对话记录按主题隔离，提问时会带上当前主题最近几轮对话

---

## 技术栈

- **界面**：Streamlit、streamlit-agraph（关系图谱）
- **设计系统**：`ui/layout.py` 内自建的一套 CSS 令牌体系（色彩 / 阴影 / 圆角 / 间距 / 动效），
  采用「学术书房」方向：冷灰纸感画布 + 深墨蓝主色 + 青玉 / 琥珀 / 绯红语义点缀。
  层次分 `canvas → surface → raised → hero` 四层，页首 hero 是全页唯一的深色块，承担视觉锚点；
  阴影统一为「发丝描边 + 接触阴影 + 环境阴影」三段式，卡片带顶部内高光以获得纸面受光感。
  主题在 `.streamlit/config.toml` 中固定为浅色。
- **大模型**：DeepSeek（`deepseek-chat`，OpenAI 兼容接口）
- **向量库**：Pinecone Serverless（`pinecone>=5.0.0`、`langchain-pinecone`）
- **Embedding / 重排**：`sentence-transformers/all-MiniLM-L6-v2`、`cross-encoder/ms-marco-MiniLM-L-6-v2`
- **检索融合**：`rank-bm25` + RRF
- **数据源**：arXiv API、Semantic Scholar
- **文档解析**：PyPDFLoader（pypdf）为主；当有效文本页占比低于 60% 或完全提取不到文字时回退 PyMuPDF 逐页提取
- **切块**：LangChain 递归字符切分器，块长 600 字符、重叠 200 字符（按字符计），长度不超过 20 字符的切片丢弃

---

## 项目结构

```text
AI-In-depth-Study-Assistant/
├── app.py                  # Streamlit 主入口（初始化与路由）
├── services/               # 业务服务层（配置、向量库、主题、清单、笔记、PDF、检索、上下文、LLM）
├── ui/                     # 页面层（布局、侧边栏、三个 Tab、图谱）
├── tests/                  # pytest 单元测试
├── pytest.ini              # pytest 配置
├── requirements.txt        # Python 依赖
├── README.md               # 本文件
├── .env.example            # 环境变量样例
├── .github/workflows/      # CI：black + pyflakes + pytest
├── .streamlit/             # 运行配置与 secrets（已 gitignore）
├── docs/                   # 过程文档与交付物 → 见 docs/README.md
│   └── assets/             # README 使用的界面截图
├── legacy/                 # 已停用脚本（仅供追溯）
├── .devcontainer/  .vscode/
```

约定：`app.py` 与 `requirements.txt` **必须保留在仓库根目录**，Streamlit Cloud 以此解析入口与依赖；
业务逻辑放 `services/`，文档、交付物放 `docs/`，废弃脚本放 `legacy/`，后两者都不参与运行时。

---

## 快速开始

```bash
pip install -r requirements.txt
streamlit run app.py
```

首次启动会下载 Embedding 与 Cross-Encoder 模型（约数百 MB），需要等待一段时间。
CI 使用 Python 3.12，建议本地保持一致。

### 开发校验

```bash
pytest -q
black --check --line-length 100 app.py services ui tests
pyflakes app.py services ui tests
```

以上命令与 `.github/workflows/ci.yml` 一致，提交前本地跑通即可。
日志级别通过环境变量 `LOG_LEVEL` 控制，默认 `INFO`；排查问题时可设为 `DEBUG`。

### 改界面样式须知

样式全部集中在 `ui/layout.py` 的 `_CSS`。改之前请注意三个 Streamlit 1.37 的行为：

1. **改完必须重启服务**。Streamlit 会缓存 `ui.*` 模块，热重载与 `runOnSave` 都不会让 CSS 改动生效。
2. **`stVerticalBlockBorderWrapper` 不等于 `st.container(border=True)`**。侧边栏根节点、每一列、页签面板、
   折叠面板内容、聊天气泡都会套一层。只有
   `[data-testid="stVerticalBlock"] > [data-testid="stVerticalBlockBorderWrapper"]`
   才是用户显式声明的带边框容器，其余必须保持透明，否则整页会出现「框中框」。
3. **提示条的类型标记在内层**。`[data-baseweb="notification"][kind="info"]` 在 1.37 已失效（`kind` 属性不存在），
   需用 `[data-testid="stAlert"]:has([data-testid="stNotificationContentInfo"])` 这类写法匹配；
   且只给内层 `[data-baseweb="notification"]` 上色，外层 `stAlert` 保持透明，否则出现双层框。

建议用浏览器 DevTools 的 `getComputedStyle` 确认选择器命中，而不是只看截图。

### 配置密钥

优先读取 `st.secrets`，其次读取系统环境变量。按 `.env.example` 中的键名，在
`.streamlit/secrets.toml`（本地，TOML 格式，值需加引号）或 Streamlit Cloud 的 Secrets 面板中填写：

| 键 | 必填 | 用途 |
|----|------|------|
| `DEEPSEEK_API_KEY` | 是 | DeepSeek 对话与打分 |
| `PINECONE_API_KEY` | 是 | 云端向量库读写 |
| `PINECONE_INDEX_NAME` | 否 | 索引名，默认 `arxiv-papers` |
| `SS_API_KEY` | 否 | Semantic Scholar 引用数据，缺失时降级 |
| `WORKSPACE_ID` | 否 | 稳定工作区标识；未配置时按登录邮箱或固定值兜底 |
| `LOG_LEVEL` | 否 | 日志级别，默认 `INFO` |

> `WORKSPACE_ID` 决定 namespace 前缀，**一旦启用就不要随意更改**，否则已入库数据会「找不到」。
> secrets 文件含真实密钥，禁止提交到仓库。

---

## 常见维护操作

- **重开页面后论文消失**：侧边栏点「🔄 从云端恢复本主题」
- **新建的主题刷新后不见了**：点「🔎 从云端发现已有主题」；同时确认侧边栏「☁️ 主题同步」是否提示失败
- **资料体检显示「总页数需重新上传确认」**：该论文在页级清单功能上线前入库，只有切片没有清单，重新上传即可获得精确页数
- **回答提示资料不足**：先看「资料体检」确认是否存在空页或低质量页；扫描版 PDF 不做 OCR
- **数据散落在旧 namespace**：点「🛠 迁移旧数据到当前主题」，会按内容指纹去重后归并
- **切换主题后看不到之前进度**：确认当前主题名与上传时一致，namespace 由「工作区标识 + 主题名」生成
- **PDF 解析为空**：多为扫描版，系统会用 PyMuPDF 回退；仍为空则拒绝入库并提示
- **笔记刷新后不见了**：笔记页点「🔄 同步云端笔记」；若提示失败，内容仍保留在当前页面，稍后重试即可
- **图谱提示 HTTP 403**：`SS_API_KEY` 已失效，重新申请后填入 Secrets 并重启；未配置 Key 时走匿名请求，可能被限流（429）

---

## 已知限制

- **不做 OCR**：扫描版 PDF 无法提取文字，会被标记为空页并拒绝入库
- **表格与公式抽取有限**：仅保留文本层内容，复杂表格可能丢失结构
- **需要自备密钥**：DeepSeek 与 Pinecone 为必填；Semantic Scholar Key 可选，缺失时走匿名请求，可能被限流（429）
- **公开演示环境使用个人额度**：可能因限流或额度不足暂时不可用
- **未开启登录时所有人共用一个工作区**：公开部署需在 Streamlit Community Cloud 的应用设置中开启 Authentication，登录后才会按邮箱隔离数据
- **多轮追问会带上最近 12 条对话**：追问越密集，单次提问消耗的 token 越多
- **综述上下文有限**：全库对比最多取约 20 段，论文数量过多时未必覆盖每篇的全部要点

---

## 文档索引

| 文档 | 内容 |
|------|------|
| [docs/README.md](docs/README.md) | 目录用途、完整文件树、命名规范、存放规则 |
| [docs/ROADMAP.md](docs/ROADMAP.md) | 后续发展方向、里程碑与验收标准 |
| [docs/optimization-report/README.md](docs/optimization-report/README.md) | 优化专项报告（网页版 / Word 版）说明与再生成方式 |
| [legacy/README.md](legacy/README.md) | 已停用脚本清单及停用原因 |
