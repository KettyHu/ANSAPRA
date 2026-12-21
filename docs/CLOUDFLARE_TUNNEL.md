# Cloudflare Tunnel runbook (make ansapra.com reachable worldwide)

Why: overseas visitors get `Broken pipe` on 106.14.67.41:80/443 (blocked at the
platform/ISP level, not by nginx, iptables, the Lighthouse firewall or Cloud
Firewall). Cloudflare Tunnel turns the traffic around: the ECS opens an
*outbound* connection to Cloudflare, and visitors connect to Cloudflare's edge
instead of to the Shanghai IP.

```
overseas / China visitors -> Cloudflare edge (HTTPS) -> tunnel -> 127.0.0.1:80 (nginx on ECS) -> uWSGI
```

No new server. The ECS keeps its current nginx/uWSGI setup untouched.

## Part 1 - Put the domain on Cloudflare (dashboard, about 5 minutes)

1. Sign in at https://dash.cloudflare.com (free account is enough) ->
   **Add a domain** -> `ansapra.com` -> choose the **Free** plan.
2. Cloudflare shows two nameservers, e.g. `anna.ns.cloudflare.com` and
   `bob.ns.cloudflare.com`. Keep that tab open.
3. In the Aliyun console: **域名 (Domains)** -> domain list -> `ansapra.com` ->
   **DNS管理** -> **修改DNS服务器** -> choose "修改为阿里云DNS以外的DNS" ->
   enter the two Cloudflare nameservers -> confirm.
4. Wait until Cloudflare marks the zone as **Active** (usually 10 minutes to a
   couple of hours). Existing A/CNAME records in Aliyun DNS stop being used once
   the NS change propagates; Cloudflare scans and imports them automatically.

Rollback: change the two nameservers back to the Aliyun pair shown in the
domain console; traffic returns to the direct A record within about an hour.

## Part 2 - Create the tunnel (dashboard)

1. Open https://one.dash.cloudflare.com -> **Networks** -> **Tunnels** ->
   **Create a tunnel** -> connector **Cloudflared** -> name it `ansapra-ecs`.
2. On the "Install connector" screen pick Linux and copy **only the token**:
   the long string starting with `eyJ...`.
3. Open the tunnel -> **Public hostname** -> **Add a public hostname**:
   - Subdomain: empty, Domain: `ansapra.com`
   - Service: **HTTP**, URL: `127.0.0.1:80`
   - Save. (Optional: add `www` the same way.)
   Note: the origin serves plain HTTP on port 80 (nginx proxies to uWSGI); it
   answers with a `302 -> /login`, which is expected.

## Part 3 - Install the connector on the ECS (Baota terminal, one line at a time)

```
B=https://gh-proxy.com/https://raw.githubusercontent.com
R=KettyHu/ANSAPRA/<commit-with-tools/setup_cf_tunnel.sh>
curl -fsSL -m 60 "$B/$R/tools/setup_cf_tunnel.sh" -o /tmp/cf.sh
sh /tmp/cf.sh
```

The script downloads cloudflared 2026.12.2 to `/usr/local/bin/cloudflared`,
asks for the token, runs `cloudflared service install <token>`, enables and
starts the systemd unit, then prints `systemctl is-active` and the last log
lines. A healthy install prints `Registered tunnel connection`.

## Part 4 - Verify

- Cloudflare dashboard: tunnel status **Healthy**.
- From this PC: `curl -I https://ansapra.com/` -> `HTTP/2 302`, response
  headers include `server: cloudflare`.
- check-host.net: overseas nodes on `https://ansapra.com` now return 200/302
  instead of Broken pipe.
- China access still works (it now goes through Cloudflare's nearest edge).

## Notes and risks

- Tunnel tokens are credentials: anyone holding it can run the tunnel. Do not
  paste it into chats, commits or screenshots. Rotate it in the dashboard if it
  leaks.
- Cloudflare Free does not have mainland China PoPs, so visitors inside China
  reach the edge in Hong Kong / Singapore / Los Angeles first: a bit slower
  than the old direct route, but functional.
- Cloudflare returns 524 if the origin takes more than 100 seconds to answer.
  Long AI interpretation requests could hit this; if it happens, the fix is on
  the app side (async job + polling or streaming), not on the tunnel.
- Cloudflare proxy upload limit is 100 MB per request, well above the app's own
  PDF limit.
- Direct origin is still reachable at http://106.14.67.41 for testing.
- To remove the tunnel: `cloudflared service uninstall`, delete the tunnel in
  the dashboard and point the DNS record where it should go.