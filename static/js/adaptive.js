/* ANSAPRA adaptive reader front-end (API v2)
 *
 * Renders the plan that /api/v2 returns: a table of contents annotated by the
 * policy, one card per PMER unit, per-unit comprehension checks and a feedback
 * loop that updates the learner model on the server.
 *
 * No icon fonts and no innerHTML for server text: everything is built with
 * DOM nodes and textContent, so a stray character in a paper cannot break the
 * layout or inject markup.
 */
(function () {
    'use strict';

    var API = '/api/v2';
    var state = { payload: null, openUnitId: null, openSince: 0, quizCache: {} };

    var TEXT = {
        zh: {
            plan: '\u81ea\u9002\u5e94\u9605\u8bfb\u8ba1\u5212',
            sub: '\u6309\u5355\u5143\u62c6\u5f00\uff0c\u6bcf\u6bb5\u5355\u72ec\u5b9a\u96be\u5ea6\u548c\u8bfb\u6cd5',
            ability: '\u80fd\u529b\u4f30\u8ba1',
            units: '\u5355\u5143',
            policyRule: '\u89c4\u5219\u7b56\u7565',
            policyBandit: 'LinUCB \u7b56\u7565',
            toc: '\u76ee\u5f55',
            expand: '\u5c55\u5f00\u9605\u8bfb',
            collapse: '\u6536\u8d77',
            quiz: '\u68c0\u6d4b\u4e00\u4e0b',
            mark: '\u6807\u8bb0\u5df2\u61c2',
            loading: '\u52a0\u8f7d\u4e2d\u2026',
            updated: '\u6a21\u578b\u5df2\u66f4\u65b0',
            difficulty: '\u96be\u5ea6',
            predict: '\u9884\u6d4b\u7406\u89e3\u7387',
            correct: '\u6b63\u786e',
            wrong: '\u4e0d\u5bf9',
            navMastered: '\u5df2\u638c\u63e1',
            navFlow: '\u6b63\u5e38',
            navStretch: '\u6709\u70b9\u96be',
            navSupport: '\u9700\u8981\u652f\u67b6',
            exportQs: '\u4e0b\u8f7d\u5168\u90e8\u9898\u76ee',
            exportHint: '\u4e0b\u8f7d\u542b\u5168\u90e8\u68c0\u6d4b\u9898\u4e0e\u7b54\u6848\u7684 PDF\uff08\u5e26\u6c34\u5370\uff09',
            answered: '\u5df2\u4f5c\u7b54',
            modes: { SKIM: '\u901f\u8bfb', BUILD: '\u642d\u5efa', DEEP: '\u6df1\u8bfb', CHECK: '\u68c0\u6d4b' },
            error: '\u81ea\u9002\u5e94\u9762\u677f\u6682\u65f6\u4e0d\u53ef\u7528'
        },
        en: {
            plan: 'Adaptive reading plan',
            sub: 'The paper is cut into units, each with its own difficulty and reading mode',
            ability: 'Ability estimate',
            units: 'units',
            policyRule: 'Rule policy',
            policyBandit: 'LinUCB policy',
            toc: 'Contents',
            expand: 'Open unit',
            collapse: 'Close',
            quiz: 'Check me',
            mark: 'Got it',
            loading: 'Loading\u2026',
            updated: 'Model updated',
            difficulty: 'difficulty',
            predict: 'predicted comprehension',
            correct: 'Correct',
            wrong: 'Not quite',
            navMastered: 'mastered',
            navFlow: 'in flow',
            navStretch: 'a stretch',
            navSupport: 'needs support',
            exportQs: 'Download all questions',
            exportHint: 'Download a PDF with every check question and the answer key (watermarked)',
            answered: 'Answered',
            modes: { SKIM: 'Skim', BUILD: 'Build', DEEP: 'Deep', CHECK: 'Check' },
            error: 'Adaptive panel is unavailable right now'
        }
    };

    function dict() {
        var lang = state.payload && state.payload.language === 'en' ? 'en' : 'zh';
        return TEXT[lang];
    }

    function node(tag, cls, text) {
        var item = document.createElement(tag);
        if (cls) item.className = cls;
        if (text !== undefined && text !== null) item.textContent = String(text);
        return item;
    }

    function request(path, options) {
        var opts = options || {};
        opts.headers = Object.assign({ 'Content-Type': 'application/json' }, opts.headers || {});
        opts.credentials = 'same-origin';
        return fetch(API + path, opts).then(function (res) {
            return res.json().catch(function () { return {}; }).then(function (data) {
                if (!res.ok || data.success === false || data.ok === false) {
                    throw new Error(data.message || ('HTTP ' + res.status));
                }
                return data;
            });
        });
    }

    function post(path, body) {
        return request(path, { method: 'POST', body: JSON.stringify(body) });
    }

    function unitById(unitId) {
        if (!state.payload) return null;
        for (var i = 0; i < state.payload.units.length; i++) {
            if (state.payload.units[i].unit_id === unitId) return state.payload.units[i];
        }
        return null;
    }

    function orderedUnits() {
        var map = {};
        state.payload.units.forEach(function (u) { map[u.unit_id] = u; });
        var list = [];
        (state.payload.order || []).forEach(function (id) {
            if (map[id]) list.push(map[id]);
        });
        return list.length ? list : state.payload.units.slice();
    }

    function navClass(nav) {
        return 'adaptive-nav adaptive-nav-' + (nav || 'flow');
    }

    function navText(nav, d) {
        if (nav === 'mastered') return d.navMastered;
        if (nav === 'support') return d.navSupport;
        if (nav === 'stretch') return d.navStretch;
        return d.navFlow;
    }

    // ------------------------------------------------------------- header
    function buildHeader(payload) {
        var d = dict();
        var head = node('div', 'adaptive-head');

        var titles = node('div', 'adaptive-titles');
        titles.appendChild(node('h3', 'adaptive-title', d.plan));
        titles.appendChild(node('p', 'adaptive-sub', d.sub));

        var meta = node('div', 'adaptive-meta');
        var badge = node('span', 'adaptive-badge',
            payload.state && payload.state.policy === 'L1-LinUCB' ? d.policyBandit : d.policyRule);
        meta.appendChild(badge);
        if (payload.stats) {
            meta.appendChild(node('span', 'adaptive-chip',
                d.ability + ' ' + Number(payload.stats.ability).toFixed(2)));
            meta.appendChild(node('span', 'adaptive-chip',
                payload.stats.units + ' ' + d.units));
        }
        if (payload.paper_id) {
            var exportBtn = node('button', 'adaptive-export', d.exportQs);
            exportBtn.type = 'button';
            exportBtn.title = d.exportHint;
            exportBtn.addEventListener('click', function () {
                if (typeof window.exportAdaptiveQuestions === 'function') {
                    window.exportAdaptiveQuestions(exportBtn);
                }
            });
            meta.appendChild(exportBtn);
        }

        head.appendChild(titles);
        head.appendChild(meta);
        return head;
    }

    function buildBanner(payload) {
        if (!payload.banner || !payload.banner.length) return null;
        var box = node('ul', 'adaptive-banner');
        payload.banner.forEach(function (item) {
            box.appendChild(node('li', 'adaptive-banner-item', item.text));
        });
        return box;
    }

    function buildToc(payload) {
        var d = dict();
        var wrap = node('div', 'adaptive-toc');
        wrap.appendChild(node('span', 'adaptive-toc-label', d.toc));
        var items = node('div', 'adaptive-toc-items');
        orderedUnits().forEach(function (unit) {
            var chip = node('button', 'adaptive-toc-item', unit.unit_id.replace(/^u0?/, '') );
            chip.type = 'button';
            chip.title = unit.type_label + ' \u00b7 b=' + Number(unit.b).toFixed(2);
            chip.classList.add('adaptive-nav-' + (unit.nav || 'flow'));
            chip.addEventListener('click', function () {
                var card = document.querySelector('[data-adaptive-unit="' + unit.unit_id + '"]');
                if (card) {
                    card.scrollIntoView({ behavior: 'smooth', block: 'center' });
                    if (!card.classList.contains('is-open')) card.querySelector('.adaptive-open').click();
                }
            });
            items.appendChild(chip);
        });
        wrap.appendChild(items);
        return wrap;
    }

    // ------------------------------------------------- saved quiz answers
    // Keep each paper's answers in localStorage so refreshed / re-planned
    // panels still show what was already answered instead of resetting.
    function answersKey(paperId) {
        return 'ansapraAdaptiveAnswers_' + paperId;
    }

    function loadAnswers(paperId) {
        try {
            var raw = localStorage.getItem(answersKey(paperId));
            var obj = raw ? JSON.parse(raw) : {};
            return obj && typeof obj === 'object' ? obj : {};
        } catch (e) {
            return {};
        }
    }

    function loadAnswer(paperId, unitId) {
        return loadAnswers(paperId)[unitId] || null;
    }

    function saveAnswer(paperId, unitId, entry) {
        try {
            var all = loadAnswers(paperId);
            all[unitId] = entry;
            localStorage.setItem(answersKey(paperId), JSON.stringify(all));
        } catch (e) { /* quota or private mode: answering still works */ }
    }

    // --------------------------------------------------------------- card
    function buildCard(unit, payload) {
        var d = dict();
        var card = node('article', 'adaptive-card');
        card.setAttribute('data-adaptive-unit', unit.unit_id);
        card.setAttribute('data-mode', unit.mode);

        var head = node('div', 'adaptive-card-head');
        var left = node('div', 'adaptive-card-left');
        left.appendChild(node('span', 'adaptive-type adaptive-type-' + unit.type.toLowerCase(), unit.type_label));
        left.appendChild(node('span', 'adaptive-mode', d.modes[unit.mode] || unit.mode));
        left.appendChild(node('span', navClass(unit.nav), navText(unit.nav, d)));
        if (loadAnswer(payload.paper_id, unit.unit_id)) {
            left.appendChild(node('span', 'adaptive-chip adaptive-chip-done', d.answered));
        }
        head.appendChild(left);

        var right = node('div', 'adaptive-card-right');
        right.appendChild(node('span', 'adaptive-stat', 'b ' + Number(unit.b).toFixed(2)));
        var pct = Math.round((unit.p && unit.p[unit.mode] !== undefined ? unit.p[unit.mode] : 0) * 100);
        right.appendChild(node('span', 'adaptive-stat', 'p ' + pct + '%'));
        head.appendChild(right);
        card.appendChild(head);

        card.appendChild(node('p', 'adaptive-preview', unit.text));

        var body = node('div', 'adaptive-body');
        body.hidden = true;
        card.appendChild(body);

        var actions = node('div', 'adaptive-actions');
        var openBtn = node('button', 'btn btn-small adaptive-open', d.expand);
        openBtn.type = 'button';
        var quizBtn = node('button', 'btn btn-small adaptive-quiz', d.quiz);
        quizBtn.type = 'button';
        var markBtn = node('button', 'btn btn-small adaptive-mark', d.mark);
        markBtn.type = 'button';
        actions.appendChild(openBtn);
        actions.appendChild(quizBtn);
        actions.appendChild(markBtn);
        card.appendChild(actions);

        openBtn.addEventListener('click', function () {
            toggleUnit(unit, card, body, openBtn, payload);
        });

        quizBtn.addEventListener('click', function () {
            runQuiz(unit, body, card, payload);
            if (body.hidden) {
                body.hidden = false;
                card.classList.add('is-open');
                openBtn.textContent = dict().collapse;
            }
        });

        markBtn.addEventListener('click', function () {
            post('/feedback', {
                paper_id: payload.paper_id,
                unit_id: unit.unit_id,
                mode: unit.mode,
                expanded: true,
                marked: true,
                dwell_ms: state.openUnitId === unit.unit_id ? (Date.now() - state.openSince) : 0,
                language: payload.language
            }).then(function (res) {
                showUpdate(card, res);
                markBtn.disabled = true;
            }).catch(function (err) {
                showError(card, err);
            });
        });

        return card;
    }

    function gistLine(text) {
        var s = String(text).trim();
        if (s.length <= 40) return s;
        var cut = s.search(/[。！？!?；;：:，,]/);
        if (cut >= 12 && cut <= 60) return s.slice(0, cut + 1);
        return s.slice(0, 40) + '\u2026';
    }

    function numberPoints(text) {
        var found = String(text).match(/\d+(?:[.,]\d+)?\s*%|[nN]\s*=\s*\d+|p\s*[<>=]\s*0?\.\d+|\u00b1\s*\d+(?:\.\d+)?/g) || [];
        var out = [];
        found.forEach(function (token) {
            var clean = token.replace(/\s+/g, ' ').trim();
            if (out.indexOf(clean) === -1 && out.length < 5) out.push(clean);
        });
        return out;
    }

    function toggleUnit(unit, card, body, button, payload) {
        var d = dict();
        if (!body.hidden) {
            body.hidden = true;
            card.classList.remove('is-open');
            button.textContent = d.expand;
            if (state.openUnitId === unit.unit_id) {
                post('/feedback', {
                    paper_id: payload.paper_id,
                    unit_id: unit.unit_id,
                    mode: unit.mode,
                    expanded: true,
                    dwell_ms: Date.now() - state.openSince,
                    language: payload.language
                }).then(function (res) { showUpdate(card, res); }).catch(function () {});
                state.openUnitId = null;
            }
            return;
        }

        body.hidden = false;
        card.classList.add('is-open');
        button.textContent = d.collapse;
        state.openUnitId = unit.unit_id;
        state.openSince = Date.now();

        if (body.getAttribute('data-loaded')) return;
        body.textContent = d.loading;
        request('/unit/' + payload.paper_id + '/' + unit.unit_id, { method: 'GET' })
            .then(function (res) {
                body.textContent = '';
                var full = res.unit.text;
                var shown = unit.mode === 'SKIM' ? gistLine(full) : full;
                var prose = node('p', 'adaptive-text', shown);
                body.appendChild(prose);

                // 自适应呈现（Bruslavsky 的 adaptive presentation）：
                // SKIM 只给首句，BUILD 先术语后原句，DEEP 加数据点，CHECK 直接出题。
                if (unit.mode === 'SKIM' && shown !== full) {
                    var reveal = node('button', 'adaptive-reveal', '\u663e\u793a\u5b8c\u6574\u6bb5\u843d');
                    reveal.type = 'button';
                    reveal.addEventListener('click', function () {
                        prose.textContent = full;
                        reveal.remove();
                    });
                    body.appendChild(reveal);
                }

                if (unit.mode === 'BUILD' && res.unit.concepts && res.unit.concepts.length) {
                    var terms = node('div', 'adaptive-terms');
                    terms.appendChild(node('span', 'adaptive-terms-label', '\u5148\u8ba4\u672f\u8bed'));
                    res.unit.concepts.slice(0, 4).forEach(function (term) {
                        terms.appendChild(node('span', 'adaptive-term', term));
                    });
                    body.insertBefore(terms, prose);
                }

                if (unit.mode === 'DEEP') {
                    var nums = numberPoints(full);
                    if (nums.length) {
                        var data = node('div', 'adaptive-data');
                        data.appendChild(node('span', 'adaptive-terms-label', '\u6570\u636e\u70b9'));
                        nums.forEach(function (token) {
                            data.appendChild(node('span', 'adaptive-num', token));
                        });
                        body.appendChild(data);
                    }
                }

                body.setAttribute('data-loaded', '1');
                if (unit.mode === 'CHECK') {
                    runQuiz(unit, body, card, payload);
                }
            })
            .catch(function (err) {
                body.textContent = '';
                body.appendChild(node('p', 'adaptive-error', err.message || 'load failed'));
            });
    }

    // --------------------------------------------------------------- quiz
    function runQuiz(unit, body, card, payload) {
        var d = dict();
        body.hidden = false;
        body.textContent = d.loading;

        post('/quiz', {
            paper_id: payload.paper_id,
            unit_id: unit.unit_id,
            language: payload.language
        }).then(function (item) {
            body.textContent = '';
            var box = node('div', 'adaptive-quizbox');
            box.appendChild(node('p', 'adaptive-question', item.question));
            if (item.stem) box.appendChild(node('blockquote', 'adaptive-stem', item.stem));

            var saved = loadAnswer(payload.paper_id, unit.unit_id);
            var savedCorrect = saved && saved.answer_index !== undefined ? Number(saved.answer_index) : -1;
            var opts = node('div', 'adaptive-options');
            item.options.forEach(function (option, index) {
                var btn = node('button', 'adaptive-option', option);
                btn.type = 'button';
                if (saved) {
                    btn.disabled = true;
                    if (index === savedCorrect) btn.classList.add('is-right');
                    if (index === Number(saved.choice_index) && !saved.correct) btn.classList.add('is-wrong');
                }
                btn.addEventListener('click', function () {
                    opts.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
                    post('/answer', {
                        paper_id: payload.paper_id,
                        unit_id: unit.unit_id,
                        choice_index: index,
                        mode: unit.mode,
                        expanded: true,
                        dwell_ms: state.openUnitId === unit.unit_id ? (Date.now() - state.openSince) : 0,
                        language: payload.language
                    }).then(function (res) {
                        btn.classList.add(res.correct ? 'is-right' : 'is-wrong');
                        opts.querySelectorAll('button').forEach(function (b, i) {
                            if (i === res.answer_index) b.classList.add('is-right');
                        });
                        saveAnswer(payload.paper_id, unit.unit_id, {
                            choice_index: index,
                            correct: !!res.correct,
                            answer_index: res.answer_index,
                            explain: res.explain || ''
                        });
                        box.appendChild(node('p', 'adaptive-verdict',
                            (res.correct ? d.correct : d.wrong) + ' \u00b7 ' + (res.explain || '')));
                        showUpdate(card, res);
                    }).catch(function (err) { showError(card, err); });
                });
                opts.appendChild(btn);
            });
            box.appendChild(opts);
            if (saved) {
                box.appendChild(node('p', 'adaptive-verdict',
                    (saved.correct ? d.correct : d.wrong) + ' \u00b7 ' + (saved.explain || '')));
            }
            body.appendChild(box);
        }).catch(function (err) {
            body.textContent = '';
            body.appendChild(node('p', 'adaptive-error', err.message || 'quiz failed'));
        });
    }

    function showUpdate(card, res) {
        var d = dict();
        var old = card.querySelector('.adaptive-updated');
        if (old) old.remove();
        var line = node('p', 'adaptive-updated');
        var bits = [d.updated];
        if (res.b !== undefined) bits.push('b \u2192 ' + Number(res.b).toFixed(2));
        if (res.ability !== undefined) bits.push(d.ability + ' \u2192 ' + Number(res.ability).toFixed(2));
        if (res.p_next_same_mode !== undefined) {
            bits.push(d.predict + ' ' + Math.round(res.p_next_same_mode * 100) + '%');
        }
        line.textContent = bits.join('  \u00b7  ');
        card.appendChild(line);
    }

    function showError(card, err) {
        var old = card.querySelector('.adaptive-updated');
        if (old) old.remove();
        card.appendChild(node('p', 'adaptive-error', err && err.message ? err.message : 'failed'));
    }

    // ------------------------------------------------------------- render
    function render(payload) {
        var host = document.getElementById('adaptive-panel');
        if (!host) return;
        if (!payload || !payload.units || !payload.units.length) {
            host.hidden = true;
            host.textContent = '';
            return;
        }
        state.payload = payload;
        state.openUnitId = null;
        host.textContent = '';
        host.hidden = false;

        host.appendChild(buildHeader(payload));
        var banner = buildBanner(payload);
        if (banner) host.appendChild(banner);
        host.appendChild(buildToc(payload));

        var list = node('div', 'adaptive-list');
        orderedUnits().forEach(function (unit) {
            list.appendChild(buildCard(unit, payload));
        });
        host.appendChild(list);

        // Resume: highlight and scroll to the last unit read in this paper.
        if (payload.resume && payload.resume.last_unit) {
            var resumeCard = host.querySelector('[data-adaptive-unit="' + payload.resume.last_unit + '"]');
            if (resumeCard) {
                resumeCard.classList.add('is-resume');
                resumeCard.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
        }

        host.appendChild(node('p', 'adaptive-footnote',
            state.payload.language === 'en'
                ? 'Difficulty uses an Elo scale; mastery uses Bayesian Knowledge Tracing; mode selection moves from rules to LinUCB as you interact.'
                : '\u96be\u5ea6\u7528 Elo \u6807\u5b9a\uff0c\u638c\u63e1\u5ea6\u7528\u8d1d\u53f6\u65af\u77e5\u8bc6\u8ddf\u8e2a\uff08BKT\uff09\u66f4\u65b0\uff0c\u9605\u8bfb\u6a21\u5f0f\u4ece\u89c4\u5219\u7b56\u7565\u9010\u6b65\u8fc1\u79fb\u5230 LinUCB\u3002'));
    }

    window.AdaptiveReader = {
        render: render,
        state: function () { return state.payload; }
    };
})();