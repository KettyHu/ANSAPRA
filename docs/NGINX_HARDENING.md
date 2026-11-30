# Nginx hardening for ANSAPRA

The access log is dominated by scanners asking for `/.env`, `/.git/HEAD`, `wp-admin`, `xmlrpc.php` and random PHP webshell names. Those requests are **not** evidence of a leak: what matters is the status code they get. On 2026-11-30, every one of those paths answered `404` (the 207-byte Flask 404 page) and `/backup.zip` answered `403`, so nothing was served.

This document is about making the site quieter and keeping that answer at `404` even after future deploys.

## 1. First: verify nothing was ever served

In the panel's log viewer, search the access log for each sensitive path and look at the status code on the **same line**:

```
/.env
/.git
/users.json
/backup
.sql
```

Any line with `200` next to those paths is a real leak. `400`, `403`, `404`, `301` are just probes being rejected. If you find a `200`, treat it as urgent: rotate the exposed file's contents (for `.env`, the DeepSeek key) instead of just deleting the file.

## 2. Keep the web root clean

- `.env` belongs in the site root but must never be readable from a URL. A Flask app answers it with 404 because the route does not exist — that is the current state.
- **Never place `.git` in the web root.** A `git clone` in the deploy directory means `/.git/HEAD` becomes a real file to the web server. Deploy by archive/copy, or keep the repository one level above the served directory.
- Delete editor backups (`*.swp`, `*~`), database dumps (`*.sql`), archives (`*.zip`, `*.tar.gz`) and old configs (`config.py.bak`) from the site directory after any migration.
- `users.json`, `data/` and `uploads/` must stay outside the served path or be protected by a rule (see below).

## 3. Nginx rules (BT panel → Website → Settings → Configuration)

Insert these inside the site's `server { }` block, before the `location /` that proxies to Flask:

```nginx
# Hidden files and version-control leftovers: pretend they do not exist
location ~ /\.(env|git|svn|hg|htaccess|htpasswd|DS_Store) {
    return 404;
    access_log off;
}

# Backup / dump / editor leftovers
location ~* \.(sql|bak|old|swp|tar|tar\.gz|tgz|7z|rar)$ {
    return 404;
    access_log off;
}

# Do not list directories
autoindex off;
```

Notes:

- Return `404`, not `403`. A `403` confirms "something is here but you may not read it", which invites more probing; a `404` looks like every other miss.
- `access_log off;` on those locations keeps the log readable — scanners stop filling it.
- If the site legitimately serves `.zip` downloads, drop the second block or narrow it to the specific backup names. ANSAPRA serves documents through `/api/files/<uuid>` with no such extension, so the blanket rule is safe here.
- Reload nginx after saving (`nginx -t && nginx -s reload`, or the panel's reload button). A broken config there takes the whole site down, so always run the syntax test first.

## 4. Reduce the noise further

- `/robots.txt` now returns `Disallow: /api/` and `Disallow: /uploads/` (shipped in `app.py` 1.1.1). Polite crawlers obey it; scanners ignore it.
- BT panel's **Nginx firewall** (or `fail2ban`) can ban an IP after N `404`s on PHP paths. That is the only measure that actually reduces traffic rather than just quieting the log.
- If scanning volume ever gets expensive, put the domain behind Cloudflare's free tier: the origin then only sees Cloudflare IPs, and the scanner IPs never reach your server.

## 5. What not to worry about

Search engines do not index `404`s. A fake `Googlebot` user agent hitting `/.env` and getting 404 cannot "collect" anything — there is no content in the response. Public IPv4 addresses receive this traffic continuously regardless of what is hosted on them; it is background radiation, not a sign that someone targeted ANSAPRA specifically.
