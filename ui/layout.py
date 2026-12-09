"""页面级配置：设计系统（令牌 + 组件样式）与页面骨架。

设计方向：「学术书房」——冷灰纸感画布 + 深墨蓝主色 + 青玉/琥珀/绯红点缀。
全部样式集中在这里，业务模块只负责调用 `section_header` 等语义化助手，
不再各自写死颜色与圆角，保证视觉语言统一。
"""

import html

import streamlit as st

_CSS = """
<style>
/* =========================================================
   1. 设计令牌
   ========================================================= */
:root {
  /* 墨色层级：标题 / 正文 / 次要 / 辅助 */
  --ink-900: #0B1220;
  --ink-700: #2B3A52;
  --ink-600: #4A5A74;
  --ink-400: #8494AB;
  --ink-300: #A9B5C6;

  /* 描边与画布 */
  --line-300: #D5DDE8;
  --line-200: #E4E9F1;
  --line-100: #EEF2F7;
  --paper: #F4F6FA;
  --surface: #FFFFFF;
  --surface-2: #FAFBFD;

  /* 主色：深墨蓝 */
  --brand-700: #2743A6;
  --brand-600: #3355D1;
  --brand-500: #4C6FE8;
  --brand-200: #C6D3FA;
  --brand-100: #E5EBFD;
  --brand-50:  #F2F5FF;

  /* 语义色 */
  --jade-700: #0A6E4E;
  --jade-600: #0E8F64;
  --jade-100: #DDF5EB;
  --jade-50:  #EFFAF5;

  --amber-700: #8A5213;
  --amber-600: #A8651A;
  --amber-100: #FBEEDB;
  --amber-50:  #FFF8EC;

  --rose-700: #9E1F30;
  --rose-600: #C22B3E;
  --rose-100: #FBE4E7;
  --rose-50:  #FEF4F5;

  /* 圆角阶梯 */
  --r-xs: 6px;
  --r-sm: 10px;
  --r-md: 14px;
  --r-lg: 18px;
  --r-xl: 24px;
  --r-pill: 999px;

  /* 阴影阶梯：越靠上越弥散 */
  --sh-1: 0 1px 2px rgba(16,24,40,.05), 0 1px 1px rgba(16,24,40,.03);
  --sh-2: 0 2px 4px rgba(16,24,40,.04), 0 8px 18px -8px rgba(16,24,40,.10);
  --sh-3: 0 6px 12px rgba(16,24,40,.06), 0 20px 36px -14px rgba(16,24,40,.16);
  --sh-brand: 0 1px 0 rgba(255,255,255,.28) inset, 0 10px 22px -10px rgba(51,85,209,.60);

  /* 动效 */
  --ease: cubic-bezier(.2,.8,.2,1);
  --dur: .18s;
  --dur-slow: .34s;

  /* 字体 */
  --font: "Inter", "SF Pro Text", "Segoe UI Variable Text", "PingFang SC",
          "HarmonyOS Sans SC", "Microsoft YaHei", system-ui, -apple-system,
          "Noto Sans CJK SC", sans-serif;
  --mono: "JetBrains Mono", "SF Mono", "Cascadia Code", ui-monospace,
          Menlo, Consolas, monospace;
}

/* =========================================================
   2. 画布与全局排版
   ========================================================= */
.stApp, [data-testid="stAppViewContainer"] {
  background-color: var(--paper);
  background-image:
    radial-gradient(1100px 620px at 0% -12%, rgba(76,111,232,.10), transparent 62%),
    radial-gradient(900px 560px at 100% -16%, rgba(14,143,100,.07), transparent 60%),
    linear-gradient(180deg, #F8FAFD 0%, var(--paper) 42%, #EFF2F8 100%);
  background-attachment: fixed;
  color: var(--ink-700);
  font-family: var(--font);
  -webkit-font-smoothing: antialiased;
}

/* Streamlit 的内容容器在不同版本里有多个名字，全部覆盖（含外层 46rem 限制） */
[data-testid="stAppViewBlockContainer"],
[data-testid="stMainBlockContainer"],
.stAppViewBlockContainer,
.stMainBlockContainer,
.block-container,
[data-testid="stMain"] > div,
section[class*="stMain"] > div {
  width: 100% !important;
  max-width: 1320px !important;
  margin-left: auto !important;
  margin-right: auto !important;
  padding: 2.4rem 2.6rem 6rem !important;
  box-sizing: border-box !important;
}

/* 顶栏透明化，把空间让给内容 */
[data-testid="stHeader"] {
  background: transparent;
  height: 2.6rem;
}
[data-testid="stToolbar"] { right: .9rem; }
[data-testid="stDecoration"], [data-testid="stStatusWidget"] { display: none; }

/* 标题层级 */
.stApp h1, .stApp h2, .stApp h3, .stApp h4 {
  color: var(--ink-900);
  letter-spacing: -.018em;
  font-weight: 700;
}
.stApp h1 { font-size: 1.9rem; line-height: 1.25; }
.stApp h2 { font-size: 1.32rem; line-height: 1.35; }
.stApp h3 { font-size: 1.08rem; line-height: 1.4; }
.stApp h4 { font-size: .96rem; }

[data-testid="stMarkdownContainer"] {
  color: var(--ink-700);
  font-size: .95rem;
  line-height: 1.72;
}
[data-testid="stMarkdownContainer"] p { margin-bottom: .7rem; }
[data-testid="stMarkdownContainer"] a {
  color: var(--brand-600);
  text-decoration: none;
  border-bottom: 1px solid var(--brand-200);
  transition: color var(--dur) var(--ease), border-color var(--dur) var(--ease);
}
[data-testid="stMarkdownContainer"] a:hover {
  color: var(--brand-700);
  border-bottom-color: var(--brand-500);
}
[data-testid="stMarkdownContainer"] code {
  font-family: var(--mono);
  font-size: .86em;
  background: var(--line-100);
  border: 1px solid var(--line-200);
  border-radius: var(--r-xs);
  padding: .08em .38em;
  color: var(--brand-700);
}
[data-testid="stMarkdownContainer"] pre {
  background: #0F172A;
  border: 1px solid #1E293B;
  border-radius: var(--r-md);
  padding: 1rem 1.15rem;
  box-shadow: var(--sh-2);
}
[data-testid="stMarkdownContainer"] pre code {
  background: transparent;
  border: none;
  color: #E2E8F0;
  padding: 0;
}
[data-testid="stMarkdownContainer"] blockquote {
  border-left: 3px solid var(--brand-200);
  background: var(--brand-50);
  border-radius: 0 var(--r-sm) var(--r-sm) 0;
  padding: .7rem 1rem;
  color: var(--ink-600);
}
[data-testid="stMarkdownContainer"] hr {
  border: none;
  border-top: 1px solid var(--line-200);
  margin: 1.5rem 0;
}

/* 说明文字 */
[data-testid="stCaptionContainer"], .stCaption {
  color: var(--ink-400);
  font-size: .82rem;
  line-height: 1.6;
}

/* 分隔线 */
[data-testid="stDivider"], hr {
  border-color: var(--line-200);
}

/* 滚动条 */
::-webkit-scrollbar { width: 9px; height: 9px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb {
  background: var(--line-300);
  border-radius: var(--r-pill);
  border: 2px solid transparent;
  background-clip: content-box;
}
::-webkit-scrollbar-thumb:hover { background: var(--ink-300); background-clip: content-box; }

*:focus-visible {
  outline: 2px solid var(--brand-500);
  outline-offset: 2px;
  border-radius: var(--r-xs);
}

/* =========================================================
   3. 页首（masthead）与分区标题
   ========================================================= */
.wb-masthead {
  position: relative;
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 2rem;
  flex-wrap: wrap;
  padding: 1.5rem 1.75rem 1.35rem;
  margin-bottom: 1.5rem;
  background: linear-gradient(135deg, rgba(255,255,255,.96) 0%, rgba(242,245,255,.92) 100%);
  border: 1px solid var(--line-200);
  border-radius: var(--r-xl);
  box-shadow: var(--sh-2);
  overflow: hidden;
}
.wb-masthead::before {
  content: "";
  position: absolute;
  inset: 0 0 auto 0;
  height: 3px;
  background: linear-gradient(90deg, var(--brand-600), var(--brand-500) 38%, #12B886 100%);
}
.wb-eyebrow {
  font-size: .7rem;
  font-weight: 700;
  letter-spacing: .16em;
  text-transform: uppercase;
  color: var(--brand-600);
  margin-bottom: .5rem;
}
.wb-masthead__title {
  margin: 0;
  font-size: 1.85rem;
  font-weight: 800;
  letter-spacing: -.028em;
  line-height: 1.2;
  color: var(--ink-900);
}
.wb-masthead__sub {
  margin: .5rem 0 0;
  font-size: .92rem;
  color: var(--ink-600);
  line-height: 1.6;
}
.wb-masthead__chips {
  display: flex;
  flex-wrap: wrap;
  gap: .5rem;
}
.wb-chip {
  display: inline-flex;
  align-items: center;
  gap: .32rem;
  padding: .36rem .78rem;
  font-size: .8rem;
  font-weight: 600;
  color: var(--ink-700);
  background: var(--surface);
  border: 1px solid var(--line-200);
  border-radius: var(--r-pill);
  box-shadow: var(--sh-1);
  transition: transform var(--dur) var(--ease), border-color var(--dur) var(--ease),
              box-shadow var(--dur) var(--ease);
}
.wb-chip:hover {
  transform: translateY(-1px);
  border-color: var(--brand-200);
  box-shadow: var(--sh-2);
}

/* 分区标题：小方标 + 字距标签 + 渐隐细线 */
.section-divider {
  display: flex;
  align-items: center;
  gap: .65rem;
  margin: 2rem 0 1rem;
  font-size: .78rem;
  font-weight: 700;
  letter-spacing: .1em;
  text-transform: uppercase;
  color: var(--ink-700);
}
.section-divider::before {
  content: "";
  flex: none;
  width: 4px;
  height: 15px;
  border-radius: 2px;
  background: linear-gradient(180deg, var(--brand-500), var(--brand-700));
}
.section-divider::after {
  content: "";
  flex: 1;
  height: 1px;
  background: linear-gradient(90deg, var(--line-300), transparent 85%);
}

/* =========================================================
   4. 按钮
   ========================================================= */
.stButton > button,
[data-testid="stBaseButton-secondary"],
button[kind="secondary"],
[data-testid="stDownloadButton"] button,
a[data-testid="stLinkButton"] {
  width: 100%;
  min-height: 2.55rem;
  padding: .48rem 1rem;
  font-family: var(--font);
  font-size: .88rem;
  font-weight: 600;
  color: var(--ink-700);
  background: var(--surface);
  border: 1px solid var(--line-300);
  border-radius: var(--r-sm);
  box-shadow: var(--sh-1);
  transition: transform var(--dur) var(--ease), box-shadow var(--dur) var(--ease),
              border-color var(--dur) var(--ease), color var(--dur) var(--ease),
              background-color var(--dur) var(--ease);
}
.stButton > button:hover:not(:disabled),
[data-testid="stBaseButton-secondary"]:hover:not(:disabled),
button[kind="secondary"]:hover:not(:disabled),
[data-testid="stDownloadButton"] button:hover:not(:disabled),
a[data-testid="stLinkButton"]:hover {
  color: var(--brand-700);
  border-color: var(--brand-200);
  background: var(--brand-50);
  box-shadow: var(--sh-2);
  transform: translateY(-1px);
}
.stButton > button:active:not(:disabled),
[data-testid="stBaseButton-secondary"]:active:not(:disabled),
button[kind="secondary"]:active:not(:disabled) {
  transform: translateY(0);
  box-shadow: var(--sh-1);
}

/* 主按钮：品牌渐变 + 内高光 + 弥散阴影 */
button[kind="primary"],
[data-testid="stBaseButton-primary"] {
  color: #fff;
  background: linear-gradient(180deg, var(--brand-500) 0%, var(--brand-600) 60%, var(--brand-700) 100%);
  border: 1px solid var(--brand-700);
  box-shadow: var(--sh-brand);
}
button[kind="primary"] p, button[kind="primary"] span, button[kind="primary"] div,
[data-testid="stBaseButton-primary"] p,
[data-testid="stBaseButton-primary"] span,
[data-testid="stBaseButton-primary"] div {
  color: #fff;
}
button[kind="primary"]:hover:not(:disabled),
[data-testid="stBaseButton-primary"]:hover:not(:disabled) {
  color: #fff;
  background: linear-gradient(180deg, #5B7BF0 0%, var(--brand-500) 60%, var(--brand-600) 100%);
  border-color: var(--brand-700);
  box-shadow: 0 1px 0 rgba(255,255,255,.3) inset, 0 14px 26px -10px rgba(51,85,209,.72);
  transform: translateY(-1px);
}
button[kind="primary"]:active:not(:disabled),
[data-testid="stBaseButton-primary"]:active:not(:disabled) {
  transform: translateY(0);
}
button:disabled, button[disabled] {
  opacity: .45;
  box-shadow: none;
  transform: none;
  cursor: not-allowed;
}

/* =========================================================
   5. 表单控件
   ========================================================= */
[data-testid="stTextInput"] input,
[data-testid="stNumberInput"] input,
[data-testid="stChatInput"] textarea,
[data-baseweb="input"] input {
  font-family: var(--font);
  font-size: .9rem;
  color: var(--ink-900);
}
[data-baseweb="input"],
[data-baseweb="select"] > div,
[data-testid="stNumberInput"] [data-baseweb="input"],
[data-testid="stTextInput"] [data-baseweb="input"] {
  background: var(--surface);
  border: 1px solid var(--line-300);
  border-radius: var(--r-sm);
  box-shadow: var(--sh-1);
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}
[data-baseweb="input"]:hover,
[data-baseweb="select"] > div:hover {
  border-color: var(--ink-300);
}
[data-baseweb="input"]:focus-within,
[data-baseweb="select"] > div:focus-within,
[data-testid="stTextInput"] [data-baseweb="input"]:focus-within {
  border-color: var(--brand-500);
  box-shadow: 0 0 0 4px rgba(76,111,232,.14), var(--sh-1);
}

/* 标签 */
[data-testid="stWidgetLabel"] label,
[data-testid="stWidgetLabel"] p {
  font-size: .82rem;
  font-weight: 600;
  color: var(--ink-700);
  letter-spacing: .005em;
}

/* 下拉菜单 */
[data-baseweb="popover"] [data-baseweb="menu"],
[data-baseweb="popover"] ul[role="listbox"] {
  background: var(--surface);
  border: 1px solid var(--line-200);
  border-radius: var(--r-md);
  box-shadow: var(--sh-3);
  padding: .35rem;
  overflow: hidden;
}
[data-baseweb="popover"] li,
[data-baseweb="popover"] [role="option"] {
  border-radius: var(--r-xs);
  font-size: .88rem;
  padding: .42rem .6rem;
  transition: background-color var(--dur) var(--ease);
}
[data-baseweb="popover"] li:hover,
[data-baseweb="popover"] [role="option"]:hover {
  background: var(--brand-50);
  color: var(--brand-700);
}

/* 多选标签 */
[data-baseweb="tag"] {
  background: var(--brand-50);
  border: 1px solid var(--brand-200);
  border-radius: var(--r-pill);
  color: var(--brand-700);
  font-weight: 600;
  font-size: .8rem;
}

/* 滑块 */
[data-testid="stSlider"] [data-baseweb="slider"] [role="slider"] {
  background: var(--surface);
  border: 2px solid var(--brand-600);
  box-shadow: var(--sh-2);
  transition: transform var(--dur) var(--ease);
}
[data-testid="stSlider"] [data-baseweb="slider"] [role="slider"]:hover {
  transform: scale(1.12);
}
[data-testid="stSlider"] [data-testid="stTickBar"] {
  color: var(--ink-400);
  font-size: .74rem;
}

/* 复选框 */
[data-baseweb="checkbox"] span:first-child {
  border-radius: 5px;
  border-color: var(--line-300);
}

/* 上传区 */
[data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"],
[data-testid="stFileUploader"] section {
  background: var(--surface-2);
  border: 1.5px dashed var(--line-300);
  border-radius: var(--r-md);
  transition: border-color var(--dur) var(--ease), background-color var(--dur) var(--ease);
}
[data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"]:hover,
[data-testid="stFileUploader"] section:hover {
  border-color: var(--brand-500);
  background: var(--brand-50);
}

/* 进度条 */
[data-testid="stProgress"] > div > div > div > div {
  background: linear-gradient(90deg, var(--brand-500), #12B886);
  border-radius: var(--r-pill);
}

/* =========================================================
   6. 页签（主导航）
   ========================================================= */
[data-testid="stTabs"] [role="tablist"],
[data-testid="stTabs"] [data-baseweb="tab-list"] {
  width: fit-content;
  gap: .25rem;
  padding: 5px;
  background: var(--line-100);
  border: 1px solid var(--line-200);
  border-radius: var(--r-pill);
  box-shadow: inset 0 1px 2px rgba(16,24,40,.05);
}
[data-testid="stTabs"] [role="tab"],
[data-testid="stTabs"] [data-baseweb="tab"] {
  background: transparent;
  border: none !important;
  border-bottom: none !important;
  border-radius: var(--r-pill);
  padding: .52rem 1.25rem;
  font-family: var(--font);
  font-size: .9rem;
  font-weight: 600;
  color: var(--ink-600);
  transition: background-color var(--dur) var(--ease), color var(--dur) var(--ease),
              box-shadow var(--dur) var(--ease);
}
[data-testid="stTabs"] [role="tab"] p,
[data-testid="stTabs"] [data-baseweb="tab"] p {
  margin: 0;
  font-weight: 600;
}
[data-testid="stTabs"] [role="tab"]:hover,
[data-testid="stTabs"] [data-baseweb="tab"]:hover {
  background: rgba(255,255,255,.7);
  color: var(--ink-900);
}
[data-testid="stTabs"] [role="tab"][aria-selected="true"],
[data-testid="stTabs"] [data-baseweb="tab"][aria-selected="true"] {
  background: var(--surface);
  color: var(--brand-600);
  box-shadow: var(--sh-2);
}
[data-testid="stTabs"] [role="tab"][aria-selected="true"] p,
[data-testid="stTabs"] [data-baseweb="tab"][aria-selected="true"] p {
  color: var(--brand-600);
}
/* 去掉 Streamlit 默认的下划线指示条 */
[data-baseweb="tab-highlight"] {
  background: transparent !important;
  height: 0 !important;
  box-shadow: none !important;
}
[data-baseweb="tab-border"] { display: none !important; }
[data-testid="stTabs"] [data-baseweb="tab-panel"],
[data-testid="stTabs"] [role="tabpanel"] { padding-top: 1.1rem; }

/* =========================================================
   7. 卡片：折叠面板 / 带边框容器
   ========================================================= */
details[data-testid="stExpander"],
[data-testid="stExpander"] {
  background: var(--surface);
  border: 1px solid var(--line-200);
  border-radius: var(--r-md);
  box-shadow: var(--sh-1);
  overflow: hidden;
  transition: box-shadow var(--dur) var(--ease), border-color var(--dur) var(--ease),
              transform var(--dur) var(--ease);
}
details[data-testid="stExpander"]:hover,
[data-testid="stExpander"]:hover {
  border-color: var(--brand-200);
  box-shadow: var(--sh-2);
}
details[data-testid="stExpander"] > summary,
[data-testid="stExpander"] > summary {
  padding: .82rem 1.1rem;
  font-size: .92rem;
  font-weight: 600;
  color: var(--ink-900);
  background: var(--surface-2);
  transition: background-color var(--dur) var(--ease), color var(--dur) var(--ease);
}
details[data-testid="stExpander"] > summary:hover,
[data-testid="stExpander"] > summary:hover {
  background: var(--brand-50);
  color: var(--brand-700);
}
details[data-testid="stExpander"][open] > summary,
[data-testid="stExpander"][open] > summary {
  border-bottom: 1px solid var(--line-200);
  background: var(--surface);
}
details[data-testid="stExpander"] > div { padding: .9rem 1.1rem 1.05rem; }
[data-testid="stExpanderIcon"] { transition: transform var(--dur) var(--ease); }

/* 带边框的容器：作为「面板」使用 */
[data-testid="stVerticalBlockBorderWrapper"] {
  background: var(--surface);
  border: 1px solid var(--line-200);
  border-radius: var(--r-md);
  box-shadow: var(--sh-1);
  transition: box-shadow var(--dur) var(--ease), border-color var(--dur) var(--ease);
}
[data-testid="stVerticalBlockBorderWrapper"]:hover {
  border-color: var(--line-300);
  box-shadow: var(--sh-2);
}

/* =========================================================
   8. 提示条
   ========================================================= */
[data-testid="stAlert"], .stAlert {
  border-radius: var(--r-md);
  border: 1px solid var(--line-200);
  box-shadow: var(--sh-1);
  font-size: .88rem;
  line-height: 1.65;
}
[data-testid="stAlert"] [data-baseweb="notification"],
.stAlert [data-baseweb="notification"] { border-radius: var(--r-md); }

[data-baseweb="notification"][kind="info"] {
  background: var(--brand-50);
  border-color: var(--brand-200);
  color: var(--brand-700);
}
[data-baseweb="notification"][kind="success"] {
  background: var(--jade-50);
  border-color: var(--jade-100);
  color: var(--jade-700);
}
[data-baseweb="notification"][kind="warning"] {
  background: var(--amber-50);
  border-color: var(--amber-100);
  color: var(--amber-700);
}
[data-baseweb="notification"][kind="error"] {
  background: var(--rose-50);
  border-color: var(--rose-100);
  color: var(--rose-700);
}

/* Toast */
[data-testid="stToast"] {
  background: var(--ink-900);
  border-radius: var(--r-md);
  box-shadow: var(--sh-3);
}

/* =========================================================
   9. 侧边栏
   ========================================================= */
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #FFFFFF 0%, #FBFCFE 55%, #F6F8FC 100%);
  border-right: 1px solid var(--line-200);
  box-shadow: 1px 0 0 rgba(255,255,255,.6) inset, 8px 0 24px -18px rgba(16,24,40,.18);
}
[data-testid="stSidebarContent"],
[data-testid="stSidebar"] [data-testid="stAppViewBlockContainer"],
[data-testid="stSidebar"] [data-testid="stMainBlockContainer"],
[data-testid="stSidebar"] .block-container,
[data-testid="stSidebar"] > div {
  max-width: none !important;
  padding: 1.4rem 1.05rem 2.4rem !important;
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3 {
  font-size: .76rem;
  font-weight: 700;
  letter-spacing: .1em;
  text-transform: uppercase;
  color: var(--ink-600);
  margin: 1.25rem 0 .55rem;
  padding-bottom: .45rem;
  border-bottom: 1px solid var(--line-200);
}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] { font-size: .86rem; }
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] { font-size: .76rem; }
[data-testid="stSidebar"] [data-testid="stAlert"] { font-size: .8rem; padding: .65rem .8rem; }
[data-testid="stSidebar"] .stButton > button,
[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"] {
  min-height: 2.25rem;
  padding: .36rem .7rem;
  font-size: .83rem;
}
/* 侧边栏里的纯图标按钮（新增主题 / 删除论文 / 删除笔记） */
[data-testid="stSidebar"] [data-testid="stColumn"] .stButton > button {
  font-size: .9rem;
}
[data-testid="stSidebar"] [data-testid="stText"] pre,
[data-testid="stSidebar"] pre {
  background: var(--surface);
  border: 1px solid var(--line-200);
  border-radius: var(--r-xs);
  padding: .42rem .6rem;
  font-family: var(--font);
  font-size: .8rem;
  color: var(--ink-700);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
[data-testid="stSidebar"] details[data-testid="stExpander"] > summary {
  padding: .55rem .8rem;
  font-size: .82rem;
}

/* 侧边栏品牌块 */
.wb-brand {
  display: flex;
  align-items: center;
  gap: .7rem;
  padding: .1rem 0 1rem;
  margin-bottom: .2rem;
  border-bottom: 1px solid var(--line-200);
}
.wb-brand__mark {
  flex: none;
  width: 34px;
  height: 34px;
  display: grid;
  place-items: center;
  border-radius: var(--r-sm);
  background: linear-gradient(135deg, var(--brand-500), var(--brand-700));
  color: #fff;
  font-size: 1.02rem;
  box-shadow: var(--sh-brand);
}
.wb-brand__name {
  font-size: .98rem;
  font-weight: 800;
  letter-spacing: -.01em;
  color: var(--ink-900);
  line-height: 1.2;
}
.wb-brand__role {
  font-size: .72rem;
  color: var(--ink-400);
  letter-spacing: .04em;
  margin-top: .12rem;
}

/* =========================================================
   10. 对话区
   ========================================================= */
[data-testid="stChatMessage"] {
  background: transparent;
  padding: .35rem 0;
  gap: .8rem;
  animation: wb-rise var(--dur-slow) var(--ease) both;
}
[data-testid="stChatMessageContent"] {
  background: var(--surface);
  border: 1px solid var(--line-200);
  border-radius: 4px var(--r-md) var(--r-md) var(--r-md);
  padding: .8rem 1.05rem;
  box-shadow: var(--sh-1);
}
[data-testid="stChatMessageAvatar"] img,
[data-testid="stChatMessageAvatar"] {
  border-radius: var(--r-sm);
  box-shadow: var(--sh-1);
}
/* 用户消息：靠右、品牌渐变气泡 */
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]),
[data-testid="stChatMessage"]:has(img[alt="user"]) {
  flex-direction: row-reverse;
}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageContent"],
[data-testid="stChatMessage"]:has(img[alt="user"]) [data-testid="stChatMessageContent"] {
  background: linear-gradient(135deg, var(--brand-500), var(--brand-600) 58%, var(--brand-700));
  border-color: transparent;
  border-radius: var(--r-md) 4px var(--r-md) var(--r-md);
  box-shadow: var(--sh-brand);
  max-width: 78%;
}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageContent"] p,
[data-testid="stChatMessage"]:has(img[alt="user"]) [data-testid="stChatMessageContent"] p,
[data-testid="stChatMessage"]:has(img[alt="user"]) [data-testid="stChatMessageContent"] li {
  color: #fff;
}

/* 输入框：悬浮卡片，滚动时吸附在底部 */
[data-testid="stChatInput"] {
  position: sticky;
  bottom: 1rem;
  z-index: 30;
  padding-top: .4rem;
}
[data-testid="stChatInput"] > div {
  background: var(--surface);
  border: 1px solid var(--line-300);
  border-radius: var(--r-lg);
  box-shadow: var(--sh-3);
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}
[data-testid="stChatInput"] > div:focus-within {
  border-color: var(--brand-500);
  box-shadow: 0 0 0 4px rgba(76,111,232,.14), var(--sh-3);
}

/* 回答里的表格 */
[data-testid="stMarkdownContainer"] table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  background: var(--surface);
  border: 1px solid var(--line-200);
  border-radius: var(--r-md);
  overflow: hidden;
  box-shadow: var(--sh-1);
  font-size: .86rem;
  margin: .9rem 0;
}
[data-testid="stMarkdownContainer"] thead th {
  background: linear-gradient(180deg, #F8FAFD, #EFF3F9);
  color: var(--ink-700);
  font-weight: 700;
  font-size: .78rem;
  letter-spacing: .04em;
  text-transform: uppercase;
  border-bottom: 1px solid var(--line-200);
  padding: .62rem .8rem;
  text-align: left;
}
[data-testid="stMarkdownContainer"] tbody td {
  padding: .58rem .8rem;
  border-bottom: 1px solid var(--line-100);
  vertical-align: top;
}
[data-testid="stMarkdownContainer"] tbody tr:nth-child(even) { background: var(--surface-2); }
[data-testid="stMarkdownContainer"] tbody tr:last-child td { border-bottom: none; }
[data-testid="stMarkdownContainer"] tbody tr:hover { background: var(--brand-50); }

/* =========================================================
   11. 业务自定义块
   ========================================================= */
/* 摘要：左侧主色竖条 + 纸感底 */
.abstract-box {
  background: var(--surface-2);
  border: 1px solid var(--line-200);
  border-left: 3px solid var(--brand-500);
  border-radius: var(--r-sm);
  padding: .85rem 1rem;
  font-size: .86rem;
  line-height: 1.72;
  color: var(--ink-600);
  margin: .6rem 0;
}

/* 贡献与评分：琥珀色面板 */
.contribution-box {
  background: linear-gradient(135deg, var(--amber-50), #FDF6E9);
  border: 1px solid var(--amber-100);
  border-left: 3px solid #E0A030;
  border-radius: var(--r-sm);
  padding: .7rem .9rem;
  font-size: .84rem;
  line-height: 1.7;
  color: var(--amber-700);
  margin-bottom: .6rem;
  font-weight: 500;
}
.contribution-box b { color: var(--amber-700); font-weight: 700; }

/* 引用数徽章 */
.cite-badge {
  display: inline-flex;
  align-items: center;
  background: linear-gradient(180deg, #D6404F, var(--rose-600));
  color: #fff;
  padding: .12rem .58rem;
  border-radius: var(--r-pill);
  font-size: .76rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  box-shadow: 0 2px 6px -2px rgba(194,43,62,.55);
}
.cite-loading { color: var(--ink-400); font-size: .78rem; font-style: italic; }

/* 主题徽章 */
.topic-badge {
  display: inline-flex;
  align-items: center;
  gap: .3rem;
  background: var(--brand-50);
  color: var(--brand-700);
  border: 1px solid var(--brand-200);
  padding: .16rem .7rem;
  border-radius: var(--r-pill);
  font-size: .78rem;
  font-weight: 600;
  margin-right: .35rem;
}

/* 笔记标签 */
.note-tag {
  display: inline-flex;
  align-items: center;
  background: var(--line-100);
  color: var(--ink-600);
  border: 1px solid var(--line-200);
  padding: .1rem .62rem;
  border-radius: var(--r-pill);
  font-size: .74rem;
  margin: .15rem .3rem .15rem 0;
  font-weight: 500;
}

/* 笔记卡 */
.note-card {
  background: var(--surface);
  border: 1px solid var(--line-200);
  border-radius: var(--r-md);
  padding: 1rem 1.2rem;
  margin-bottom: .75rem;
  box-shadow: var(--sh-1);
}

/* 性能徽章 */
.perf-badge {
  display: inline-flex;
  align-items: center;
  background: var(--jade-50);
  color: var(--jade-700);
  border: 1px solid var(--jade-100);
  padding: .1rem .6rem;
  border-radius: var(--r-pill);
  font-size: .7rem;
  font-weight: 700;
  letter-spacing: .02em;
  margin-left: .6rem;
  text-transform: none;
}

/* 图谱信息卡 */
.wb-panel {
  background: var(--surface);
  border: 1px solid var(--line-200);
  border-top: 3px solid var(--brand-500);
  border-radius: var(--r-md);
  padding: 1.05rem 1.15rem;
  box-shadow: var(--sh-2);
}
.wb-panel__title {
  font-size: .92rem;
  font-weight: 700;
  color: var(--ink-900);
  line-height: 1.45;
  margin-bottom: .75rem;
}
.wb-panel__meta {
  display: flex;
  flex-wrap: wrap;
  gap: .45rem;
  margin-bottom: .85rem;
}
.wb-panel__abstract {
  font-size: .82rem;
  color: var(--ink-600);
  line-height: 1.7;
  max-height: 300px;
  overflow-y: auto;
  padding-right: .35rem;
}

/* 空状态 */
.wb-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: .55rem;
  min-height: 240px;
  padding: 2rem 1.2rem;
  text-align: center;
  background: var(--surface-2);
  border: 1.5px dashed var(--line-300);
  border-radius: var(--r-md);
  color: var(--ink-400);
  font-size: .86rem;
  line-height: 1.65;
}
.wb-empty__icon { font-size: 1.6rem; opacity: .7; }

/* 聊天面板（保留旧类名，样式与新体系对齐） */
.chat-panel {
  height: 520px;
  overflow-y: auto;
  border: 1px solid var(--line-200);
  border-radius: var(--r-md);
  padding: 1rem;
  background: var(--surface-2);
  margin-bottom: .8rem;
}
.chat-user {
  background: var(--brand-50);
  border: 1px solid var(--brand-200);
  border-radius: var(--r-sm);
  padding: .55rem .8rem;
  margin: .45rem 0;
  font-size: .88rem;
  color: var(--brand-700);
}
.chat-bot {
  background: var(--jade-50);
  border: 1px solid var(--jade-100);
  border-radius: var(--r-sm);
  padding: .55rem .8rem;
  margin: .45rem 0;
  font-size: .88rem;
  color: var(--jade-700);
}
.chat-notice { color: var(--brand-600); font-size: .8rem; font-style: italic; margin: .3rem 0; }

/* 追踪卡与新论文卡 */
.tracker-card {
  background: var(--surface);
  border: 1px solid var(--line-200);
  border-radius: var(--r-md);
  padding: 1rem 1.15rem;
  margin-bottom: 1rem;
  box-shadow: var(--sh-1);
}
.tracker-new-badge {
  display: inline-block;
  background: linear-gradient(180deg, #E0A030, var(--amber-600));
  color: #fff;
  padding: .1rem .62rem;
  border-radius: var(--r-pill);
  font-size: .72rem;
  font-weight: 700;
  margin-left: .4rem;
}
.new-paper-card {
  background: var(--amber-50);
  border: 1px solid var(--amber-100);
  border-left: 3px solid #E0A030;
  border-radius: var(--r-sm);
  padding: .8rem 1rem;
  margin: .6rem 0;
  font-size: .86rem;
  line-height: 1.7;
  color: var(--amber-700);
}

/* =========================================================
   12. 动效与无障碍
   ========================================================= */
@keyframes wb-rise {
  from { opacity: 0; transform: translateY(6px); }
  to   { opacity: 1; transform: none; }
}
.wb-masthead { animation: wb-rise var(--dur-slow) var(--ease) both; }
.section-divider { animation: wb-rise var(--dur-slow) var(--ease) both; }

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: .001ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: .001ms !important;
    scroll-behavior: auto !important;
  }
}
</style>
"""


