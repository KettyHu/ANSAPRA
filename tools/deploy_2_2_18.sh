#!/bin/sh
# ANSAPRA 2.2.18 deploy helper (background opacity slider + removed empty preview strip).
# Pulls only the changed front-end files from GitHub through gh-proxy, then reloads uWSGI.
cd /www/wwwroot/ansapra.com/ansapra || exit 1
B=https://gh-proxy.com/https://raw.githubusercontent.com
R=KettyHu/ANSAPRA/9db845b
FILES="templates/index.html
static/css/style.css
static/js/settings.js
static/js/language.js
static/lang/translations.json"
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
echo "--- verify (expect 5, 1, v=134, v=139, v=140, 0)"
grep -c 'bg-opacity-slider' static/js/settings.js
grep -c '背景图片透明度' static/lang/translations.json
grep -o 'v=134' templates/index.html
grep -o 'v=139' templates/index.html
grep -o 'v=140' templates/index.html
grep -c 'font-info' static/js/settings.js || true
tail -n 4 /www/wwwlogs/python/ansapra/uwsgi.log
echo "DONE 2.2.18 deployed"