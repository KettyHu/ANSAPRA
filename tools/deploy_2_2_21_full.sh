#!/bin/sh
# ANSAPRA combined deploy helper: brings a 2.2.19 server straight to 2.2.21
# (includes 2.2.20: adaptive persistence + question-set export + watermarks;
#  2.2.21: background opacity fix + live preview + control on top).
cd /www/wwwroot/ansapra.com/ansapra || exit 1
B=https://gh-proxy.com/https://raw.githubusercontent.com
R=KettyHu/ANSAPRA/76fff81
FILES="templates/index.html
static/css/premium.css
static/js/main.js
static/js/settings.js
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
sleep 4
echo "--- verify (expect v=149, v=152, v=136, 1, 2, 2, 2, 3, 3, 1, 1, 1)"
grep -o 'v=149' templates/index.html
grep -o 'v=152' templates/index.html
grep -o 'v=136' templates/index.html
grep -c "settings.js') }}?v=140" templates/index.html
grep -c 'bg-opacity-preview' static/css/premium.css
grep -c 'bg-opacity-preview' static/js/settings.js
grep -c 'prevVisual.custom_background_opacity' static/js/settings.js
grep -c 'restoreAdaptivePanel' static/js/main.js
grep -c 'buildWatermarkBackground' static/js/main.js
grep -c 'adaptive-export' static/js/adaptive.js
grep -c 'def quiz_bank' adaptive/engine.py
grep -c 'def _stamp_pdf_watermark' app.py
tail -n 4 /www/wwwlogs/python/ansapra/uwsgi.log
echo "DONE 2.2.21 full deployed"