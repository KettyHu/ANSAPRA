#!/bin/sh
# ANSAPRA 2.2.16 deploy helper (workflow diagram scaling + client-side PDF download fallback).
# Pulls the changed files from GitHub through gh-proxy (no long commands needed),
# then reloads uWSGI. Safe to re-run.
cd /www/wwwroot/ansapra.com/ansapra || exit 1
B=https://gh-proxy.com/https://raw.githubusercontent.com
R=KettyHu/ANSAPRA/a057052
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
echo "--- verify (expect 2, 1, 1, 5, 906041, v=149, v=145)"
grep -c 'clientSidePdfDownload' static/js/main.js
grep -c 'html2pdf.bundle.min.js' static/js/main.js
grep -c '/api/export-pdf' app.py
grep -c 'min-width: 0' static/css/premium.css
wc -c < static/js/vendor/html2pdf.bundle.min.js
grep -o 'v=149' templates/index.html
grep -o 'v=145' templates/index.html
tail -n 4 /www/wwwlogs/python/ansapra/uwsgi.log
echo "DONE 2.2.16 deployed"