# ANSAPRA — Promotion Copy Drafts

Drafts for external channels. Adapt wording before posting; keep every claim
aligned with what the engine actually does (see `README-adaptive.md`).

## Guardrails (applies to every channel)

- Do **not** claim an official partnership with *Nature*, *Science*, SCI or any
  journal. The project reads literature; it is not affiliated with publishers.
- Do **not** promise measurable outcomes ("raises your score", "makes you a
  researcher"). Describe support for reading, not guaranteed results.
- Do **not** post real learner answers, profiles or interaction data.
- The adaptive plan does not rewrite source text; say "adapts ordering, mode
  and presentation", not "rewrites papers for you".
- Include the live link `https://ansapra.com` and the repo
  `https://github.com/KettyHu/ANSAPRA` where the platform allows links.

---

## English side

### Product Hunt

**Name:** ANSAPRA

**Tagline:** An adaptive reader that breaks scientific papers into units matched to your level.

**Description:**

> Most scientific papers are written for researchers, and high-school readers
> usually stall on methods and jargon. ANSAPRA keeps the source text intact and
> adapts how each part is presented: it unitises the paper, picks a reading mode
> per unit (skim / build / deep / check) against the reader's estimated ability,
> serves a short check item, and updates a five-dimension ability profile after
> every answer.
>
> The planning layer is deterministic and auditable — no LLM rewrites the paper,
> and every judgement binds to a verified source span. The engine combines a
> 2PL IRT model, Elo item calibration, Bayesian Knowledge Tracing and a LinUCB
> contextual bandit, implemented in the Python standard library.
>
> Built as a student project for anyone starting to read English STEM literature.

**Tags:** education, edtech, reading, learning, open-source, research-tools

### Show HN / Hacker News

**Title:** Show HN: ANSAPRA — adaptive scientific-paper reader with IRT, Elo, BKT and LinUCB

**Body:**

> Hi HN — I built ANSAPRA, an adaptive reading companion for natural-science
> papers aimed at high-school readers.
>
> Rather than summarising a paper, it adapts the reading path:
>
> - Papers are unitised into PMER propositions with verified source offsets.
> - Each unit gets a SKIM / BUILD / DEEP / CHECK mode from a ZPD rule band; a
>   LinUCB bandit takes over mode selection after 16 logged events.
> - Answers update unit difficulty (Elo), the reader's five-dimension ability
>   vector (2PL IRT), concept mastery (BKT, with forgetting decay), and the
>   bandit reward.
>
> The plan contains no LLM call, so it cannot hallucinate a sentence that is
> not in the paper. Runtime is Python stdlib + Flask; persistence is atomic
> JSON under a process lock.
>
> Live demo: https://ansapra.com
> Repo: https://github.com/KettyHu/ANSAPRA
>
> I'd welcome feedback on the difficulty model and the cold-start policy.

### X / Twitter (short post)

> Built ANSAPRA: an adaptive reader that splits a scientific paper into units
> and picks a reading mode per unit based on your estimated ability.
>
> 2PL IRT · Elo calibration · BKT mastery · LinUCB bandit · no LLM rewrite,
> auditable decisions.
>
> Demo: https://ansapra.com · Code: https://github.com/KettyHu/ANSAPRA

**Thread opener (optional follow-up):**

> A few notes on what's actually implemented vs. still open: the engine
> adapts ordering, mode and presentation; per-mode text rewriting and semantic
> distractors are still on the backlog. Happy to walk through the policy code
> if anyone is building similar adaptive-learning tools.

---

## 中文侧

### 小红书

**标题候选（均 ≤20 字）**

1. 读英文文献读不下去？我做了个自适应阅读器
2. 竞赛生啃论文工具：按你的水平拆小节
3. 高中生也能读科研论文的自适应工具
4. 读文献总卡在方法部分？试试这个
5. 我给自己做了个论文自适应阅读助手

**正文草稿**

> 最近一直在做一个叫 ANSAPRA 的小项目～简单说就是把一篇英文科研论文
> 拆成一个个小单元，然后根据你当前的水平决定这一段是速读、搭框架、
> 深读还是做检测题，读完答完题还会更新你的能力画像。
>
> 和普通"AI 总结论文"不太一样的地方是：它不会改写原文，每个判断都
> 能对应回原文片段，不会编出论文里没有的句子。后端用了 IRT 能力估计、
> Elo 难度校准、BKT 概念掌握追踪和 LinUCB 老虎机这些比较经典的自适应
> 学习方法。
>
> 适合刚开始读英文文献、准备竞赛或科研项目的同学试试看，有反馈
> 欢迎告诉我～线上地址：https://ansapra.com

**话题标签（按平台惯例挑选）**：#科研入门 #竞赛备考 #文献阅读 #学习工具 #自适应学习 #高中生科研

### V2EX / 掘金 / 少数派（技术向帖子）

**标题：** 用 IRT + Elo + BKT + LinUCB 做了一个论文自适应阅读引擎（Flask，纯标准库）

**正文开头：**

> 介绍一下 ANSAPRA 的后端自适应层。目标读者是刚开始读自然科学英文
> 论文的高中生。和"粘贴出摘要"的工具不同，这里的自适应落在三件事上：
> 单元顺序、单元阅读模式、呈现方式；原文不改写。
>
> 流程：切分带原文偏移的单元 → 冷启动表面特征估难度 → ZPD 规则带选
> 初始模式，满 16 条事件后 LinUCB 接续 → 答题后更新 Elo 难度、五维能力
> 向量、BKT 概念掌握度。引擎只用 Python 标准库，持久化为原子写 JSON。
>
> 线上 demo：https://ansapra.com
> 仓库：https://github.com/KettyHu/ANSAPRA
>
> 目前难点：冷启动难度还没对人工难度评分做过校验，干扰项生成也只有
> 完形和角色题，欢迎有自适应学习 / 教育测量经验的朋友交流。

### 知乎（回答"高中生如何开始读英文科研论文"类问题）

**回答开头：**

> 分享一个我自己在做的工具 ANSAPRA。读不下去论文，通常不是词汇量
> 单一问题，而是难度、术语铺垫和阅读节奏没有跟上。这个工具把论文拆
> 成单元，按读者能力决定每个单元的读法，并在答题后更新能力画像；规划
> 链路是确定性规则加上下文老虎机，不改写原文，判断可回溯到原文片段。
>
> 方法上参考了 2PL 项目反应理论、Elo 在线校准、贝叶斯知识追踪和
> LinUCB 上下文老虎机。线上体验在 https://ansapra.com ，开源代码在
> https://github.com/KettyHu/ANSAPRA 。
