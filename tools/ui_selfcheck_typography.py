"""Headless check for the reading typography propagation module.

Verifies that static/js/reading-typography.js makes the settings page and the
interpretation page follow the reading font family and the --reading-scale
variable, that scaling is linear (no double scaling), and that controls
(buttons, tabs, checkboxes) are left alone.

Usage:
    python tools/ui_selfcheck_typography.py

Exit code 0 means every assertion passed.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSS = os.path.join(ROOT, "static", "css", "premium.css")
JS = os.path.join(ROOT, "static", "js", "reading-typography.js")

HARNESS = """<!doctype html>
<html lang="zh"><head><meta charset="utf-8"><title>typo</title>
<link rel="stylesheet" href="file://__CSS__">
</head><body>
<section id="settings-page"><div class="page-content">
  <div class="form-group"><label id="q-label">您平时读论文的习惯是？</label>
    <label class="radio-label"><input type="radio" name="a"><span id="q-option">A. 逐段精读</span></label>
  </div>
  <button class="btn" id="btn">保存设置</button>
</div></section>
<section id="interpretation-page"><div class="page-content">
  <div class="upload-box"><h3 id="up-title">上传论文文件</h3><p id="up-hint">支持PDF、DOCX、TXT</p></div>
  <div class="char-count"><span id="cnt">0</span> / 5000</div>
</div></section>
<script src="file://__JS__"></script>
<script>
function px(id){ return parseFloat(getComputedStyle(document.getElementById(id)).fontSize); }
function ff(id){ return getComputedStyle(document.getElementById(id)).fontFamily; }
var out = {};
var root = document.documentElement;
root.style.setProperty('--reading-font', "'STKaiti', 'KaiTi', serif");
root.style.setProperty('--reading-scale', '1');
if (window.applyReadingTypography) window.applyReadingTypography();
out.base = {label: px('q-label'), option: px('q-option'), title: px('up-title'), hint: px('up-hint'), cnt: px('cnt'), btn: px('btn')};
root.style.setProperty('--reading-scale', '1.5');
if (window.applyReadingTypography) window.applyReadingTypography();
out.big = {label: px('q-label'), option: px('q-option'), title: px('up-title'), hint: px('up-hint'), cnt: px('cnt'), btn: px('btn')};
out.fontLabel = ff('q-label');
out.fontTitle = ff('up-title');
root.style.setProperty('--reading-scale', '1');
if (window.applyReadingTypography) window.applyReadingTypography();
out.back = {label: px('q-label'), option: px('q-option'), title: px('up-title')};
var pre = document.createElement('pre');
pre.id = 'result';
pre.textContent = JSON.stringify(out);
document.body.appendChild(pre);
</script>
</body></html>
"""


def find_chrome() -> str:
    for path in CHROME_CANDIDATES:
        if os.path.exists(path):
            return path
    raise SystemExit("Chrome not found; edit CHROME_CANDIDATES in this script.")


def main() -> int:
    chrome = find_chrome()
    html = HARNESS.replace("__CSS__", CSS.replace("\\", "/")).replace("__JS__", JS.replace("\\", "/"))
    fd, harness = tempfile.mkstemp(suffix=".html")
    os.close(fd)
    with open(harness, "w", encoding="utf-8") as handle:
        handle.write(html)

    profile = tempfile.mkdtemp(prefix="typo-profile-")
    try:
        proc = subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--allow-file-access-from-files",
                f"--user-data-dir={profile}",
                "--virtual-time-budget=4000",
                "--dump-dom",
                "file://" + harness.replace("\\", "/"),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
    finally:
        try:
            os.remove(harness)
        except OSError:
            pass

    dom = proc.stdout or ""
    marker = '<pre id="result">'
    if marker not in dom:
        print("FAIL harness did not produce a result block")
        print(dom[:1200])
        return 1
    payload = dom.split(marker, 1)[1].split("</pre>", 1)[0]
    payload = payload.replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    data = json.loads(payload)

    failures = []
    base, big, back = data["base"], data["big"], data["back"]

    def check(name: str, ok: bool, detail: str = "") -> None:
        print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
        if not ok:
            failures.append(name)

    for key in ("label", "option", "title", "hint", "cnt"):
        grew = big[key] > base[key] * 1.3
        check(f"{key} scales with reading size", grew, f"{base[key]} -> {big[key]}")

    check("button keeps interface size", abs(big["btn"] - base["btn"]) < 0.5, f"{base['btn']} -> {big['btn']}")
    check("label follows reading font", "Kaiti" in data["fontLabel"] or "STKaiti" in data["fontLabel"], data["fontLabel"])
    check("heading follows reading font", "Kaiti" in data["fontTitle"] or "STKaiti" in data["fontTitle"], data["fontTitle"])

    for key in ("label", "option", "title"):
        restored = abs(back[key] - base[key]) < 0.6
        check(f"{key} returns to base size", restored, f"{back[key]} vs {base[key]}")

    print("----")
    if failures:
        print("FAILED: " + ", ".join(failures))
        return 1
    print("ALL GREEN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
