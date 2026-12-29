<div align="center">

# ANSAPRA

![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB)
![Flask](https://img.shields.io/badge/Flask-3.x-000000)
![License](https://img.shields.io/badge/License-MIT-green)
![Version](https://img.shields.io/badge/version-2.2.24-blue)
![Self-check](https://img.shields.io/badge/self--check-passing-brightgreen)

**面向高中生的自然科学论文自适应阅读助手**  
*An adaptive reading companion that helps high-school students read natural-science papers*

**简体中文** ｜ [English](#english)

[🌐 在线体验 ansapra.com](https://ansapra.com) ·
[📄 项目介绍页](https://kettyhu.github.io/ANSAPRA/) ·
[🧠 自适应引擎说明](README-adaptive.md) ·
[📋 更新日志](CHANGELOG.md)

<img src="https://raw.githubusercontent.com/KettyHu/KettyHu/main/assets/ansapra-bee.png" alt="ANSAPRA bee mascot" width="120" />

</div>

---

## 简体中文

### 这是什么

英文自然科学论文是写给研究者的：高中同学读到方法与术语就开始卡壳。市面上的工具要么面向专业读者，要么把整篇论文压成一篇科普摘要。ANSAPRA 走中间路线——**保留原文不动，只调整“每一部分怎么呈现给孩子读”**。

上传一篇 PDF 论文，ANSAPRA 会：

- 在左边保留**原文 PDF**，右边给出**中文逐段解读**；
- 把论文拆成**可定位的阅读单元**，根据你当前的能力估计，为每个单元决定「速读 / 搭建 / 深读 / 检测」的阅读方式；
- 读完一段可以顺手做一道**检测题**，答题后更新五维能力画像（词汇、概念、方法、统计、语言）和概念掌握度；
- 自适应规划链路**不调用大模型改写原文**，每条判断都绑定回原文可引用的片段，避免编造论文里不存在的内容。

### 主要功能

| 功能 | 说明 |
| --- | --- |
| 📖 论文解读 | 上传 PDF → 左侧原文、右侧中文逐段解读，支持选中英文原文即时对照 |
| 🧠 自适应阅读 | 按单元决定 SKIM / BUILD / DEEP / CHECK 读法；低能力时自动把术语单元提前“预热” |
| 📊 五维能力画像 | 能力不是单一分数，而是 `vocab / concept / method / stat / lang` 五个维度 |
| ✅ 内置检测题 | 完形填空 / 角色题，答案留在服务端，不会下发到浏览器 |
| 🗺 思维导图 | 解读内容一键生成结构图，可缩放、拖动查看 |
| 🖍 原文标注 | 在原文 PDF 上高亮、批注，刷新后仍然保留 |
| 📄 导出 PDF | 「下载」直接保存一份排版好的 PDF 文件（A4，可点击的 DOI 链接） |
| 🎨 个性外观 | 中文字体、字号、行高、字间距、文字颜色、5 套主题、自定义背景图片及其透明度 |
| 🌍 中英双语 | 整个界面支持中文 / English 一键切换 |
| 📱 可安装应用 | PWA：可“安装”到桌面或手机主屏；仓库另含 Capacitor 安卓外壳 |
| 🕘 阅读进度与历史 | 自动记住上次读到的位置，历史记录可重新打开任意一篇解读 |

### 它是怎么做到自适应的

一篇论文进来，引擎走五步：

1. **拆单元（Unitise）** —— 把文本拆成带 PMER 标签（`CLAIM` / `METHOD` / `EVIDENCE` / `TERM` / `CONTEXT`）的命题，每个单元绑定精确的原文位置；找不到原文对应的判断会被丢弃。
2. **定难度（Calibrate）** —— 单元难度先由冷启动公式给出（长度、术语密度、数字密度、句法负荷、中英混排、概念新颖度），之后通过共享的 Elo 题库不断校准。
3. **做规划（Plan）** —— 先用「最近发展区」规则给出每个单元的初始读法；累计 16 条事件后，由 LinUCB 上下文老虎机微调（每次最多升降一档）。
4. **呈现（Serve）** —— 打开单元时按读法决定呈现方式（先给主旨、先给术语条、先看数据卡、先做题等），并可能插入一道检测题。
5. **更新（Update）** —— Elo 更新题目难度，2PL IRT 更新读者能力向量，BKT 更新概念掌握度，老虎机学习不同读法的收益。

用到的模型：**2PL 项目反应理论**（`p = 1 / (1 + exp(-a·(θ − b − δ)))`）、**Elo 在线校准**、**贝叶斯知识追踪（BKT）**（含 21 天遗忘半衰期）、**LinUCB 上下文老虎机**、**PMER 命题分层**。

完整参数表、数据模型和待办见 [`README-adaptive.md`](README-adaptive.md)。

### 技术栈

- **后端**：Python + Flask 2.3；自适应引擎只用标准库（不依赖 numpy / 数据库），部署机上可直接跑。
- **前端**：原生 JavaScript 面板 + 单个 Jinja 模板 + CSS 覆盖层，`zh / en` 两套语言包。
- **存储**：进程锁保护的原子 JSON 文件写入；运行时数据（`data/`、`uploads/`）不提交到仓库。

完整依赖见 [`requirements.txt`](requirements.txt)。

### 快速开始

```powershell
# 在项目根目录
pip install -r requirements.txt

# 复制 .env.example 为 .env，并填入 DEEPSEEK_API_KEY（AI 解读需要）
Copy-Item .env.example .env

$env:PORT = '5055'
$env:SESSION_COOKIE_SECURE = '0'
python app.py
```

然后浏览器打开 `http://127.0.0.1:5055/`。

### 自检命令

```powershell
python tools/selfcheck_adaptive.py   # 离线：单元拆分、模型、策略、老虎机、往返验证
python tools/e2e_adaptive_http.py    # HTTP：prepare、unit、quiz、answer、profile
python tools/ui_selfcheck.py         # 无头 Chrome：设置页、排版、编码
```

冒烟检查：`GET /` 返回入口页；`GET /api/v2/health` 与 `GET /v2-demo` 返回 200。

### 目录结构

```
ANSAPRA/
├── app.py                  # Flask 入口：路由、蓝图注册
├── adaptive/               # 自适应引擎
│   ├── text_utils.py       # 规范化、分句、概念抽取
│   ├── units.py            # 单元构建、PMER 标注、难度
│   ├── model.py            # 2PL、Elo、θ 更新、BKT、遗忘、先验
│   ├── policy.py           # ZPD 规则带、导航信号、LinUCB
│   ├── store.py            # 原子 JSON 持久化
│   ├── engine.py           # prepare / plan / feedback / quiz / profile
│   └── api.py              # /api/v2 蓝图接口
├── templates/index.html    # 页面骨架（解读页、设置页、自适应面板挂载点）
├── static/                 # js / css / 语言包 / 图片 / PWA 资源
├── tools/                  # 自检脚本与部署脚本
├── docs/                   # 架构设计、问卷规格、更新日志、运维手册
├── mobile/                 # Capacitor 安卓外壳
└── data/adaptive/          # 运行时数据（已 git-ignore）
```

### 文档与相关链接

- 🌐 在线站点：<https://ansapra.com>（海外镜像页：<https://kettyhu.github.io/ANSAPRA/>）
- [`docs/ANSAPRA-adaptive-reading-architecture.md`](docs/ANSAPRA-adaptive-reading-architecture.md) —— 自适应阅读完整设计（Kintsch 模型、PMER、两阶段生成、评估、风险）
- [`docs/ANSAPRA-v2-questionnaire-and-upgrades.md`](docs/ANSAPRA-v2-questionnaire-and-upgrades.md) —— 问卷改版与产品待办
- [`docs/CHANGELOG-adaptive.md`](docs/CHANGELOG-adaptive.md) —— 自适应引擎迭代记录
- [`README-adaptive.md`](README-adaptive.md) —— 引擎代码地图、数据模型与可调参数
- [`CHANGELOG.md`](CHANGELOG.md) —— 站点版本更新日志
- [`docs/CLOUDFLARE_TUNNEL.md`](docs/CLOUDFLARE_TUNNEL.md) —— 海外访问方案（Cloudflare Tunnel 运维手册）

### 当前状态

**已实现**：带原文定位的单元拆分；五维 θ 与问卷先验；2PL、Elo 校准、BKT 掌握度与遗忘；L0 规则 + L1 LinUCB 切换；确定性检测题；论文缓存、原子持久化与事件日志；按单元的呈现自适应；论文解读、思维导图、原文标注、PDF 导出、个性化外观、PWA。

**待办**：老用户问卷回填；按读法的文本改写（Phase B）；冷启动难度的人工效度验证；语义干扰项生成；独立的读者数据面板。

### 许可证

MIT License，详见 [`LICENSE`](LICENSE)。

### 联系

维护者：[KettyHu](https://github.com/KettyHu)。有问题、建议或合作意向，欢迎在本仓库开 Issue。

---

<a id="english"></a>

## English

### What is ANSAPRA

Natural-science papers are written for researchers, so most high-school readers stall at the methods and jargon. Existing tools either target experts or reduce a paper to a pop-science summary. ANSAPRA sits in between: it keeps the source text intact and adapts **how each part is presented** to the reader's estimated ability.

Upload a PDF paper, and ANSAPRA will:

- keep the **original PDF** on the left and a **paragraph-by-paragraph Chinese explanation** on the right;
- split the paper into **locatable reading units** and, for each unit, decide a reading mode — *skim / build / deep / check* — from your current ability estimate;
- offer a short **check item** after a unit and update a five-dimension ability profile (`vocab`, `concept`, `method`, `stat`, `lang`) plus per-concept mastery;
- keep the adaptive plan **deterministic and auditable**: every judgement binds to a verified source span, so the system cannot hallucinate a sentence that is not in the paper — no LLM rewriting is used in the planning path.

### Features

| Feature | Description |
| --- | --- |
| 📖 Paper interpretation | Upload a PDF: original on the left, Chinese paragraph explanation on the right; select source text for instant alignment |
| 🧠 Adaptive reading | Per-unit SKIM / BUILD / DEEP / CHECK decisions; term units are promoted as pre-teaching when ability is low |
| 📊 Five-dimension profile | Ability is tracked on `vocab`, `concept`, `method`, `stat`, `lang` — not a single score |
| ✅ Built-in check items | Deterministic cloze / role items; answer keys stay server-side and never reach the client |
| 🗺 Mind map | One-click concept map generated from the interpretation, zoomable and draggable |
| 🖍 Annotation | Highlight and annotate the original PDF; annotations survive a refresh |
| 📄 PDF export | "Download" saves a typeset A4 PDF file directly (with clickable DOI links) |
| 🎨 Appearance | Chinese font, size, line height, letter spacing, text colour, 5 themes, custom background image with adjustable opacity |
| 🌍 Bilingual UI | Switch between 简体中文 and English at any time |
| 📱 Installable | PWA (install to desktop or phone home screen); a Capacitor Android shell lives in `mobile/` |
| 🕘 Progress & history | Remembers where you stopped and lets you reopen any previous interpretation |

### How the adaptive engine works

For one paper, the engine runs five steps:

1. **Unitise** — split the text into PMER-labelled propositions (`CLAIM`, `METHOD`, `EVIDENCE`, `TERM`, `CONTEXT`) with exact source offsets; a judgement without a matching span is dropped.
2. **Calibrate** — unit difficulty starts from a cold-start surface model (length, term density, numeric density, syntactic load, code-switching, concept novelty), then refines through the shared Elo item bank.
3. **Plan** — a zone-of-proximal-development rule band picks the initial mode per unit; after 16 logged events, a LinUCB bandit may refine the choice, clipped to at most one step of intensity.
4. **Serve** — the reader opens a unit; its presentation follows the mode (gist reveal, term strip first, data chips, quiz-first) and may answer one check item.
5. **Update** — Elo moves unit difficulty, 2PL IRT moves the reader's ability vector, BKT moves concept mastery, and the bandit learns the payoff of the chosen mode.

Models used: **2PL item response theory** (`p = 1 / (1 + exp(-a·(θ − b − δ)))`), **Elo online calibration**, **Bayesian Knowledge Tracing** (with a 21-day forgetting half-life), the **LinUCB contextual bandit**, and **PMER proposition typing**.

The full parameter table, data model and backlog are in [`README-adaptive.md`](README-adaptive.md).

### Tech stack

- **Backend** — Python + Flask 2.3; the adaptive engine uses the standard library only (no numpy / database dependency), so it runs on the deployment host as-is.
- **Frontend** — vanilla JavaScript panels on a single Jinja template, CSS overlay layer, `zh` / `en` language bundles.
- **Persistence** — atomic JSON files under a process lock; runtime state (`data/`, `uploads/`) is git-ignored and never committed.

Runtime dependencies are listed in [`requirements.txt`](requirements.txt).

### Quick start

```powershell
# from the project root
pip install -r requirements.txt

# copy .env.example to .env and fill in DEEPSEEK_API_KEY (needed for AI interpretation)
Copy-Item .env.example .env

$env:PORT = '5055'
$env:SESSION_COOKIE_SECURE = '0'
python app.py
```

Then open `http://127.0.0.1:5055/`.

### Self-checks

```powershell
python tools/selfcheck_adaptive.py   # offline: units, model, policy, bandit, round-trip
python tools/e2e_adaptive_http.py    # HTTP: prepare, unit, quiz, answer, profile
python tools/ui_selfcheck.py         # headless Chrome: settings, layout, encoding
```

Smoke targets: `GET /` returns the entry page; `GET /api/v2/health` and `GET /v2-demo` return 200.

### Project structure

```
ANSAPRA/
├── app.py                  # Flask entry: routes, blueprint registration
├── adaptive/               # adaptive engine package
│   ├── text_utils.py       # normalisation, splitting, concept extraction
│   ├── units.py            # unit builder, PMER typing, difficulty
│   ├── model.py            # 2PL, Elo, theta update, BKT, decay, priors
│   ├── policy.py           # ZPD rule band, navigation flags, LinUCB
│   ├── store.py            # atomic JSON persistence
│   ├── engine.py           # prepare / plan / feedback / quiz / profile
│   └── api.py              # /api/v2 blueprint endpoints
├── templates/index.html    # page shell (interpretation, settings, adaptive mount)
├── static/                 # js / css / language bundles / images / PWA assets
├── tools/                  # self-check and deploy scripts
├── docs/                   # architecture, questionnaire spec, changelog, runbooks
├── mobile/                 # Capacitor Android wrapper
└── data/adaptive/          # runtime state (git-ignored)
```

### Docs and links

- 🌐 Live site: <https://ansapra.com> (mirror page: <https://kettyhu.github.io/ANSAPRA/>)
- [`docs/ANSAPRA-adaptive-reading-architecture.md`](docs/ANSAPRA-adaptive-reading-architecture.md) — full design proposal (Kintsch model, PMER, two-phase generation, evaluation, risks)
- [`docs/ANSAPRA-v2-questionnaire-and-upgrades.md`](docs/ANSAPRA-v2-questionnaire-and-upgrades.md) — questionnaire redesign and product backlog
- [`docs/CHANGELOG-adaptive.md`](docs/CHANGELOG-adaptive.md) — per-cycle engine change record
- [`README-adaptive.md`](README-adaptive.md) — engine code map, data model and tunable parameters
- [`CHANGELOG.md`](CHANGELOG.md) — site release changelog
- [`docs/CLOUDFLARE_TUNNEL.md`](docs/CLOUDFLARE_TUNNEL.md) — global access runbook (Cloudflare Tunnel)

### Status

**Implemented:** unitisation with verified source spans; five-dimension theta with questionnaire priors; 2PL pass probability, Elo calibration, BKT mastery and forgetting; L0 rules with L1 LinUCB hand-over; deterministic check items; cached papers, atomic persistence and an append-only event log; per-unit presentation adaptations; paper interpretation, mind map, PDF annotation, PDF export, appearance settings and PWA.

**Open backlog:** questionnaire backfill for existing learners; per-mode text rewriting (Phase B); validation of cold-start difficulty against human ratings; semantic distractor generation; a standalone reader dashboard.

### License

Released under the MIT License — see [`LICENSE`](LICENSE).

### Contact

Maintained by [KettyHu](https://github.com/KettyHu). Open an issue on this repository for questions, feedback or collaboration.
