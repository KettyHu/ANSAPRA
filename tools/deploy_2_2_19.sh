#!/bin/sh
# ANSAPRA 2.2.19 deploy helper (draggable split panes in the fullscreen interpretation modal).
# Pulls only the changed front-end files from GitHub through gh-proxy, then reloads uWSGI.
cd /www/wwwroot/ansapra.com/ansapra || exit 1
B=https://gh-proxy.com/https://raw.githubusercontent.com
R=KettyHu/ANSAPRA/60d17fd
FILES="templates/index.html
static/css/premium.css
static/js/main.js"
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
echo "--- verify (expect v=147, v=150, 2, 8, 8)"
grep -c 'setupInterpretationSplitters' static/js/main.js
grep -o 'v=147' templates/index.html
grep -o 'v=150' templates/index.html
grep -c 'interp-splitter-v' static/css/premium.css
grep -c 'interp-splitter-h' static/css/premium.css
tail -n 4 /www/wwwlogs/python/ansapra/uwsgi.log
echo "DONE 2.2.19 deployed"