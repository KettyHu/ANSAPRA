#!/bin/sh
# ANSAPRA 2.2.20 deploy helper (adaptive panel persistence, question-set export, watermarks).
# Pulls only the changed files from GitHub through gh-proxy, then reloads uWSGI.
cd /www/wwwroot/ansapra.com/ansapra || exit 1
B=https://gh-proxy.com/https://raw.githubusercontent.com
R=KettyHu/ANSAPRA/657cbbc
FILES="templates/index.html
static/css/premium.css
static/js/main.js
static/js/adaptive.js
app.py
adaptive/engine.py"
fail=0
for f in $FILES; do
  if curl -fsSL -m 120 "$B/$R/$f" -o /tmp/ansapra_dl && [ -s /tmp/ansapra_dl ]; then
    cat /tmp/ansapra_dl > "$f"
    echo "ok   $f ($(wc -c < "$f") bytes)"
  else
    echo "FAIL $f"
    fail=1
  fi
done
if [ "$fail" != "0" ]; then
  echo "ABORT: some files failed; uWSGI not reloaded. Re-run: sh /tmp/d.sh"
  exit 1
fi
kill -HUP $(cat uwsgi.pid)
sleep 3
echo "--- verify (expect v=148, v=151, v=136, 3, 3, 1, 1, 1)"
grep -o 'v=148' templates/index.html
grep -o 'v=151' templates/index.html
grep -o 'v=136' templates/index.html
grep -c 'restoreAdaptivePanel' static/js/main.js
grep -c 'buildWatermarkBackground' static/js/main.js
grep -c 'adaptive-export' static/js/adaptive.js
grep -c 'def quiz_bank' adaptive/engine.py
grep -c 'def _stamp_pdf_watermark' app.py
tail -n 4 /www/wwwlogs/python/ansapra/uwsgi.log
echo "DONE 2.2.20 deployed"