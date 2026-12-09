"""Headless UI self-check for the adaptive reading panel.

Runs against a locally running ANSAPRA instance (default http://127.0.0.1:5055),
renders the panel in Chrome's headless mode and asserts the soft-quality
checklist: reading font / size / colour actually reach the prose, panel chrome
stays sans-serif, no horizontal overflow, no U+FFFD replacement characters,
and the per-mode presentation blocks (SKIM / BUILD / DEEP) appear where they
should.

Usage:
    python tools/ui_selfcheck.py [--base http://127.0.0.1:5055] [--width 1000]

Exit code 0 means every check passed.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile

import requests

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]

PAPER = (
    "Pectin esterification controls cell wall extensibility in Penium margaritaceum\n\n"
    "The plant cell wall is a dynamic structure that controls growth and defence. "
    "Previous studies have focused on cellulose, although the role of pectin remains unclear.\n\n"
    "We used confocal microscopy and immunolabelling to map homogalacturonan in the wall. "
    "Samples were prepared from 7-day-old cultures and stained with JIM5 antibody.\n\n"
    "Homogalacturonan is defined as a linear polymer of galacturonic acid. "
    "Labelling increased by 38% in the elongation zone (n = 12, p < 0.01). "
    "These results indicate that pectin esterification regulates wall extensibility.\n"
)

HARNESS = """<!doctype html>
<html lang="zh"><head><meta charset="utf-8"><title>ui selfcheck</title>
<link rel="stylesheet" href="__CSS__">
<style>html,body{margin:0;background:#faf9f5}
.page-content{max-width:820px;margin:0 auto;padding:24px 20px 40px}
:root{--reading-font:STKaiti,KaiTi,serif;--reading-size:19px;--reading-line:1.9;
--reading-track:.01em;--reading-ink:rgb(138,92,115);}</style>
</head><body>
<div class="page-content"><div class="adaptive-panel" id="adaptive-panel"></div></div>
<pre id="probe"></pre>
<script>var payload = __PAYLOAD__;</script>
<script>
  window.fetch = function (url) {
    var m = String(url).match(/\\/api\\/v2\\/unit\\/[^/]+\\/(\\w+)/);
    if (!m) return Promise.reject(new Error('stub'));
    var unit = payload.units.filter(function (u) { return u.unit_id === m[1]; })[0];
    return Promise.resolve({ ok: true, json: function () {
      return Promise.resolve({ ok: true, unit: { unit_id: unit.unit_id, text: unit.text, concepts: unit.concepts } });
    }});
  };
</script>
<script src="__JS__"></script>
<script>
  window.AdaptiveReader.render(payload);
  var cards = document.querySelectorAll('.adaptive-card');
  var plan = payload.units || [];
  var opened = 0;
  var seen = {};
  for (var i = 0; i < plan.length; i++) {
    var mode = plan[i].mode;
    if (seen[mode]) continue;
    seen[mode] = 1;
    var btn = cards[i] ? cards[i].querySelector('.adaptive-open') : null;
    if (btn) { btn.click(); opened += 1; }
  }
  if (!opened && cards.length) {
    var first = cards[0].querySelector('.adaptive-open');
    if (first) { first.click(); opened = 1; }
  }
  var modeCount = { SKIM: 0, BUILD: 0, DEEP: 0, CHECK: 0 };
  var skimLong = 0, deepNumeric = 0;
  plan.forEach(function (u) {
    if (modeCount[u.mode] !== undefined) modeCount[u.mode] += 1;
    if (u.mode === 'SKIM' && String(u.text).length > 40) skimLong += 1;
    if (u.mode === 'DEEP' && /[0-9]/.test(String(u.text))) deepNumeric += 1;
  });
  setTimeout(function () {
    var probe = {};
    var text = document.querySelector('.adaptive-text');
    var style = text ? getComputedStyle(text) : null;
    var chrome = document.querySelector('.adaptive-title, .adaptive-panel h2');
    probe.cards = cards.length;
    probe.opened = opened;
    probe.toc_items = document.querySelectorAll('.adaptive-toc-item').length;
    probe.reading_font = style ? style.fontFamily : '';
    probe.reading_size = style ? style.fontSize : '';
    probe.reading_ink = style ? style.color : '';
    probe.chrome_font = chrome ? getComputedStyle(chrome).fontFamily : '';
    probe.overflow_x = document.documentElement.scrollWidth > window.innerWidth + 1;
    probe.replacement_chars = (document.body.innerText.match(/\\uFFFD/g) || []).length;
    probe.reveal_buttons = document.querySelectorAll('.adaptive-reveal').length;
    probe.terms_blocks = document.querySelectorAll('.adaptive-terms').length;
    probe.data_chips = document.querySelectorAll('.adaptive-num').length;
    probe.modes = modeCount;
    probe.skim_long = skimLong;
    probe.deep_numeric = deepNumeric;
    probe.mode_terms = document.querySelectorAll('.adaptive-card[data-mode="BUILD"] .adaptive-terms').length;
    var box = document.querySelector('.adaptive-panel');
    probe.panel_width = box ? Math.round(box.getBoundingClientRect().width) : 0;
    document.getElementById('probe').textContent = JSON.stringify(probe);
  }, 700);
</script></body></html>"""


def find_chrome() -> str:
    for path in CHROME_CANDIDATES:
        if os.path.exists(path):
            return path
    raise SystemExit("Chrome not found; pass --chrome explicitly.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:5055")
    parser.add_argument("--width", type=int, default=1000)
    parser.add_argument("--height", type=int, default=1500)
    parser.add_argument("--chrome", default="")
    parser.add_argument("--keep", action="store_true", help="keep the temp harness files")
    args = parser.parse_args()

    project = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    css = "file:///" + os.path.join(project, "static", "css", "premium.css").replace("\\", "/")
    js = "file:///" + os.path.join(project, "static", "js", "adaptive.js").replace("\\", "/")

    session = requests.Session()
    session.post(args.base + "/api/guest", json={}, timeout=10)
    resp = session.post(
        args.base + "/api/v2/paper/prepare",
        json={"text": PAPER, "title": "ui selfcheck", "language": "zh"},
        timeout=20,
    )
    resp.raise_for_status()

    html = HARNESS.replace("__PAYLOAD__", json.dumps(resp.json(), ensure_ascii=False))
    html = html.replace("__CSS__", css).replace("__JS__", js)

    tmpdir = tempfile.mkdtemp(prefix="ansapra_uicheck_")
    page = os.path.join(tmpdir, "panel.html")
    with open(page, "w", encoding="utf-8") as fh:
        fh.write(html)
    url = "file:///" + page.replace("\\", "/")

    chrome = args.chrome or find_chrome()
    shot = os.path.join(tmpdir, "panel.png")
    cmd = [
        chrome,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--virtual-time-budget=5000",
        f"--window-size={args.width},{args.height}",
        f"--screenshot={shot}",
        "--dump-dom",
        url,
    ]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=120).stdout
    start = out.find('id="probe"')
    payload_text = ""
    if start != -1:
        head = out.find(">", start)
        tail = out.find("</pre>", head)
        payload_text = out[head + 1: tail].strip()

    if not payload_text.startswith("{"):
        print("FAIL: probe did not report (harness broken)")
        print(out[:400])
        return 1

    probe = json.loads(payload_text)
    checks = []

    def check(name, ok, detail=""):
        checks.append((name, ok, detail))

    check("panel rendered", probe["cards"] > 0, f"cards={probe['cards']}")
    check("toc rendered", probe["toc_items"] == probe["cards"], f"toc={probe['toc_items']}")
    check("units expand", probe["opened"] > 0, f"opened={probe['opened']}")
    check("reading font applied", "Kaiti" in probe["reading_font"] or "STKaiti" in probe["reading_font"], probe["reading_font"])
    check("reading size applied", probe["reading_size"] not in ("", "15.5px"), probe["reading_size"])
    check("reading colour applied", probe["reading_ink"] not in ("", "rgb(74, 85, 96)"), probe["reading_ink"])
    check("panel chrome is sans", "Kaiti" not in probe["chrome_font"], probe["chrome_font"])
    check("no horizontal overflow", probe["overflow_x"] is False, str(probe["overflow_x"]))
    check("no replacement chars", probe["replacement_chars"] == 0, str(probe["replacement_chars"]))
    check("panel width sane", 300 <= probe["panel_width"] <= args.width, str(probe["panel_width"]))

    modes = probe.get("modes", {})
    if modes.get("BUILD"):
        check("BUILD shows terms first", probe["terms_blocks"] > 0, f"terms={probe['terms_blocks']}")
    if probe.get("deep_numeric"):
        check("DEEP shows data points", probe["data_chips"] > 0, f"chips={probe['data_chips']}")
    if probe.get("skim_long"):
        check("SKIM offers reveal", probe["reveal_buttons"] > 0, f"reveal={probe['reveal_buttons']}")

    failed = [c for c in checks if not c[1]]
    print(json.dumps(probe, ensure_ascii=False, indent=2))
    print(f"screenshot: {shot}" if args.keep else "")
    for name, ok, detail in checks:
        print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    print("----")
    print("ALL GREEN" if not failed else f"{len(failed)} FAILED")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())

