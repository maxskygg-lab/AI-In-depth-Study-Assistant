"""页面级配置：设计系统（CSS 令牌与组件样式）与标题。"""

import streamlit as st

_CSS = """
<style>
/* ==========================================================================
   学术文献研读智能体 · 设计系统
   令牌层 -> 基础层 -> 组件层 -> 动效层
   ========================================================================== */

/* ---------- 1. 设计令牌 ---------- */
:root {
    --wb-primary: #4f46e5;
    --wb-primary-strong: #4338ca;
    --wb-primary-soft: #eef2ff;
    --wb-primary-ring: rgba(79, 70, 229, .18);
    --wb-accent: #0ea5e9;
    --wb-accent-soft: #e0f2fe;
    --wb-teal: #0d9488;
    --wb-teal-soft: #ccfbf1;
    --wb-amber: #d97706;
    --wb-amber-soft: #fffbeb;
    --wb-rose: #e11d48;
    --wb-rose-soft: #fff1f2;
    --wb-emerald: #059669;
    --wb-emerald-soft: #ecfdf5;

    --wb-ink: #0f172a;
    --wb-ink-2: #334155;
    --wb-muted: #64748b;
    --wb-faint: #94a3b8;

    --wb-line: #e5e7eb;
    --wb-line-soft: #eef1f6;
    --wb-surface: #ffffff;
    --wb-surface-2: #f8fafc;
    --wb-bg: #f6f7fb;

    --wb-r-sm: 8px;
    --wb-r-md: 12px;
    --wb-r-lg: 16px;
    --wb-r-xl: 20px;

    --wb-shadow-xs: 0 1px 2px rgba(15, 23, 42, .05);
    --wb-shadow-sm: 0 1px 2px rgba(15, 23, 42, .04), 0 2px 6px -2px rgba(15, 23, 42, .06);
    --wb-shadow-md: 0 2px 4px rgba(15, 23, 42, .04), 0 10px 24px -12px rgba(15, 23, 42, .18);
    --wb-shadow-lg: 0 4px 8px rgba(15, 23, 42, .04), 0 18px 40px -16px rgba(15, 23, 42, .22);

    --wb-ease: cubic-bezier(.22, .61, .36, 1);
    --wb-dur: .2s;

    --wb-font: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
        "Hiragino Sans GB", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif;
}

/* ---------- 2. 基础层：画布与排版 ---------- */
html, body, .stApp, [data-testid="stAppViewContainer"] {
    font-family: var(--wb-font);
    color: var(--wb-ink);
}

.stApp {
    background:
        radial-gradient(1100px 560px at 8% -12%, rgba(99, 102, 241, .10), transparent 62%),
        radial-gradient(880px 460px at 102% -4%, rgba(14, 165, 233, .085), transparent 58%),
        linear-gradient(180deg, #fbfbfe 0%, var(--wb-bg) 42%, #f4f6fb 100%);
    background-attachment: fixed;
}

.block-container {
    padding-top: 2.6rem;
    padding-bottom: 4rem;
    max-width: 1480px;
}

/* 顶部栏：透明化，与画布融为一体 */
header[data-testid="stHeader"],
[data-testid="stHeader"] {
    background: transparent;
    backdrop-filter: none;
}
[data-testid="stToolbar"] { right: .6rem; }

/* 标题层级 */
h1, h2, h3, h4 {
    font-family: var(--wb-font);
    color: var(--wb-ink);
    letter-spacing: -.015em;
    font-weight: 700;
}
h1 { font-size: 2.05rem !important; line-height: 1.2; }
h2 { font-size: 1.42rem !important; margin-bottom: .3rem; }
h3 { font-size: 1.12rem !important; }
h4 { font-size: 1rem !important; }

p, li, span, label, div { color: var(--wb-ink-2); }
p { line-height: 1.72; }

a {
    color: var(--wb-primary);
    text-decoration: none;
    transition: color var(--wb-dur) var(--wb-ease);
}
a:hover { color: var(--wb-primary-strong); text-decoration: underline; }

/* 分隔线：由实线改为柔和渐隐线 */
hr {
    border: none;
    height: 1px;
    margin: 1.6rem 0;
    background: linear-gradient(90deg, transparent, var(--wb-line) 18%, var(--wb-line) 82%, transparent);
}

/* 页面首屏 hero */
.wb-hero {
    position: relative;
    margin: -.4rem 0 1.6rem;
    padding: 1.35rem 1.6rem 1.35rem 1.7rem;
    border-radius: var(--wb-r-lg);
    background:
        linear-gradient(120deg, rgba(255, 255, 255, .96) 0%, rgba(255, 255, 255, .82) 100%),
        radial-gradient(420px 120px at 100% 0%, rgba(99, 102, 241, .16), transparent 70%);
    border: 1px solid var(--wb-line);
    box-shadow: var(--wb-shadow-md);
    overflow: hidden;
}
.wb-hero::before {
    content: "";
    position: absolute;
    left: 0; top: 0; bottom: 0;
    width: 5px;
    background: linear-gradient(180deg, var(--wb-primary), var(--wb-accent));
}
.wb-hero h1 {
    margin: 0 0 .35rem;
    font-size: 1.72rem;
    font-weight: 800;
    letter-spacing: -.02em;
    background: linear-gradient(92deg, #1e1b4b 0%, #4338ca 52%, #0ea5e9 100%);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
}
.wb-hero p {
    margin: 0;
    font-size: .93rem;
    color: var(--wb-muted);
    line-height: 1.6;
}
.wb-hero-tags { margin-top: .75rem; display: flex; gap: .45rem; flex-wrap: wrap; }
.wb-hero-tag {
    font-size: .74rem;
    font-weight: 600;
    letter-spacing: .02em;
    color: var(--wb-primary);
    background: var(--wb-primary-soft);
    border: 1px solid rgba(99, 102, 241, .16);
    padding: .16rem .6rem;
    border-radius: 999px;
}

/* ---------- 3. 组件层：按钮 ---------- */
.stButton > button,
.stDownloadButton > button,
.stLinkButton > button {
    width: 100%;
    border-radius: var(--wb-r-md);
    font-weight: 600;
    letter-spacing: .01em;
    font-family: var(--wb-font);
    border: 1px solid var(--wb-line);
    background: var(--wb-surface);
    color: var(--wb-ink-2);
    box-shadow: var(--wb-shadow-xs);
    transition: transform var(--wb-dur) var(--wb-ease),
                box-shadow var(--wb-dur) var(--wb-ease),
                background-color var(--wb-dur) var(--wb-ease),
                border-color var(--wb-dur) var(--wb-ease),
                color var(--wb-dur) var(--wb-ease);
}
.stButton > button:hover:not(:disabled),
.stDownloadButton > button:hover:not(:disabled),
.stLinkButton > button:hover:not(:disabled) {
    transform: translateY(-1px);
    border-color: #c7d2fe;
    color: var(--wb-primary-strong);
    box-shadow: 0 8px 20px -10px var(--wb-primary-ring);
}
.stButton > button:active:not(:disabled) { transform: translateY(0); }
.stButton > button:focus-visible,
.stDownloadButton > button:focus-visible {
    outline: none;
    border-color: var(--wb-primary);
    box-shadow: 0 0 0 3px var(--wb-primary-ring);
}

.stButton > button[kind="primary"],
.stDownloadButton > button[kind="primary"],
.stLinkButton > button[kind="primary"] {
    background: linear-gradient(135deg, #6d6bf0 0%, var(--wb-primary) 52%, var(--wb-primary-strong) 100%);
    border: 1px solid transparent;
    color: #fff;
    box-shadow: 0 1px 2px rgba(67, 56, 202, .28), 0 10px 22px -12px rgba(67, 56, 202, .6);
}
.stButton > button[kind="primary"]:hover:not(:disabled),
.stDownloadButton > button[kind="primary"]:hover:not(:disabled),
.stLinkButton > button[kind="primary"]:hover:not(:disabled) {
    background: linear-gradient(135deg, #5b57e8 0%, var(--wb-primary-strong) 55%, #3730a3 100%);
    box-shadow: 0 2px 4px rgba(67, 56, 202, .3), 0 16px 30px -12px rgba(67, 56, 202, .65);
    color: #fff;
}
.stButton > button:disabled,
.stDownloadButton > button:disabled {
    opacity: .48;
    box-shadow: none;
    transform: none;
}

/* ---------- 4. 组件层：输入 ---------- */
.stTextInput input, .stNumberInput input, .stTextArea textarea {
    border-radius: var(--wb-r-md);
    border: 1px solid var(--wb-line);
    background: var(--wb-surface);
    color: var(--wb-ink);
    font-family: var(--wb-font);
    box-shadow: var(--wb-shadow-xs);
    transition: border-color var(--wb-dur) var(--wb-ease), box-shadow var(--wb-dur) var(--wb-ease);
}
.stTextInput input:focus, .stNumberInput input:focus, .stTextArea textarea:focus {
    border-color: var(--wb-primary);
    box-shadow: 0 0 0 3px var(--wb-primary-ring);
    outline: none;
}
.stTextInput input::placeholder, .stTextArea textarea::placeholder { color: var(--wb-faint); }

[data-baseweb="select"] > div {
    border-radius: var(--wb-r-md);
    border: 1px solid var(--wb-line);
    background: var(--wb-surface);
    box-shadow: var(--wb-shadow-xs);
    transition: border-color var(--wb-dur) var(--wb-ease), box-shadow var(--wb-dur) var(--wb-ease);
}
[data-baseweb="select"]:hover > div { border-color: #c7d2fe; }
[data-baseweb="select"] > div:focus-within {
    border-color: var(--wb-primary);
    box-shadow: 0 0 0 3px var(--wb-primary-ring);
}
[data-baseweb="select"] svg { fill: var(--wb-muted); }

[data-baseweb="slider"] div[role="slider"] {
    background: linear-gradient(135deg, #6d6bf0, var(--wb-primary));
    box-shadow: 0 2px 6px rgba(79, 70, 229, .35);
}

.stFileUploader [data-testid="stFileUploaderDropzone"] {
    background: linear-gradient(180deg, #fcfcff, #f7f8fd);
    border: 1.5px dashed #cbd5e1;
    border-radius: var(--wb-r-lg);
    transition: border-color var(--wb-dur) var(--wb-ease), background var(--wb-dur) var(--wb-ease);
}
.stFileUploader [data-testid="stFileUploaderDropzone"]:hover {
    border-color: var(--wb-primary);
    background: linear-gradient(180deg, #fdfdff, #f2f4ff);
}

label, .stSelectbox label, .stTextInput label, .stSlider label {
    font-size: .82rem;
    font-weight: 600;
    color: var(--wb-muted);
    letter-spacing: .01em;
}

/* ---------- 5. 组件层：页签 ---------- */
[data-testid="stTabs"] [data-baseweb="tab-list"] {
    gap: .3rem;
    border-bottom: 1px solid var(--wb-line-soft);
    padding-bottom: 0;
}
[data-testid="stTabs"] button[data-baseweb="tab"] {
    height: 46px;
    padding: 0 1rem;
    font-weight: 650;
    font-size: .93rem;
    color: var(--wb-muted);
    background: transparent;
    border-radius: var(--wb-r-md) var(--wb-r-md) 0 0;
    transition: color var(--wb-dur) var(--wb-ease), background-color var(--wb-dur) var(--wb-ease);
}
[data-testid="stTabs"] button[data-baseweb="tab"]:hover {
    color: var(--wb-ink);
    background: rgba(99, 102, 241, .05);
}
[data-testid="stTabs"] button[data-baseweb="tab"][aria-selected="true"] { color: var(--wb-primary); }
[data-testid="stTabs"] div[data-baseweb="tab-highlight"] {
    background: linear-gradient(90deg, var(--wb-primary), var(--wb-accent));
    height: 3px;
    border-radius: 3px 3px 0 0;
}
[data-testid="stTabs"] div[data-baseweb="tab-border"] { background-color: transparent; }
[data-testid="stTabs"] [data-baseweb="tab-panel"] { padding-top: 1.35rem; }

/* ---------- 6. 组件层：侧边栏 ---------- */
section[data-testid="stSidebar"],
[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #fdfdff 0%, #f7f8fc 100%);
    border-right: 1px solid var(--wb-line);
    box-shadow: 1px 0 0 rgba(15, 23, 42, .02);
}
[data-testid="stSidebar"] [data-testid="stSidebarContent"] { padding: 1.1rem .95rem 2.4rem; }
[data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 {
    font-size: .8rem;
    font-weight: 700;
    letter-spacing: .12em;
    text-transform: uppercase;
    color: var(--wb-faint);
    margin: 1.35rem 0 .55rem;
}
[data-testid="stSidebar"] h2:first-child, [data-testid="stSidebar"] h3:first-child { margin-top: .2rem; }
[data-testid="stSidebar"] p { font-size: .84rem; line-height: 1.6; }
[data-testid="stSidebar"] .stButton > button {
    background: var(--wb-surface);
    font-size: .84rem;
    padding: .38rem .6rem;
}
[data-testid="stSidebar"] .stButton > button:hover:not(:disabled) {
    border-color: #c7d2fe;
    color: var(--wb-primary-strong);
}
/* 侧边栏论文清单：轻量条目卡片 */
[data-testid="stSidebar"] [data-testid="stText"] {
    font-size: .84rem;
    color: var(--wb-ink-2);
    padding: .3rem .6rem;
    border-radius: var(--wb-r-sm);
    border: 1px solid var(--wb-line-soft);
    background: var(--wb-surface);
    margin-bottom: .3rem;
    transition: border-color var(--wb-dur) var(--wb-ease), box-shadow var(--wb-dur) var(--wb-ease);
}
[data-testid="stSidebar"] [data-testid="stText"]:hover {
    border-color: #d5dcf5;
    box-shadow: var(--wb-shadow-xs);
}
[data-testid="stSidebar"] [data-testid="stExpander"] { border-radius: var(--wb-r-md); }

/* ---------- 7. 组件层：卡片与折叠面板（论文结果） ---------- */
details[data-testid="stExpander"] {
    background: var(--wb-surface);
    border: 1px solid var(--wb-line);
    border-radius: var(--wb-r-lg);
    box-shadow: var(--wb-shadow-sm);
    overflow: hidden;
    transition: box-shadow var(--wb-dur) var(--wb-ease),
                border-color var(--wb-dur) var(--wb-ease),
                transform var(--wb-dur) var(--wb-ease);
    animation: wb-fade .22s var(--wb-ease) both;
}
details[data-testid="stExpander"]:hover {
    border-color: #d5dcf5;
    box-shadow: var(--wb-shadow-md);
    transform: translateY(-1px);
}
details[data-testid="stExpander"] > summary {
    padding: .8rem 1.05rem;
    background: linear-gradient(180deg, #fcfcff, #f7f8fc);
    transition: background var(--wb-dur) var(--wb-ease);
}
details[data-testid="stExpander"] > summary:hover { background: linear-gradient(180deg, #f8f9ff, #f1f3fb); }
details[data-testid="stExpander"] > summary p {
    font-size: .96rem;
    font-weight: 650;
    color: var(--wb-ink);
    line-height: 1.5;
}
details[data-testid="stExpander"] > div { padding: .3rem 1.05rem 1rem; }

/* 带边框容器（笔记卡片等） */
[data-testid="stVerticalBlockBorderWrapper"] {
    background: var(--wb-surface);
    border: 1px solid var(--wb-line);
    border-radius: var(--wb-r-lg);
    box-shadow: var(--wb-shadow-sm);
    padding: 1rem 1.1rem;
    transition: transform var(--wb-dur) var(--wb-ease),
                box-shadow var(--wb-dur) var(--wb-ease),
                border-color var(--wb-dur) var(--wb-ease);
    animation: wb-rise .34s var(--wb-ease) both;
}
[data-testid="stVerticalBlockBorderWrapper"]:hover {
    transform: translateY(-2px);
    border-color: #d5dcf5;
    box-shadow: var(--wb-shadow-md);
}
[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stVerticalBlock"] { gap: .3rem; }

/* ---------- 8. 组件层：对话区 ---------- */
[data-testid="stChatMessage"] {
    animation: wb-rise .34s var(--wb-ease) both;
    padding: .35rem 0;
}
[data-testid="stChatMessage"] [data-testid="stChatMessageContent"],
[data-testid="stChatMessage"] .stChatMessageContent {
    background: var(--wb-surface);
    border: 1px solid var(--wb-line);
    border-radius: var(--wb-r-lg);
    padding: .85rem 1.05rem;
    box-shadow: var(--wb-shadow-sm);
    transition: box-shadow var(--wb-dur) var(--wb-ease);
}
[data-testid="stChatMessage"]:hover [data-testid="stChatMessageContent"] {
    box-shadow: var(--wb-shadow-md);
}
[data-testid="stChatMessage"][data-testid="stChatMessage"] p { color: var(--wb-ink-2); }

/* 用户消息：右对齐 + 品牌渐变气泡 */
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatar"] img[alt="user"],
                                   [data-testid="stChatMessageAvatar"] img[alt="User"]) [data-testid="stChatMessageContent"] {
    background: linear-gradient(135deg, #6366f1, #4f46e5 55%, #4338ca);
    border-color: transparent;
    color: #fff;
    box-shadow: 0 8px 20px -12px rgba(79, 70, 229, .7);
}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatar"] img[alt="user"],
                                   [data-testid="stChatMessageAvatar"] img[alt="User"]) p { color: #fff; }

/* 助手头像：品牌化 */
[data-testid="stChatMessageAvatar"] {
    border-radius: 50%;
    overflow: hidden;
    box-shadow: 0 2px 8px -2px rgba(79, 70, 229, .45);
    border: 1px solid rgba(255, 255, 255, .9);
}

/* 输入框：悬浮卡片感 */
[data-testid="stChatInput"] {
    padding: .2rem 0 .3rem;
}
[data-testid="stChatInput"] > div,
[data-testid="stChatInput"] .stChatInput {
    border-radius: var(--wb-r-xl);
    border: 1px solid var(--wb-line);
    background: var(--wb-surface);
    box-shadow: var(--wb-shadow-lg);
    transition: border-color var(--wb-dur) var(--wb-ease), box-shadow var(--wb-dur) var(--wb-ease);
}
[data-testid="stChatInput"] > div:focus-within {
    border-color: var(--wb-primary);
    box-shadow: 0 0 0 3px var(--wb-primary-ring), var(--wb-shadow-lg);
}
[data-testid="stChatInput"] textarea {
    background: transparent;
    border: none;
    box-shadow: none;
    font-family: var(--wb-font);
    font-size: .94rem;
}
[data-testid="stChatInput"] textarea:focus { outline: none; box-shadow: none; }

/* ---------- 9. 组件层：提示条 / 状态 ---------- */
[data-testid="stAlert"] {
    border-radius: var(--wb-r-md);
    border: 1px solid var(--wb-line);
    border-left-width: 4px;
    box-shadow: var(--wb-shadow-xs);
    font-size: .9rem;
}
[data-testid="stAlert"][data-baseweb="notification"] { border-radius: var(--wb-r-md); }

[data-testid="stMetric"] {
    background: var(--wb-surface);
    border: 1px solid var(--wb-line);
    border-radius: var(--wb-r-lg);
    padding: .85rem 1rem;
    box-shadow: var(--wb-shadow-sm);
    transition: transform var(--wb-dur) var(--wb-ease), box-shadow var(--wb-dur) var(--wb-ease);
}
[data-testid="stMetric"]:hover { transform: translateY(-1px); box-shadow: var(--wb-shadow-md); }
[data-testid="stMetric"] [data-testid="stMetricLabel"] { color: var(--wb-muted); font-weight: 600; }
[data-testid="stMetric"] [data-testid="stMetricValue"] {
    font-variant-numeric: tabular-nums;
    color: var(--wb-ink);
    font-weight: 750;
}

[data-testid="stSpinner"] svg { stroke: var(--wb-primary); }
[data-testid="stStatusWidget"] { font-size: .88rem; color: var(--wb-muted); }
[data-testid="stProgress"] > div > div > div { background: linear-gradient(90deg, var(--wb-primary), var(--wb-accent)); }

/* ---------- 10. 组件层：Markdown 内容 ---------- */
[data-testid="stMarkdownContainer"] p { color: var(--wb-ink-2); }
[data-testid="stMarkdownContainer"] strong { color: var(--wb-ink); font-weight: 680; }
[data-testid="stMarkdownContainer"] code {
    background: var(--wb-primary-soft);
    color: #3730a3;
    border-radius: 6px;
    padding: .1rem .34rem;
    font-size: .86em;
}
[data-testid="stMarkdownContainer"] pre {
    border-radius: var(--wb-r-md);
    border: 1px solid var(--wb-line);
    box-shadow: var(--wb-shadow-xs);
}
[data-testid="stMarkdownContainer"] blockquote {
    border-left: 3px solid var(--wb-primary);
    background: var(--wb-primary-soft);
    border-radius: 0 var(--wb-r-md) var(--wb-r-md) 0;
    padding: .5rem .9rem;
    margin: .8rem 0;
}
[data-testid="stMarkdownContainer"] blockquote p { color: var(--wb-ink-2); }

table {
    width: 100%;
    border-collapse: separate;
    border-spacing: 0;
    border: 1px solid var(--wb-line);
    border-radius: var(--wb-r-md);
    overflow: hidden;
    box-shadow: var(--wb-shadow-xs);
    font-size: .9rem;
}
table thead th {
    background: linear-gradient(180deg, #f8fafc, #f1f5f9);
    color: var(--wb-ink);
    font-weight: 680;
    text-align: left;
    border-bottom: 1px solid var(--wb-line);
    padding: .58rem .8rem;
    white-space: nowrap;
}
table tbody td {
    padding: .55rem .8rem;
    border-bottom: 1px solid var(--wb-line-soft);
    color: var(--wb-ink-2);
    line-height: 1.6;
}
table tbody tr:last-child td { border-bottom: none; }
table tbody tr:nth-child(even) { background: #fcfdff; }
table tbody tr { transition: background var(--wb-dur) var(--wb-ease); }
table tbody tr:hover { background: var(--wb-primary-soft); }

/* ---------- 11. 组件层：自定义样式块 ---------- */
.section-divider {
    display: flex;
    align-items: center;
    gap: .7rem;
    margin: 1.7rem 0 .9rem;
    font-size: .76rem;
    font-weight: 750;
    letter-spacing: .16em;
    text-transform: uppercase;
    color: var(--wb-muted);
}
.section-divider::after {
    content: "";
    flex: 1;
    height: 1px;
    background: linear-gradient(90deg, rgba(99, 102, 241, .32), rgba(14, 165, 233, .12) 55%, transparent);
}

.abstract-box {
    background: linear-gradient(180deg, #fcfdff, #f7f9fd);
    border: 1px solid var(--wb-line);
    border-left: 4px solid var(--wb-primary);
    border-radius: var(--wb-r-md);
    padding: .85rem 1rem;
    font-size: .89rem;
    line-height: 1.72;
    color: var(--wb-ink-2);
    box-shadow: var(--wb-shadow-xs);
    margin-bottom: .55rem;
}
.abstract-box b { color: var(--wb-ink); font-weight: 700; }

.contribution-box {
    background: linear-gradient(120deg, #fffbeb, #fef6e4 70%, #fef3c7);
    border: 1px solid #fde68a;
    border-left: 4px solid var(--wb-amber);
    border-radius: var(--wb-r-md);
    padding: .6rem .95rem;
    font-size: .85rem;
    color: #78350f;
    line-height: 1.65;
    box-shadow: 0 1px 2px rgba(180, 83, 9, .07);
    margin-bottom: .6rem;
    font-weight: 500;
}
.contribution-box b { color: #92400e; }

.cite-badge {
    display: inline-block;
    background: linear-gradient(135deg, #f43f5e, #e11d48);
    color: #fff;
    padding: .08rem .5rem;
    border-radius: 999px;
    font-size: .76rem;
    font-weight: 700;
    letter-spacing: .01em;
    box-shadow: 0 2px 6px -1px rgba(225, 29, 72, .45);
    vertical-align: middle;
}
.cite-loading { color: var(--wb-faint); font-size: .78rem; font-style: italic; }

.topic-badge {
    display: inline-block;
    background: linear-gradient(135deg, #6366f1, #4f46e5);
    color: #fff;
    padding: .1rem .62rem;
    border-radius: 999px;
    font-size: .76rem;
    font-weight: 650;
    margin-right: .28rem;
    box-shadow: 0 2px 6px -2px rgba(79, 70, 229, .5);
}

.note-card {
    background: var(--wb-surface);
    border: 1px solid var(--wb-line);
    border-radius: var(--wb-r-lg);
    padding: 1rem 1.15rem;
    margin-bottom: .75rem;
    box-shadow: var(--wb-shadow-sm);
    transition: transform var(--wb-dur) var(--wb-ease), box-shadow var(--wb-dur) var(--wb-ease),
                border-color var(--wb-dur) var(--wb-ease);
    animation: wb-rise .34s var(--wb-ease) both;
}
.note-card:hover {
    transform: translateY(-2px);
    border-color: #d5dcf5;
    box-shadow: var(--wb-shadow-md);
}
.note-card p { color: var(--wb-ink-2); }

.note-tag {
    display: inline-block;
    background: var(--wb-primary-soft);
    color: #4338ca;
    border: 1px solid rgba(99, 102, 241, .16);
    padding: .05rem .52rem;
    border-radius: 999px;
    font-size: .74rem;
    font-weight: 600;
    margin-right: .28rem;
}

.perf-badge {
    display: inline-block;
    background: linear-gradient(135deg, #d1fae5, #ecfdf5);
    color: #047857;
    border: 1px solid #a7f3d0;
    padding: .1rem .55rem;
    border-radius: 999px;
    font-size: .74rem;
    font-weight: 650;
    letter-spacing: .01em;
    box-shadow: 0 1px 3px rgba(4, 120, 87, .12);
}

.tracker-card {
    background: var(--wb-surface);
    border: 1px solid var(--wb-line);
    border-radius: var(--wb-r-lg);
    padding: .95rem 1.1rem;
    margin-bottom: .85rem;
    box-shadow: var(--wb-shadow-sm);
}
.tracker-new-badge {
    display: inline-block;
    background: linear-gradient(135deg, #f59e0b, #d97706);
    color: #fff;
    padding: .1rem .55rem;
    border-radius: 999px;
    font-size: .74rem;
    font-weight: 700;
    margin-left: .35rem;
    box-shadow: 0 2px 6px -2px rgba(217, 119, 6, .55);
}
.new-paper-card {
    background: linear-gradient(180deg, #fffdf5, #fffbeb);
    border: 1px solid #fde68a;
    border-left: 4px solid var(--wb-amber);
    border-radius: var(--wb-r-md);
    padding: .8rem 1rem;
    margin: .5rem 0;
    font-size: .88rem;
    line-height: 1.68;
    color: #78350f;
    box-shadow: 0 1px 2px rgba(180, 83, 9, .07);
}

.chat-panel {
    height: 520px;
    overflow-y: auto;
    border: 1px solid var(--wb-line);
    border-radius: var(--wb-r-lg);
    padding: .9rem 1rem;
    background: linear-gradient(180deg, #fcfdff, #f8fafc);
    margin-bottom: .75rem;
    box-shadow: inset 0 1px 3px rgba(15, 23, 42, .04);
}
.chat-user {
    background: linear-gradient(135deg, #6366f1, #4f46e5);
    color: #fff;
    border-radius: var(--wb-r-md);
    padding: .55rem .85rem;
    margin: .4rem 0;
    font-size: .89rem;
    box-shadow: 0 6px 16px -10px rgba(79, 70, 229, .8);
}
.chat-bot {
    background: var(--wb-surface);
    border: 1px solid var(--wb-line);
    border-radius: var(--wb-r-md);
    padding: .55rem .85rem;
    margin: .4rem 0;
    font-size: .89rem;
    box-shadow: var(--wb-shadow-xs);
}
.chat-notice { color: var(--wb-primary); font-size: .82rem; font-style: italic; margin: .3rem 0; }

/* 图谱侧信息卡 */
.wb-graph-card {
    background: linear-gradient(180deg, #fcfdff, #f8fafc);
    border: 1px solid var(--wb-line);
    border-left: 4px solid var(--wb-primary);
    border-radius: var(--wb-r-lg);
    padding: 1rem 1.1rem;
    box-shadow: var(--wb-shadow-md);
}
.wb-graph-title {
    font-size: .93rem;
    font-weight: 700;
    color: var(--wb-ink);
    margin-bottom: .7rem;
    line-height: 1.45;
}
.wb-graph-meta { display: flex; gap: .6rem; margin-bottom: .75rem; flex-wrap: wrap; }
.wb-chip {
    background: var(--wb-primary-soft);
    color: #4338ca;
    border: 1px solid rgba(99, 102, 241, .18);
    padding: .1rem .58rem;
    border-radius: 999px;
    font-size: .79rem;
    font-weight: 620;
}
.wb-chip-danger {
    background: var(--wb-rose-soft);
    color: #be123c;
    border-color: rgba(225, 29, 72, .18);
}
.wb-graph-abstract {
    font-size: .82rem;
    color: var(--wb-muted);
    max-height: 320px;
    overflow-y: auto;
    line-height: 1.72;
}
.wb-empty-graph {
    background: var(--wb-surface-2);
    border: 1px dashed #cbd5e1;
    border-radius: var(--wb-r-lg);
    padding: 1.1rem 1.2rem;
    color: var(--wb-muted);
    font-size: .88rem;
    line-height: 1.7;
}

/* ---------- 12. 滚动条与焦点 ---------- */
::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb {
    background: #cfd6e4;
    border-radius: 999px;
    border: 3px solid transparent;
    background-clip: content-box;
}
::-webkit-scrollbar-thumb:hover { background: #b3bdd2; background-clip: content-box; }
* { scrollbar-width: thin; scrollbar-color: #cfd6e4 transparent; }

*:focus-visible {
    outline: 2px solid var(--wb-primary);
    outline-offset: 1px;
}
.stButton > button:focus-visible,
.stTextInput input:focus-visible,
.stTextArea textarea:focus-visible,
[data-baseweb="select"] > div:focus-visible {
    outline: none;
}

/* ---------- 13. 动效 ---------- */
@keyframes wb-rise {
    from { opacity: 0; transform: translateY(8px); }
    to { opacity: 1; transform: translateY(0); }
}
@keyframes wb-fade {
    from { opacity: 0; }
    to { opacity: 1; }
}
[data-testid="stToast"], [data-testid="stAlertContainer"] { animation: wb-fade .24s var(--wb-ease) both; }

@media (prefers-reduced-motion: reduce) {
    *, *::before, *::after {
        animation-duration: .001ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: .001ms !important;
    }
}

/* ---------- 14. 深色模式兜底 ---------- */
@media (prefers-color-scheme: dark) {
    .abstract-box, .chat-bot, .note-card, .tracker-card, .wb-graph-card {
        background: rgba(30, 41, 59, .72);
        border-color: rgba(148, 163, 184, .22);
        color: var(--wb-ink-2);
    }
    .note-tag, .wb-chip { background: rgba(99, 102, 241, .18); color: #c7d2fe; }
    .wb-chip-danger { background: rgba(225, 29, 72, .16); color: #fecdd3; }
    .contribution-box, .new-paper-card {
        background: rgba(120, 53, 15, .18);
        border-color: rgba(251, 191, 36, .26);
        color: #fde68a;
    }
}
</style>
"""

_HERO = """
<div class="wb-hero">
    <h1>📖 学术文献研读智能体</h1>
    <p>检索 · 精读 · 对比 · 溯源——基于页码级证据链的深度文献研读工作台</p>
    <div class="wb-hero-tags">
        <span class="wb-hero-tag">🔍 语义 + BM25 混合检索</span>
        <span class="wb-hero-tag">📄 页码级原文引用</span>
        <span class="wb-hero-tag">🕸️ 文献关联图谱</span>
        <span class="wb-hero-tag">🩺 资料体检</span>
    </div>
</div>
"""


def setup_page():
    st.set_page_config(page_title="学术文献研读智能体", layout="wide", page_icon="🎓")
    st.markdown(_CSS, unsafe_allow_html=True)
    st.markdown(_HERO, unsafe_allow_html=True)


def confirm_destructive(label, key):
    """共用工作区下的破坏性操作需要先勾选确认；独立工作区直接放行。"""
    from services.vectorstore import workspace_is_shared

    if not workspace_is_shared():
        return True
    return st.checkbox(label, key=key, help="当前所有访问者共用同一个工作区，此操作会影响所有人")
