# ANSAPRA v2 — questionnaire and product upgrade spec

Scope: raise the site from "a reader with a long form" to "a reader that already knows what you
need". Two workstreams: (A) the adaptive questionnaire, (B) the reading experience around it.

---

## A. Adaptive questionnaire

### A1. Problems with the current form

1. **18 questions, one flat list.** Everyone answers the same set in the same order, so a
   15-year-old first-time reader and a competition finalist see identical wording.
2. **Answers are collected but never returned.** They are stored in `questionnaire` and fed to the
   prompt, but the reader's own defaults (summary depth, term density, font size, weekly plan)
   are not set from them. The user answers 18 questions and still has to configure everything by
   hand.
3. **No visible payoff.** Nothing on screen says "because you told us X, we did Y".

### A2. Proposed structure: 12 core + 4 profile, with skip logic

| Block | Question | Type | Feeds |
|---|---|---|---|
| Identity | 年级 / 学段 | single | vocabulary ceiling, default font size |
| Identity | 每周可投入阅读时间 | single | 推荐篇数、篇幅上限、推送节奏 |
| Purpose | 阅读目的（作业/竞赛/兴趣/考试） | single | 首屏默认展示结论还是方法 |
| Purpose | 是否有截止线 | single | 提醒与冲刺模式 |
| Skill | 阅读前的领域准备程度 | single | 是否默认展开背景知识块 |
| Skill | 最常卡住的地方（术语 / 统计 / 图表 / 英文长句 / 逻辑链） | multi | 术语提示强度、图表注释、拆句 |
| Skill | 对统计方法的熟悉度 | rating 1–5 | 是否展开 methods 与误差解释 |
| Taste | 喜欢的呈现方式（故事 / 数据 / 图解 / 原文） | single | 解读风格权重 |
| Taste | 可接受单篇长度 | single | 摘要或全文模式 |
| Taste | 偏好的知识框架形式 | single | 默认图表类型 |
| Habit | 通常在什么设备上读 | single | 版式与字号默认值 |
| Habit | 读完后想做什么（记笔记 / 分享 / 复习 / 出题） | multi | 结果页按钮 |

Profile block (new, four questions, each one tap):

1. 每周实际能读几篇（0–1 / 1–2 / 3–4 / 5+）
2. 更想先看到「结论速览」还是「方法与证据」
3. 术语遇到时希望「点一下就有解释」还是「结尾统一给术语表」
4. 有没有想追的固定领域（生物 / 医学 / 化学 / 环境 / 神经科学 / 物理）

### A3. What the answers change (the payoff)

| Answer | Automatic setting |
|---|---|
| 每周时间 ≤30 min | 默认「摘要 + 关键图表」，单篇上限 2 页 |
| 卡在术语 | 术语悬停开启，术语密度提高，末尾附术语表 |
| 卡在统计 | methods 默认折叠但加「人话版」旁注 |
| 目标驱动 / 有截止线 | 首屏先给结论与考点，加倒计时提醒 |
| 兴趣驱动 | 先给故事线与研究动机，弱化考点 |
| 设备为手机 | 字号 19px、行高 1.9、单栏 |
| 阅读后想复习 | 结果页自动生成 5 道自测题 |

Implementation notes:

- Questions live in `loadFullQuestionnaire()` (both zh and en template strings); collection is
  `collectQuestionnaireData()`. Extra keys are harmless — the backend stores the dict as-is and
  `app.py` reads keys by name, so unknown keys are ignored.
- Add `applyQuestionnaireDefaults(answers)` called right after submit: writes into
  `visualSettings` (font size, line height) and into `AppState.user.settings.reading`.
- Show a one-screen result card: "你的阅读画像" with 3 bullets and a "调整" link. This is the
  single biggest perceived-value change; without it the form feels like paperwork.
- Skip logic: if 年级 = 大学及以上, skip the "阅读前准备" question.

### A4. Form UX

- Progress bar with "第 3 / 16 题", one block per screen on mobile.
- Every option row: radio left, text right, 44px min height (done in revision b).
- Autosave per answer so a half-filled form is not lost.

---

## B. Product upgrades, by priority

### P0 — makes the site feel finished

1. **Reader shell**: sticky table of contents, paragraph numbering, reading progress bar, "回到
   上次位置", estimated reading time.
2. **Term popovers**: click a term → 2-line explanation + link to the source sentence. Terms
   extracted from the paper, cached per paper.
3. **Real figures only**: figures must come from the open-access paper with journal + DOI credit,
   or none at all. Synthetic microscopy images are not acceptable for a science-literacy product.
4. **Library**: save papers, tags, one-line notes, export to Markdown.
5. **Share card**: generate a 1080×1350 image with the paper title, one key finding, and the
   ANSAPRA mark — this is what makes students post it.

### P1 — makes it sticky

6. **Weekly digest**: 3 papers matched to the profile, one email or in-app card per week.
7. **Vocabulary notebook**: collected terms, spaced repetition, export.
8. **Reading dashboard**: papers read, time spent, most common blocker, streak.
9. **Class / club mode**: a teacher or club lead creates a group, assigns a paper, sees completion.
   This is the feature that makes EBC-style clubs adopt it.
10. **Citation export**: APA / AMA / BibTeX from the paper metadata.

### P2 — later

11. Collaborative annotation, read-aloud (TTS) with sentence highlight, offline cache of saved
    papers, plagiarism-free summary comparison ("what the abstract claims vs what the results
    show").

### Metrics worth watching

- Questionnaire completion rate (target: >70% of sign-ups).
- Time-to-first-interpretation (< 3 min).
- Week-2 return rate.
- Share-card generation per 10 readings.

---

## C. Immediate fixes shipped in this revision

- Reading text colour now applies to the interpretation body (it previously only recoloured the
  preview box in Visual Settings, never `#interpretation-content`).
- No fabricated figures: both synthetic plates were removed. Real, credited figures can be added
  as soon as a source is chosen.
