#!/bin/sh
# ANSAPRA 2.2.17 deploy helper (SciPop + GitHub project guide on the intro page).
# Pulls the changed files from GitHub through gh-proxy (no long commands needed),
# then reloads uWSGI. Safe to re-run. Also carries the 2.2.15/2.2.16 fixes.
cd /www/wwwroot/ansapra.com/ansapra || exit 1
B=https://gh-proxy.com/https://raw.githubusercontent.com
R=KettyHu/ANSAPRA/b0aa581
mkdir -p static/img/pwa
mkdir -p static/js/vendor
FILES="app.py
data_manager.py
templates/index.html
static/js/main.js
static/css/premium.css
static/js/vendor/html2pdf.bundle.min.js
static/js/reading-typography.js
static/js/language.js
static/lang/translations.json
static/manifest.json
static/sw.js
static/img/pwa/icon-192.png
static/img/pwa/icon-512.png
static/img/pwa/icon-maskable-512.png
static/img/pwa/apple-touch-icon-180.png
static/img/ansapra-poster.jpg
static/img/ansapra-workflow-zh.png
static/img/ansapra-workflow-en.png"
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
sleep 2
echo "--- verify (expect 1, 2, v=146, translations.json?v=139, 906041)"
grep -c 'explore-projects' templates/index.html
grep -c '"explore-title"' static/lang/translations.json
grep -o 'v=146' templates/index.html
grep -o 'translations.json?v=139' static/js/language.js
wc -c < static/js/vendor/html2pdf.bundle.min.js
tail -n 4 /www/wwwlogs/python/ansapra/uwsgi.log
echo "DONE 2.2.17 deployed"