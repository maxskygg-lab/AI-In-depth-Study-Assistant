"""页面级配置：设计系统（令牌 + 组件样式）与页面骨架。

设计方向：「学术书房」——冷灰纸感画布 + 深墨蓝主色 + 青玉/琥珀/绯红点缀。
全部样式集中在这里，业务模块只负责调用 `section_header` 等语义化助手，
不再各自写死颜色与圆角，保证视觉语言统一。

层次模型（由下至上）：
  canvas（冷灰纸面，带极淡的网格纹理）
    └ surface（纯白卡片：1px 发丝描边 + 接触阴影 + 环境阴影 + 顶部内高光）
        └ raised（悬浮态：阴影抬升 + 描边转主色）
            └ hero（页首深墨蓝主视觉，页面唯一的深色块，承担视觉锚点）
"""

import html

import streamlit as st

_CSS = """
<style>
/* =========================================================
   1. 设计令牌
   ========================================================= */
:root {
  /* 墨色层级：标题 / 正文 / 次要 / 辅助 / 禁用 */
  --ink-950: #070B14;
  --ink-900: #0B1220;
  --ink-800: #162033;
  --ink-700: #2B3A52;
  --ink-600: #46566F;
  --ink-500: #61718A;
  --ink-400: #8494AB;
  --ink-300: #A9B5C6;
  --ink-200: #C7D0DD;

  /* 描边阶梯 */
  --line-400: #C3CDDC;
  --line-300: #D5DDE8;
  --line-200: #E3E8F0;
  --line-100: #EDF1F6;

  /* 画布与表面：画布略深，让白卡真正「浮」起来 */
  --canvas:    #EDF0F6;
  --canvas-2:  #E6EAF2;
  --surface:   #FFFFFF;
  --surface-2: #F8FAFC;
  --surface-3: #F2F5FA;

  /* 主色：深墨蓝 */
  --brand-800: #1D2F7E;
  --brand-700: #2743A6;
  --brand-600: #3355D1;
  --brand-500: #4C6FE8;
  --brand-400: #6F8CF0;
  --brand-300: #9DB2F5;
  --brand-200: #C6D3FA;
  --brand-100: #E5EBFD;
  --brand-50:  #F2F5FF;

  /* 语义色 */
  --jade-700: #0A6E4E;
  --jade-600: #0E8F64;
  --jade-500: #12B886;
  --jade-100: #DDF5EB;
  --jade-50:  #EFFAF5;

  --amber-700: #8A5213;
  --amber-600: #A8651A;
  --amber-500: #E0A030;
  --amber-100: #FBEEDB;
  --amber-50:  #FFF8EC;

  --rose-700: #9E1F30;
  --rose-600: #C22B3E;
  --rose-500: #D6404F;
  --rose-100: #FBE4E7;
  --rose-50:  #FEF4F5;

  /* 圆角阶梯：越大的容器圆角越大，保持同心感 */
  --r-xs: 6px;
  --r-sm: 9px;
  --r-md: 13px;
  --r-lg: 18px;
  --r-xl: 24px;
  --r-2xl: 28px;
  --r-pill: 999px;

  /* 阴影阶梯：发丝描边 + 接触阴影 + 环境阴影 三段式 */
  --sh-xs: 0 1px 1px rgba(15,23,42,.04);
  --sh-1: 0 0 0 1px rgba(15,23,42,.035), 0 1px 2px rgba(15,23,42,.05),
          0 4px 10px -6px rgba(15,23,42,.10);
  --sh-2: 0 0 0 1px rgba(15,23,42,.04), 0 2px 4px rgba(15,23,42,.05),
          0 14px 28px -14px rgba(15,23,42,.20);
  --sh-3: 0 0 0 1px rgba(15,23,42,.05), 0 6px 12px rgba(15,23,42,.06),
          0 30px 54px -20px rgba(15,23,42,.28);
  --sh-brand: 0 1px 0 rgba(255,255,255,.30) inset, 0 1px 2px rgba(15,23,42,.14),
              0 10px 22px -10px rgba(51,85,209,.62);
  --sh-brand-hover: 0 1px 0 rgba(255,255,255,.34) inset, 0 1px 2px rgba(15,23,42,.16),
              0 16px 30px -10px rgba(51,85,209,.72);
  /* 卡片顶部内高光：让白卡有「纸」的受光感 */
  --hi-card: inset 0 1px 0 rgba(255,255,255,.9);

  /* 动效 */
  --ease: cubic-bezier(.2,.8,.2,1);
  --ease-out: cubic-bezier(.16,1,.3,1);
  --dur: .18s;
  --dur-slow: .36s;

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
  background-color: var(--canvas);
  background-image:
    radial-gradient(1200px 680px at 0% -14%, rgba(76,111,232,.11), transparent 62%),
    radial-gradient(980px 620px at 100% -18%, rgba(18,184,134,.075), transparent 60%),
    linear-gradient(180deg, #F3F6FB 0%, var(--canvas) 46%, var(--canvas-2) 100%);
  background-attachment: fixed;
  color: var(--ink-700);
  font-family: var(--font);
  font-feature-settings: "cv02", "cv03", "cv04", "cv11";
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  text-rendering: optimizeLegibility;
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
  padding: 3.1rem 2.6rem 6rem !important;
  box-sizing: border-box !important;
}

/* 顶栏透明化，把空间让给内容 */
[data-testid="stHeader"] {
  background: transparent;
  height: 2.9rem;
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
[data-testid="stMarkdownContainer"] strong { color: var(--ink-900); font-weight: 650; }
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
  background: var(--surface-3);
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
  height: 1px;
  background: linear-gradient(90deg, transparent, var(--line-300) 12%, var(--line-300) 88%, transparent);
  margin: 1.6rem 0;
}

/* 说明文字 */
[data-testid="stCaptionContainer"], .stCaption {
  color: var(--ink-500);
  font-size: .82rem;
  line-height: 1.6;
}

/* 分隔线 */
[data-testid="stDivider"], hr {
  border-color: var(--line-200);
}

/* 滚动条 */
::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb {
  background: var(--line-400);
  border-radius: var(--r-pill);
  border: 3px solid transparent;
  background-clip: content-box;
  transition: background-color var(--dur) var(--ease);
}
::-webkit-scrollbar-thumb:hover { background: var(--ink-300); background-clip: content-box; }

*:focus-visible {
  outline: 2px solid var(--brand-500);
  outline-offset: 2px;
  border-radius: var(--r-xs);
}

/* =========================================================
   3. 容器修正：只让真正的 st.container(border=True) 成为卡片
   ---------------------------------------------------------
   Streamlit 1.37 会给「侧边栏根节点 / 每一列 / 页签面板 / 折叠面板内容 /
   聊天气泡」都套一层 stVerticalBlockBorderWrapper。只有父节点是
   stVerticalBlock 的才是用户显式声明的带边框容器，其余一律透明。
   ========================================================= */
[data-testid="stVerticalBlockBorderWrapper"] {
  background: transparent;
  border: none;
  box-shadow: none;
  border-radius: 0;
}

/* 真正的卡片 */
[data-testid="stVerticalBlock"] > [data-testid="stVerticalBlockBorderWrapper"] {
  background: linear-gradient(180deg, #FFFFFF 0%, #FCFDFE 100%);
  border: 1px solid var(--line-200);
  border-radius: var(--r-lg);
  box-shadow: var(--sh-1), var(--hi-card);
  transition: box-shadow var(--dur-slow) var(--ease),
              border-color var(--dur-slow) var(--ease);
}
[data-testid="stVerticalBlock"] > [data-testid="stVerticalBlockBorderWrapper"]:hover {
  border-color: var(--line-300);
  box-shadow: var(--sh-2), var(--hi-card);
}

/* =========================================================
   4. 页首（masthead）：全页唯一的深色块，充当视觉锚点
   ========================================================= */
.wb-masthead {
  position: relative;
  overflow: hidden;
  margin-bottom: .4rem;
  border-radius: var(--r-xl);
  background:
    radial-gradient(120% 150% at 90% -30%, rgba(76,111,232,.62), transparent 58%),
    radial-gradient(90% 130% at 2% 130%, rgba(18,184,134,.30), transparent 55%),
    linear-gradient(135deg, #0B1220 0%, #131E38 46%, #1C2E58 100%);
  box-shadow: 0 1px 0 rgba(255,255,255,.10) inset,
              0 2px 4px rgba(7,11,20,.16),
              0 26px 48px -22px rgba(7,11,20,.58);
  animation: wb-rise var(--dur-slow) var(--ease-out) both;
}
/* 细网格纹理：给深色面一点「制图」的质感 */
.wb-masthead::before {
  content: "";
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(rgba(255,255,255,.055) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255,255,255,.055) 1px, transparent 1px);
  background-size: 28px 28px;
  -webkit-mask-image: radial-gradient(120% 100% at 78% 0%, #000 0%, transparent 70%);
          mask-image: radial-gradient(120% 100% at 78% 0%, #000 0%, transparent 70%);
  pointer-events: none;
}
/* 顶部高光描边 */
.wb-masthead::after {
  content: "";
  position: absolute;
  inset: 0 0 auto 0;
  height: 1px;
  background: linear-gradient(90deg, transparent, rgba(255,255,255,.28) 30%, rgba(255,255,255,.10) 70%, transparent);
  pointer-events: none;
}
.wb-masthead__body {
  position: relative;
  z-index: 1;
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  flex-wrap: wrap;
  padding: 1.35rem 1.75rem;
  align-items: center;
}
.wb-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: .5rem;
  font-size: .68rem;
  font-weight: 700;
  letter-spacing: .18em;
  text-transform: uppercase;
  color: rgba(198,211,250,.92);
  margin-bottom: .7rem;
}
.wb-eyebrow::before {
  content: "";
  width: 18px;
  height: 1px;
  background: currentColor;
  opacity: .7;
}
.wb-masthead .wb-masthead__title {
  margin: 0;
  display: flex;
  align-items: center;
  gap: .75rem;
  font-size: 1.6rem;
  font-weight: 800;
  letter-spacing: -.028em;
  line-height: 1.18;
  color: #FFFFFF;
}
.wb-masthead .wb-masthead__title span { color: #FFFFFF; }
.wb-masthead__mark {
  flex: none;
  width: 40px;
  height: 40px;
  display: grid;
  place-items: center;
  font-size: 1.25rem;
  border-radius: var(--r-md);
  background: linear-gradient(145deg, rgba(255,255,255,.20), rgba(255,255,255,.06));
  border: 1px solid rgba(255,255,255,.20);
  box-shadow: 0 1px 0 rgba(255,255,255,.22) inset, 0 8px 18px -8px rgba(0,0,0,.5);
}
.wb-masthead__sub {
  margin: 0;
  font-size: .92rem;
  color: rgba(203,213,225,.88);
  line-height: 1.62;
  max-width: 46ch;
}
.wb-masthead__chips {
  display: flex;
  flex-wrap: wrap;
  gap: .5rem;
}
.wb-chip {
  display: inline-flex;
  align-items: center;
  gap: .36rem;
  padding: .4rem .82rem;
  font-size: .8rem;
  font-weight: 600;
  color: rgba(241,245,249,.95);
  background: rgba(255,255,255,.09);
  border: 1px solid rgba(255,255,255,.16);
  border-radius: var(--r-pill);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  transition: transform var(--dur) var(--ease), background-color var(--dur) var(--ease),
              border-color var(--dur) var(--ease);
}
.wb-chip:hover {
  transform: translateY(-1px);
  background: rgba(255,255,255,.15);
  border-color: rgba(255,255,255,.30);
}

/* 分区标题：小方标 + 字距标签 + 渐隐细线 */
.section-divider {
  display: flex;
  align-items: center;
  gap: .7rem;
  margin: 2.2rem 0 1.05rem;
  font-size: .78rem;
  font-weight: 700;
  letter-spacing: .1em;
  text-transform: uppercase;
  color: var(--ink-700);
  animation: wb-rise var(--dur-slow) var(--ease-out) both;
}
.section-divider::before {
  content: "";
  flex: none;
  width: 4px;
  height: 15px;
  border-radius: 2px;
  background: linear-gradient(180deg, var(--brand-400), var(--brand-700));
  box-shadow: 0 0 0 3px var(--brand-100);
}
.section-divider::after {
  content: "";
  flex: 1;
  height: 1px;
  background: linear-gradient(90deg, var(--line-300), transparent 88%);
}

/* =========================================================
   5. 按钮
   ========================================================= */
.stButton > button,
[data-testid="stBaseButton-secondary"],
button[kind="secondary"],
[data-testid="stDownloadButton"] button,
a[data-testid="stLinkButton"] {
  width: 100%;
  min-height: 2.6rem;
  padding: .5rem 1rem;
  font-family: var(--font);
  font-size: .88rem;
  font-weight: 600;
  color: var(--ink-700);
  background: linear-gradient(180deg, #FFFFFF 0%, #FAFBFD 100%);
  border: 1px solid var(--line-300);
  border-radius: var(--r-sm);
  box-shadow: var(--sh-xs), var(--hi-card);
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
  border-color: var(--brand-300);
  background: linear-gradient(180deg, #FFFFFF 0%, var(--brand-50) 100%);
  box-shadow: 0 0 0 3px rgba(76,111,232,.10), var(--sh-1);
  transform: translateY(-1px);
}
.stButton > button:active:not(:disabled),
[data-testid="stBaseButton-secondary"]:active:not(:disabled),
button[kind="secondary"]:active:not(:disabled) {
  transform: translateY(0);
  box-shadow: var(--sh-xs);
}

/* 主按钮：品牌渐变 + 内高光 + 弥散阴影 */
button[kind="primary"],
[data-testid="stBaseButton-primary"] {
  color: #fff;
  background: linear-gradient(180deg, var(--brand-500) 0%, var(--brand-600) 58%, var(--brand-700) 100%);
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
  background: linear-gradient(180deg, #5B7BF0 0%, var(--brand-500) 58%, var(--brand-600) 100%);
  border-color: var(--brand-700);
  box-shadow: var(--sh-brand-hover);
  transform: translateY(-1px);
}
button[kind="primary"]:active:not(:disabled),
[data-testid="stBaseButton-primary"]:active:not(:disabled) {
  transform: translateY(0);
  box-shadow: var(--sh-brand);
}
button:disabled, button[disabled] {
  opacity: .45;
  box-shadow: none;
  transform: none;
  cursor: not-allowed;
}

/* =========================================================
   6. 表单控件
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
  box-shadow: inset 0 1px 2px rgba(15,23,42,.035), var(--sh-xs);
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}
[data-baseweb="input"]:hover,
[data-baseweb="select"] > div:hover {
  border-color: var(--line-400);
}
[data-baseweb="input"]:focus-within,
[data-baseweb="select"] > div:focus-within,
[data-testid="stTextInput"] [data-baseweb="input"]:focus-within {
  border-color: var(--brand-500);
  box-shadow: 0 0 0 4px rgba(76,111,232,.15), var(--sh-xs);
}
[data-baseweb="input"] input::placeholder,
[data-testid="stTextInput"] input::placeholder {
  color: var(--ink-300);
}

/* 标签 */
[data-testid="stWidgetLabel"] label,
[data-testid="stWidgetLabel"] p {
  font-size: .8rem;
  font-weight: 650;
  color: var(--ink-600);
  letter-spacing: .01em;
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
  padding: .44rem .62rem;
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
  transition: transform var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}
[data-testid="stSlider"] [data-baseweb="slider"] [role="slider"]:hover {
  transform: scale(1.14);
  box-shadow: 0 0 0 5px rgba(76,111,232,.14), var(--sh-2);
}
[data-testid="stSlider"] [data-testid="stTickBar"] {
  color: var(--ink-400);
  font-size: .74rem;
}

/* 复选框 */
[data-baseweb="checkbox"] span:first-child {
  border-radius: 5px;
  border-color: var(--line-400);
}

/* 上传区 */
[data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"],
[data-testid="stFileUploader"] section {
  background: var(--surface-2);
  border: 1.5px dashed var(--line-400);
  border-radius: var(--r-md);
  transition: border-color var(--dur) var(--ease), background-color var(--dur) var(--ease),
              box-shadow var(--dur) var(--ease);
}
[data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"]:hover,
[data-testid="stFileUploader"] section:hover {
  border-color: var(--brand-500);
  background: var(--brand-50);
  box-shadow: 0 0 0 4px rgba(76,111,232,.08);
}

/* 进度条 */
[data-testid="stProgress"] > div > div > div > div {
  background: linear-gradient(90deg, var(--brand-500), var(--jade-500));
  border-radius: var(--r-pill);
}

/* =========================================================
   7. 工作区导航
   ========================================================= */
.st-key-workspace_page, .st-key-workspace_page [data-testid="stRadio"] { width:100% !important; }
[aria-label="工作区导航"] > div:has(> [data-testid="stRadioOption"]) {display:contents;}
[aria-label="工作区导航"] [data-testid="stRadioOption"] > span:has(input) {
    position:absolute; opacity:0; width:1px; height:1px;
}
[data-testid="stLayoutWrapper"] > [data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] h4) {
    background:var(--surface);border-radius:var(--r-lg);box-shadow:var(--sh-1);
}
[data-testid="stRadio"] [role="radiogroup"][aria-label="工作区导航"] {
  width:100% !important;
  display:grid; grid-template-columns: repeat(5, minmax(0,1fr));
  gap:.35rem; padding:5px;
  background:var(--surface); border-radius:var(--r-md); box-shadow:var(--sh-1);
}
[aria-label="工作区导航"] label:is([data-baseweb="radio"],[data-testid="stRadioOption"]) {
  align-items:center; justify-content:center; margin:0; border-radius:var(--r-sm);
  padding:.52rem .2rem; transition:background-color .15s;
}
[aria-label="工作区导航"] label:is([data-baseweb="radio"],[data-testid="stRadioOption"]) > div:first-child {
  position:absolute; opacity:0; width:1px; height:1px;
}
[aria-label="工作区导航"] label:is([data-baseweb="radio"],[data-testid="stRadioOption"]) p {
  color:var(--ink-600); font-weight:600; font-size:.93rem; margin:0;
}
[aria-label="工作区导航"] label:hover { background:var(--surface-2); }
[aria-label="工作区导航"] label:has(input:focus-visible) {outline:2px solid var(--brand-400);}
[aria-label="工作区导航"] label:has(input:checked) {background:var(--brand-50);}
[aria-label="工作区导航"] label:has(input:checked) p {color:var(--brand-700);}
.project-line {
  display:flex; gap:.8rem; align-items:center; flex-wrap:wrap; justify-content:space-between;
  padding:.3rem .2rem; color:var(--ink-500); font-size:.87rem;
}
.project-line strong {font-size:1rem; color:var(--ink-800); overflow-wrap:anywhere;}
.project-line strong:before {
  content:""; display:inline-block; width:.5rem; height:.5rem; background:var(--jade-600);
  border-radius:50%; margin-right:.6rem; vertical-align:.12rem;
}
@media (max-width:640px) {
  [data-testid="stRadio"] [role="radiogroup"][aria-label="工作区导航"] {grid-template-columns:1fr 1fr;}
  [aria-label="工作区导航"] > label:last-child, [aria-label="工作区导航"] > div:last-child > label {grid-column:1/-1;}
  .wb-masthead__body {padding:1.2rem; gap:.4rem;}
}

/* =========================================================
   8. 卡片：折叠面板
   ========================================================= */
details[data-testid="stExpander"],
[data-testid="stExpander"] {
  background: var(--surface);
  border: 1px solid var(--line-200);
  border-radius: var(--r-lg);
  box-shadow: var(--sh-1), var(--hi-card);
  overflow: hidden;
  transition: box-shadow var(--dur-slow) var(--ease), border-color var(--dur-slow) var(--ease);
}
details[data-testid="stExpander"]:hover,
[data-testid="stExpander"]:hover {
  border-color: var(--brand-200);
  box-shadow: var(--sh-2), var(--hi-card);
}
details[data-testid="stExpander"] > summary,
[data-testid="stExpander"] > summary {
  padding: .88rem 1.2rem;
  font-size: .92rem;
  font-weight: 600;
  color: var(--ink-800);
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
details[data-testid="stExpander"] > div { padding: .95rem 1.2rem 1.1rem; }
[data-testid="stExpanderIcon"] { transition: transform var(--dur-slow) var(--ease); }

/* =========================================================
   9. 提示条
   ---------------------------------------------------------
   Streamlit 的结构是 stAlert（外层）> [data-baseweb="notification"]（内层着色）。
   只给内层上色与描边，外层保持透明，避免出现「框中框」。
   类型标记在内层的 stNotificationContent{Info,Success,Warning,Error} 上，
   用 :has() 精确匹配（1.37 起 notification 上已没有 kind 属性）。
   ========================================================= */
[data-testid="stAlert"], .stAlert {
  background: transparent;
  border: none;
  box-shadow: none;
  padding: 0;
  font-size: .88rem;
  line-height: 1.65;
}
[data-testid="stAlert"] [data-baseweb="notification"],
.stAlert [data-baseweb="notification"] {
  border-radius: var(--r-md);
  border: 1px solid var(--line-200);
  box-shadow: var(--sh-xs);
  padding: .75rem .95rem;
}
/* 去掉 Streamlit 自带的左侧色条（由背景与描边承担语义） */
[data-testid="stAlert"] [data-baseweb="notification"] > div:first-child {
  border-left: none !important;
  padding-left: 0;
}

[data-testid="stAlert"]:has([data-testid="stNotificationContentInfo"]) [data-baseweb="notification"] {
  background: var(--brand-50);
  border-color: var(--brand-100);
  color: var(--brand-700);
}
[data-testid="stAlert"]:has([data-testid="stNotificationContentSuccess"]) [data-baseweb="notification"] {
  background: var(--jade-50);
  border-color: var(--jade-100);
  color: var(--jade-700);
}
[data-testid="stAlert"]:has([data-testid="stNotificationContentWarning"]) [data-baseweb="notification"] {
  background: var(--amber-50);
  border-color: var(--amber-100);
  color: var(--amber-700);
}
[data-testid="stAlert"]:has([data-testid="stNotificationContentError"]) [data-baseweb="notification"] {
  background: var(--rose-50);
  border-color: var(--rose-100);
  color: var(--rose-700);
}
/* 提示条内的正文与图标跟随语义色 */
[data-testid="stAlert"] [data-baseweb="notification"] [data-testid="stMarkdownContainer"],
[data-testid="stAlert"] [data-baseweb="notification"] [data-testid="stMarkdownContainer"] p {
  color: inherit;
}
[data-testid="stAlert"] [data-baseweb="notification"] svg {
  color: currentColor;
  opacity: .9;
}

/* Toast */
[data-testid="stToast"] {
  background: var(--ink-900);
  border-radius: var(--r-md);
  box-shadow: var(--sh-3);
}

/* =========================================================
   10. 侧边栏：扁平分区，不套卡片
   ========================================================= */
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #FBFCFE 0%, #F7F9FC 55%, #F2F5FA 100%);
  border-right: 1px solid var(--line-200);
  box-shadow: 1px 0 0 rgba(255,255,255,.7) inset, 10px 0 30px -22px rgba(15,23,42,.22);
}
[data-testid="stSidebarContent"],
[data-testid="stSidebar"] [data-testid="stAppViewBlockContainer"],
[data-testid="stSidebar"] [data-testid="stMainBlockContainer"],
[data-testid="stSidebar"] .block-container,
[data-testid="stSidebar"] > div {
  max-width: none !important;
  padding: 1.5rem 1.1rem 2.4rem !important;
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3 {
  font-size: .72rem;
  font-weight: 700;
  letter-spacing: .11em;
  text-transform: uppercase;
  color: var(--ink-500);
  margin: 1.5rem 0 .7rem;
  padding-bottom: .5rem;
  border-bottom: 1px solid var(--line-200);
}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] { font-size: .86rem; }
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
  font-size: .76rem;
  line-height: 1.6;
  color: var(--ink-500);
}
[data-testid="stSidebar"] [data-testid="stAlert"] {
  font-size: .8rem;
  box-shadow: none;
}
[data-testid="stSidebar"] [data-testid="stAlert"] [data-baseweb="notification"] {
  padding: .6rem .78rem;
  box-shadow: none;
  line-height: 1.6;
}
[data-testid="stSidebar"] .stButton > button,
[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"] {
  min-height: 2.3rem;
  padding: .38rem .75rem;
  font-size: .83rem;
}
/* 侧边栏里的纯图标按钮（新增主题 / 删除论文 / 删除笔记）：与输入框等高、方角 */
[data-testid="stSidebar"] [data-testid="stColumn"] .stButton > button {
  font-size: .95rem;
  min-height: 2.5rem;
  padding: .3rem;
}
[data-testid="stSidebar"] [data-testid="stText"] pre,
[data-testid="stSidebar"] pre {
  background: var(--surface);
  border: 1px solid var(--line-200);
  border-radius: var(--r-sm);
  padding: .46rem .68rem;
  font-family: var(--font);
  font-size: .8rem;
  color: var(--ink-700);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  box-shadow: var(--sh-xs);
}
[data-testid="stSidebar"] details[data-testid="stExpander"] > summary {
  padding: .58rem .85rem;
  font-size: .82rem;
}

/* 侧边栏品牌块 */
.wb-brand {
  display: flex;
  align-items: center;
  gap: .75rem;
  padding: .1rem 0 1.05rem;
  margin-bottom: .3rem;
  border-bottom: 1px solid var(--line-200);
}
.wb-brand__mark {
  flex: none;
  width: 36px;
  height: 36px;
  display: grid;
  place-items: center;
  border-radius: var(--r-sm);
  background: linear-gradient(135deg, var(--brand-500), var(--brand-700));
  color: #fff;
  font-size: 1.05rem;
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
  margin-top: .14rem;
}

/* =========================================================
   11. 对话区
   ========================================================= */
[data-testid="stChatMessage"] {
  background: transparent;
  padding: .35rem 0;
  gap: .8rem;
  animation: wb-rise var(--dur-slow) var(--ease-out) both;
}
[data-testid="stChatMessageContent"] {
  background: var(--surface);
  border: 1px solid var(--line-200);
  border-radius: 4px var(--r-md) var(--r-md) var(--r-md);
  padding: .85rem 1.1rem;
  box-shadow: var(--sh-1), var(--hi-card);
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
  padding-top: .5rem;
  background: transparent;
  border: none;
  box-shadow: none;
}
[data-testid="stChatInput"] > div {
  background: var(--surface);
  border: 1px solid var(--line-300);
  border-radius: var(--r-lg);
  box-shadow: var(--sh-3), var(--hi-card);
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}
[data-testid="stChatInput"] > div:focus-within {
  border-color: var(--brand-500);
  box-shadow: 0 0 0 4px rgba(76,111,232,.14), var(--sh-3);
}
/* 发送按钮：品牌色圆形 */
[data-testid="stChatInputSubmitButton"] {
  border-radius: var(--r-sm);
  color: var(--brand-600);
  transition: background-color var(--dur) var(--ease), color var(--dur) var(--ease);
}
[data-testid="stChatInputSubmitButton"]:hover {
  background: var(--brand-50);
  color: var(--brand-700);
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
  color: var(--ink-600);
  font-weight: 700;
  font-size: .76rem;
  letter-spacing: .05em;
  text-transform: uppercase;
  border-bottom: 1px solid var(--line-200);
  padding: .64rem .85rem;
  text-align: left;
}
[data-testid="stMarkdownContainer"] tbody td {
  padding: .6rem .85rem;
  border-bottom: 1px solid var(--line-100);
  vertical-align: top;
}
[data-testid="stMarkdownContainer"] tbody tr:nth-child(even) { background: var(--surface-2); }
[data-testid="stMarkdownContainer"] tbody tr:last-child td { border-bottom: none; }
[data-testid="stMarkdownContainer"] tbody tr:hover { background: var(--brand-50); }

/* =========================================================
   12. 业务自定义块
   ========================================================= */
/* 摘要：左侧主色竖条 + 纸感底 */
.abstract-box {
  background: var(--surface-2);
  border: 1px solid var(--line-200);
  border-left: 3px solid var(--brand-400);
  border-radius: var(--r-sm);
  padding: .9rem 1.05rem;
  font-size: .86rem;
  line-height: 1.75;
  color: var(--ink-600);
  margin: .6rem 0;
}
.abstract-box b { color: var(--ink-800); font-weight: 650; }

/* 贡献与评分：琥珀色面板 */
.contribution-box {
  background: linear-gradient(135deg, var(--amber-50), #FDF6E9);
  border: 1px solid var(--amber-100);
  border-left: 3px solid var(--amber-500);
  border-radius: var(--r-sm);
  padding: .75rem .95rem;
  font-size: .84rem;
  line-height: 1.75;
  color: var(--amber-700);
  margin-bottom: .6rem;
  font-weight: 500;
}
.contribution-box b { color: var(--amber-700); font-weight: 700; }

/* 引用数徽章 */
.cite-badge {
  display: inline-flex;
  align-items: center;
  background: linear-gradient(180deg, var(--rose-500), var(--rose-600));
  color: #fff;
  padding: .12rem .6rem;
  border-radius: var(--r-pill);
  font-size: .76rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  box-shadow: 0 1px 0 rgba(255,255,255,.25) inset, 0 2px 6px -2px rgba(194,43,62,.6);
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
  background: var(--surface-3);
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
  box-shadow: var(--sh-1), var(--hi-card);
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
  padding: 1.1rem 1.2rem;
  box-shadow: var(--sh-2), var(--hi-card);
}
.wb-panel__title {
  font-size: .92rem;
  font-weight: 700;
  color: var(--ink-900);
  line-height: 1.45;
  margin-bottom: .8rem;
}
.wb-panel__meta {
  display: flex;
  flex-wrap: wrap;
  gap: .45rem;
  margin-bottom: .9rem;
}
.wb-panel__meta .wb-chip {
  color: var(--ink-700);
  background: var(--surface-2);
  border-color: var(--line-200);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
  box-shadow: var(--sh-xs);
}
.wb-panel__abstract {
  font-size: .82rem;
  color: var(--ink-600);
  line-height: 1.75;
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
  gap: .6rem;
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
  box-shadow: var(--sh-1), var(--hi-card);
}
.tracker-new-badge {
  display: inline-block;
  background: linear-gradient(180deg, var(--amber-500), var(--amber-600));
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
  border-left: 3px solid var(--amber-500);
  border-radius: var(--r-sm);
  padding: .8rem 1rem;
  margin: .6rem 0;
  font-size: .86rem;
  line-height: 1.7;
  color: var(--amber-700);
}

/* =========================================================
   13. 动效与无障碍
   ========================================================= */
@keyframes wb-rise {
  from { opacity: 0; transform: translateY(8px); }
  to   { opacity: 1; transform: none; }
}

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: .001ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: .001ms !important;
    scroll-behavior: auto !important;
  }
}
.reading-text {
  padding: 14px 12px;
  font: 16px/1.95 Georgia, "Songti SC", SimSun, serif;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  color:var(--ink-800);
}
.reading-text mark {
  background:#ffeb9d;
  color:#372d10;
  border-radius:2px;
}
iframe[title$="paper_page"] {border-radius:10px;border:1px solid var(--line-300);}
</style>
"""


def setup_page():
    """注入设计系统样式并渲染页首。"""
    st.set_page_config(page_title="学术文献研读助手", layout="wide", page_icon="🎓")
    st.markdown(_CSS, unsafe_allow_html=True)
    st.markdown(
        """
        <div class="wb-masthead">
          <div class="wb-masthead__body">
            <div>
              <div class="wb-eyebrow">Research Workspace</div>
              <h1 class="wb-masthead__title">学术文献研读助手</h1>
            </div>
            <p class="wb-masthead__sub">定选题、查文献、核对证据、准备组会。</p>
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
    return st.checkbox(label, key=key)
