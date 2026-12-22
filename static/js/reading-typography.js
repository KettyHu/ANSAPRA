/* ANSAPRA - reading typography propagation (v1).
 *
 * The reading settings only ever wrote CSS variables (--reading-scale,
 * --reading-font) that the prose rules consumed. Text that is generated later
 * by JavaScript (the questionnaire on the settings page, the upload box and the
 * result panels on the interpretation page) never picked those variables up,
 * because every one of those nodes carries its own hard coded px size.
 *
 * This module snapshots each node's base font size once, at scale 1, and then
 * only ever writes base * scale. That keeps it from stacking on top of the
 * calc(...) rules in premium.css, and a MutationObserver re-runs it whenever
 * the app injects new nodes.
 */
(function () {
    'use strict';

    var EXCLUDE = [
        'button', '.btn', '.settings-tab', '.spinner', '.fa', 'svg', 'img',
        'video', 'iframe', 'script', 'style',
        'input[type="checkbox"]', 'input[type="radio"]', 'input[type="button"]',
        'input[type="submit"]', 'input[type="file"]',
        // 2.2.22：字体库样张卡片要展示每个字体「本来的样子」，
        // 不能跟着阅读字号/阅读字族一起变，否则所有卡片长得一样。
        '.font-option', '.font-preview', '.font-sample', '.font-name', '.font-description'
    ].join(', ');

    var PAGE_SELECTOR = '#settings-page, #interpretation-page, #fullscreen-interpretation-modal';

    function collectTargets() {
        var pages = document.querySelectorAll(PAGE_SELECTOR);
        var targets = [];
        Array.prototype.forEach.call(pages, function (page) {
            Array.prototype.forEach.call(page.querySelectorAll('*'), function (el) {
                if (el.closest(EXCLUDE)) return;
                targets.push(el);
            });
        });
        return targets;
    }

    function applyReadingTypography() {
        var targets = collectTargets();
        if (!targets.length) return;

        var root = document.documentElement;
        var rootStyle = window.getComputedStyle(root);
        var scale = parseFloat(rootStyle.getPropertyValue('--reading-scale')) || 1;
        var fontStack = (rootStyle.getPropertyValue('--reading-font') || '').trim();

        // Base sizes must be sampled while the scale variable is neutral.
        var needSnapshot = targets.some(function (el) {
            return !el.dataset.rfs;
        });
        if (needSnapshot) {
            var previous = root.style.getPropertyValue('--reading-scale');
            root.style.setProperty('--reading-scale', '1');
            void root.offsetWidth; // force reflow so the reads below are un-scaled
            targets.forEach(function (el) {
                if (el.dataset.rfs) return;
                var px = parseFloat(window.getComputedStyle(el).fontSize);
                if (px > 0) el.dataset.rfs = px.toFixed(2);
            });
            if (previous) root.style.setProperty('--reading-scale', previous);
            else root.style.removeProperty('--reading-scale');
        }

        targets.forEach(function (el) {
            var base = parseFloat(el.dataset.rfs || '');
            if (base > 0) el.style.fontSize = (base * scale).toFixed(2) + 'px';
            if (fontStack) el.style.fontFamily = fontStack;
        });
    }

    function initReadingTypographyObserver() {
        var pages = document.querySelectorAll(PAGE_SELECTOR);
        if (!pages.length) return;
        if (!window.__readingTypoObserved) window.__readingTypoObserved = [];
        var timer = null;
        function schedule() {
            clearTimeout(timer);
            timer = setTimeout(applyReadingTypography, 120);
        }
        if (!window.__readingTypoObserver) {
            window.__readingTypoObserver = new MutationObserver(schedule);
        }
        var observer = window.__readingTypoObserver;
        var seen = window.__readingTypoObserved;
        Array.prototype.forEach.call(pages, function (page) {
            if (seen.indexOf(page) !== -1) return; // 已观察过，避免重复绑定
            seen.push(page);
            observer.observe(page, { childList: true, subtree: true });
        });
    }

    window.applyReadingTypography = applyReadingTypography;
    window.initReadingTypographyObserver = initReadingTypographyObserver;

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initReadingTypographyObserver);
    } else {
        initReadingTypographyObserver();
    }
})();