def setup_page():
    """注入设计系统样式并渲染页首。"""
    st.set_page_config(page_title="学术文献研读智能体", layout="wide", page_icon="🎓")
    st.markdown(_CSS, unsafe_allow_html=True)
    st.markdown(
        """
        <div class="wb-masthead">
          <div>
            <div class="wb-eyebrow">Research Workspace</div>
            <h1 class="wb-masthead__title">📖 学术文献研读智能体</h1>
            <p class="wb-masthead__sub">
              从 arXiv 检索文献，页码级证据研读，多篇对比与可溯源综述。
            </p>
          </div>
          <div class="wb-masthead__chips">
            <span class="wb-chip">🔍 语义检索</span>
            <span class="wb-chip">📄 页码级引用</span>
            <span class="wb-chip">📊 多篇对比</span>
            <span class="wb-chip">☁️ 云端同步</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def section_header(title, badge=None):
    """统一的分区标题：小方标 + 字距标签 + 渐隐细线。badge 为右侧可选徽章 HTML。"""
    safe_title = html.escape(str(title))
    badge_html = f'<span class="perf-badge">{badge}</span>' if badge else ""
    st.markdown(
        f'<div class="section-divider">{safe_title}{badge_html}</div>',
        unsafe_allow_html=True,
    )


def confirm_destructive(label, key):
    """共用工作区下的破坏性操作需要先勾选确认；独立工作区直接放行。"""
    from services.vectorstore import workspace_is_shared

    if not workspace_is_shared():
        return True
    return st.checkbox(label, key=key, help="当前所有访问者共用同一个工作区，此操作会影响所有人")
