# InspectWP - Nginx

**Project:** InspectWP  
**Document:** Reverse Proxy Configuration  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

Nginx is the only component reachable from the internet, and `ARCHITECTURE.md` §4.3 states the boundary it establishes: **the application trusts the edge for TLS termination and for nothing else.**

That single sentence generates most of this document. Nginx terminates TLS, bounds request size, applies coarse rate limiting, and appends to `X-Forwarded-For` — and the application then walks that header to find the real client rather than trusting the leftmost value. `../08_SECURITY/API_SECURITY.md` §12.4 notes that a misconfiguration here produces no error and no symptom until it is exploited, which makes §6 the most consequential section.

Two other properties matter. Nginx sets HSTS *in addition to* the application, because a proxy-generated `502` carries no application headers — `../08_SECURITY/HEADERS.md` §9.1. And it does not set the Content-Security-Policy, because a per-request nonce cannot be coordinated from the proxy — `../08_SECURITY/HEADERS.md` §5.9.

---

# 2. Scope

## In Scope

- Structure and organization
- TLS termination
- Upstream definitions and load balancing
- Header handling
- Trusted proxy configuration
- Request bounds
- Rate limiting at the edge
- Static asset delivery and caching
- Method restrictions
- Error pages
- Logging
- Reload procedure

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| TLS configuration detail | `HTTPS.md` |
| The complete header set and its rationale | `../08_SECURITY/HEADERS.md` |
| Application rate limiting | `../04_API/RATE_LIMITING.md` |
| Container definition | `DOCKER_COMPOSE.md` §6.1 |
| Log shipping | `LOGGING.md` |

---

# 3. Structure

```
deploy/nginx/
├── nginx.conf                  main context, http block
├── conf.d/
│   ├── 00-upstreams.conf       upstream definitions
│   ├── 01-maps.conf            trusted proxies, real IP maps
│   ├── 02-limits.conf          rate limit zones
│   ├── 10-redirect.conf        :80 → :443 for the app domain
│   ├── 20-app.conf             app.inspectwp.com
│   ├── 30-api.conf             api.inspectwp.com
│   └── 40-docs.conf            docs.inspectwp.com
└── snippets/
    ├── tls.conf                shared TLS parameters
    ├── security-headers.conf   headers Nginx owns
    ├── proxy-common.conf       shared proxy directives
    └── deny-methods.conf       TRACE, TRACK
```

## 3.1 Numbered Files Load in a Defined Order

Nginx includes `conf.d/*.conf` alphabetically. Upstreams, maps, and limit zones must be defined before the server blocks that reference them.

Numbering makes the dependency explicit rather than relying on names happening to sort correctly.

## 3.2 Snippets Prevent Divergence

Three server blocks need the same TLS parameters, the same security headers, and the same proxy directives.

Duplicating them means one is eventually updated and the others are not — and a missing header on one domain is exactly the kind of gap `../09_TESTING/SECURITY_TESTING.md` §7 asserts against, per domain.

## 3.3 Configuration Is Mounted Read-Only

`DOCKER_COMPOSE.md` §6.3. Nginx has no reason to write its own configuration, and a compromised Nginx that could would have a persistence mechanism.

---

# 4. Main Configuration

```nginx
user nginx;
worker_processes auto;
worker_rlimit_nofile 65535;
pid /var/run/nginx.pid;

events {
    worker_connections 4096;
    multi_accept on;
}

http {
    include mime.types;
    default_type application/octet-stream;

    # ── Identity suppression ──
    server_tokens off;
    more_clear_headers Server;

    # ── Performance ──
    sendfile on;
    tcp_nopush on;
    tcp_nodelay on;
    keepalive_timeout 65;
    keepalive_requests 1000;
    reset_timedout_connection on;

    # ── Request bounds ── ../08_SECURITY/API_SECURITY.md §8
    client_max_body_size 256k;
    client_body_buffer_size 128k;
    client_header_buffer_size 8k;
    large_client_header_buffers 4 16k;
    client_body_timeout 15s;
    client_header_timeout 15s;
    send_timeout 30s;

    # ── Logging ──
    log_format json escape=json '{'
        '"time":"$time_iso8601",'
        '"request_id":"$request_id",'
        '"remote_addr":"$remote_addr_prefix",'
        '"method":"$request_method",'
        '"uri":"$uri",'
        '"status":$status,'
        '"bytes_sent":$body_bytes_sent,'
        '"request_time":$request_time,'
        '"upstream_time":"$upstream_response_time",'
        '"upstream_status":"$upstream_status",'
        '"user_agent":"$http_user_agent_family",'
        '"host":"$host"'
    '}';
    access_log /dev/stdout json;
    error_log /dev/stderr warn;

    # ── Compression ──
    gzip on;
    gzip_vary on;
    gzip_comp_level 5;
    gzip_min_length 1024;
    gzip_proxied any;
    gzip_types application/json application/javascript text/css
               text/plain application/xml image/svg+xml;

    brotli on;
    brotli_comp_level 5;
    brotli_types application/json application/javascript text/css
                 text/plain application/xml image/svg+xml;

    include conf.d/*.conf;
}
```

## 4.1 `server_tokens off` Plus Explicit Header Clearing

`server_tokens off` removes the version from the `Server` header, leaving `Server: nginx`. Clearing the header removes it entirely.

`../08_SECURITY/API_SECURITY.md` §11.3: suppression is not a control on its own — a determined attacker fingerprints from behaviour — but it removes the trivial reconnaissance step and costs nothing.

More to the point, InspectWP's own scanner flags version disclosure as a finding via the `SRV-` family, and `../08_SECURITY/VERIFICATION.md` §4 makes an open finding against the platform's own domains a release blocker. So this is not optional here.

## 4.2 Body Size Is Bounded at the Edge

256 KiB, matching `../08_SECURITY/API_SECURITY.md` §8's application limit.

Nginx rejects an oversized body before the application allocates for it. The application enforces the same bound independently, because a deployment without the proxy must not become unbounded — §8.1 of that document.

## 4.3 Header Buffers Are Bounded

`large_client_header_buffers 4 16k` caps total header size at 64 KiB with individual headers at 16 KiB.

`../08_SECURITY/JWT.md` §7.6 rejects tokens over 8 KiB before parsing. This is the layer beneath: an arbitrarily large `Authorization` header never reaches the application.

## 4.4 `client_body_timeout` at 15 Seconds Defends Against Slowloris

A client that opens a connection and sends its body one byte at a time holds a worker connection.

Fifteen seconds is generous for a 256 KiB body and short enough that a slow-drip client is dropped. `reset_timedout_connection on` releases the socket immediately rather than lingering in `FIN_WAIT`.

## 4.5 The Log Format Truncates the Client IP

`$remote_addr_prefix` rather than `$remote_addr` — a map defined in §6.4.

`../08_SECURITY/AUDIT_LOGGING.md` §7 requires IP truncation to /24 and /48 in application logs, and Nginx's access log is a log. Emitting full addresses at the edge while truncating in the application would make the truncation decorative.

## 4.6 The User Agent Is Reduced to a Family

`$http_user_agent_family`, mapped in §6.4.

`../08_SECURITY/PRIVACY.md` §7.2: a full user-agent string is a fingerprinting surface. A browser family is enough for operational diagnosis.

## 4.7 Compression Excludes Nothing Sensitive Because Responses Are Not Mixed

Compressing a response containing both attacker-controlled and secret content enables BREACH-style attacks.

That does not arise here: `../08_SECURITY/JWT.md` §10 keeps no secret in a token, `../08_SECURITY/API_SECURITY.md` §10.4 keeps no secret in a response body, and CSRF tokens are not used at all — `../08_SECURITY/CSRF.md` §1. There is no secret in a compressible response to extract.

Recorded because "disable compression" is the reflexive answer, and here it would cost bandwidth for no benefit.

---

# 5. Upstreams

```nginx
# conf.d/00-upstreams.conf
upstream api_backend {
    least_conn;
    server api:8000 max_fails=3 fail_timeout=15s;
    keepalive 32;
    keepalive_requests 1000;
    keepalive_timeout 60s;
}

upstream frontend_backend {
    least_conn;
    server frontend:3000 max_fails=3 fail_timeout=15s;
    keepalive 16;
}
```

## 5.1 Compose DNS Resolves All Replicas

`api:8000` resolves to every healthy `api` replica. Nginx load-balances across them.

`ARCHITECTURE.md` §6.1's service-name discovery. No service registry is needed at this scale.

## 5.2 `least_conn` Rather Than Round-Robin

Request duration varies substantially: a health check is 3 ms, a findings listing with evidence is 300 ms.

Round-robin sends the next request to the next replica regardless of what it is already handling, so a replica that received three slow requests gets a fourth. `least_conn` routes to the replica with fewest active connections, which matters when durations differ by two orders of magnitude.

## 5.3 `keepalive` Reuses Upstream Connections

Without it, Nginx opens a new TCP connection per proxied request. At the request rates in `../09_TESTING/LOAD_TESTING.md` §6.1 that is measurable overhead and unnecessary socket churn.

Thirty-two idle connections to the API pool, sixteen to the frontend.

## 5.4 `max_fails` Routes Around an Unhealthy Replica

Three failures within fifteen seconds marks a replica unavailable for fifteen seconds.

This complements the container health check in `DOCKER.md` §10.3 rather than duplicating it. The health check decides whether to *restart*; `max_fails` decides where to *route* right now, and it reacts in seconds rather than in a health-check interval.

## 5.5 A Failing Health Check Removes the Replica From Compose DNS

`DOCKER_COMPOSE.md` §6.1's `depends_on` conditions plus the health check mean an unhealthy container is not returned by service DNS.

So `ARCHITECTURE.md` §10.2's rolling restart is non-disruptive: the replacement replica does not receive traffic until healthy, and the old one stops receiving it before it stops.

---

# 6. Trusted Proxies and Real IP

The most consequential configuration in this document.

## 6.1 The Problem

```
Attacker sends:   X-Forwarded-For: 203.0.113.9
Nginx appends:    X-Forwarded-For: 203.0.113.9, 198.51.100.4
```

Taking the leftmost value yields `203.0.113.9` — a value the attacker chose. Rotating it per request defeats every per-IP control at once: login throttling, general rate limiting, and abuse detection.

`../08_SECURITY/API_SECURITY.md` §12.2 states it; `../09_TESTING/API_TESTING.md` §10.2 asserts a spoofed header does not change the rate-limit bucket.

## 6.2 Nginx Appends; It Does Not Replace

```nginx
# snippets/proxy-common.conf
proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_set_header X-Forwarded-Host  $host;
proxy_set_header X-Real-IP         $remote_addr;
proxy_set_header Host              $host;
proxy_set_header X-Request-ID      $request_id;
```

`$proxy_add_x_forwarded_for` appends `$remote_addr` to any existing value. The application then walks the chain.

## 6.3 `X-Real-IP` Is Nginx's Own Observation

`$remote_addr` is the address of the TCP peer — the address Nginx actually observed, which cannot be forged by a header.

The application uses the trusted-proxy walk over `X-Forwarded-For` as its primary mechanism, and `X-Real-IP` is available as corroboration. Both must agree; `../09_TESTING/API_TESTING.md` §10.2's synthetic-chain assertion is what verifies the walk.

## 6.4 Log Maps

```nginx
# conf.d/01-maps.conf

# Truncate IPv4 to /24 and IPv6 to /48 for logging
map $remote_addr $remote_addr_prefix {
    ~^(?<a>\d+\.\d+\.\d+)\.\d+$              "$a.0/24";
    ~^(?<b>[0-9a-fA-F]+:[0-9a-fA-F]+:[0-9a-fA-F]+):  "$b::/48";
    default                                   "unknown";
}

# Reduce the user agent to a family
map $http_user_agent $http_user_agent_family {
    ~*chrome    "Chrome";
    ~*firefox   "Firefox";
    ~*safari    "Safari";
    ~*edg       "Edge";
    ~*bot       "Bot";
    default     "Other";
}
```

## 6.5 Rate Limiting Uses the Full Address

```nginx
# conf.d/02-limits.conf
limit_req_zone $binary_remote_addr zone=general:16m rate=120r/m;
limit_req_zone $binary_remote_addr zone=auth:8m     rate=20r/m;
limit_conn_zone $binary_remote_addr zone=perip:8m;
```

`$binary_remote_addr` — Nginx's own observation, full precision.

`../08_SECURITY/AUDIT_LOGGING.md` §7.4: rate limiting needs full precision because a /24 bucket would group unrelated users behind one operator and produce false denials. Truncation applies to *retention*, not to *function*, and these zones are in-memory with no persistence.

## 6.6 A Misconfiguration Here Is Silent

The reason `PRODUCTION_CHECKLIST.md` §5 verifies it explicitly and `../09_TESTING/API_TESTING.md` §10.2 asserts it.

If the application's `TRUSTED_PROXIES` and Nginx's forwarding disagree, either every user shares one bucket keyed by Nginx's address — immediate false positives — or attacker-supplied values are trusted. Neither raises an error.

`ENVIRONMENT_VARIABLES.md` §8.6 makes an empty `TRUSTED_PROXIES` a startup failure for the same reason.

---

# 7. Server Blocks

## 7.1 Redirect and ACME

```nginx
# conf.d/10-redirect.conf
server {
    listen 80;
    listen [::]:80;
    server_name app.inspectwp.com docs.inspectwp.com inspectwp.com;

    # ACME HTTP-01 challenge — must stay on :80
    location /.well-known/acme-challenge/ {
        root /var/www/acme;
        default_type "text/plain";
    }

    location / {
        return 301 https://$host$request_uri;
    }
}

# The API domain REJECTS cleartext rather than redirecting — §7.2
server {
    listen 80;
    listen [::]:80;
    server_name api.inspectwp.com;

    location /.well-known/acme-challenge/ {
        root /var/www/acme;
    }

    location / {
        return 426;
    }
}
```

## 7.2 The API Domain Returns `426`, Not a Redirect

`../08_SECURITY/API_SECURITY.md` §4.2's reasoning, and it is the least intuitive line in this file.

A redirect is helpful for a browser and harmful for an API client: by the time the redirect is issued, the client has already transmitted its `Authorization` header in cleartext. Redirecting makes the leak succeed and then papers over it.

Rejecting means a misconfigured client fails loudly at development time, which is when the mistake should be found.

## 7.3 The Application Domain

```nginx
# conf.d/20-app.conf
server {
    listen 443 ssl;
    listen [::]:443 ssl;
    http2 on;
    server_name app.inspectwp.com;

    include snippets/tls.conf;
    include snippets/security-headers.conf;
    include snippets/deny-methods.conf;

    limit_req  zone=general burst=40 nodelay;
    limit_conn perip 24;

    # Next.js immutable build output
    location /_next/static/ {
        proxy_pass http://frontend_backend;
        include snippets/proxy-common.conf;
        proxy_cache static_cache;
        proxy_cache_valid 200 30d;
        add_header Cache-Control "public, max-age=31536000, immutable" always;
        add_header X-Content-Type-Options "nosniff" always;
    }

    location /_next/image {
        proxy_pass http://frontend_backend;
        include snippets/proxy-common.conf;
        proxy_cache static_cache;
        proxy_cache_valid 200 7d;
        add_header Cache-Control "public, max-age=604800" always;
    }

    location / {
        proxy_pass http://frontend_backend;
        include snippets/proxy-common.conf;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_read_timeout 30s;
    }
}
```

## 7.4 `/_next/static/` Is Cached for a Year

Next.js content-hashes these filenames, so a changed file has a changed name.

`../05_FRONTEND/PERFORMANCE.md` §6 relies on it. `immutable` tells the browser never to revalidate, which removes a conditional request per asset per visit.

## 7.5 The Image Optimizer Is Proxied, Not Cached Aggressively

Seven days rather than a year, because `/_next/image` output depends on query parameters rather than on a content hash.

`../05_FRONTEND/PERFORMANCE.md` §8.2 restricts the optimizer to our own origin — `../08_SECURITY/HEADERS.md` §5.5 notes that an unrestricted optimizer is an SSRF surface, since it fetches arbitrary URLs. The host allowlist lives in `next.config.ts`; Nginx does not attempt to enforce it.

## 7.6 The API Domain

```nginx
# conf.d/30-api.conf
server {
    listen 443 ssl;
    listen [::]:443 ssl;
    http2 on;
    server_name api.inspectwp.com;

    include snippets/tls.conf;
    include snippets/security-headers.conf;
    include snippets/deny-methods.conf;

    limit_req  zone=general burst=60 nodelay;
    limit_conn perip 32;

    # Authentication endpoints get a tighter zone — §7.7
    location /api/v1/auth/ {
        limit_req zone=auth burst=8 nodelay;
        proxy_pass http://api_backend;
        include snippets/proxy-common.conf;
        proxy_read_timeout 30s;
    }

    # Report downloads may be large and slow
    location ~ ^/api/v1/reports/[^/]+/download$ {
        proxy_pass http://api_backend;
        include snippets/proxy-common.conf;
        proxy_read_timeout 120s;
        proxy_buffering off;
        proxy_request_buffering off;
    }

    location / {
        proxy_pass http://api_backend;
        include snippets/proxy-common.conf;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_read_timeout 60s;
    }

    # No caching of API responses at the edge — §7.9
    proxy_cache off;
}
```

## 7.7 Authentication Gets a Tighter Edge Limit

Twenty requests per minute against the general 120.

This is coarse and it precedes the application's three-counter scheme in `../04_API/RATE_LIMITING.md` §6.1. The value is that it applies when the application's limiter has failed open during a Redis outage — `../08_SECURITY/RATE_LIMITING.md` §9.2 notes edge protection is what remains, and this is that protection.

## 7.8 Report Downloads Disable Buffering

`proxy_buffering off` streams the response rather than buffering it to disk.

A PDF report can be several megabytes. Buffering would write it to Nginx's temporary directory — which is a `tmpfs` with `noexec` per `DOCKER_COMPOSE.md` §5.1 and is size-limited, so a concurrent burst of large downloads would fill it.

Streaming also means the client receives bytes immediately rather than after the full response is received.

## 7.9 API Responses Are Never Cached at the Edge

`proxy_cache off` on the API server block.

`../08_SECURITY/HEADERS.md` §6.3 sets `Cache-Control: no-store` on authenticated responses, and `../08_SECURITY/AUTHORIZATION.md` §12 states the rule: nothing authorized for one caller is retained where another could reach it.

Nginx respects `no-store`, so `proxy_cache off` is redundant — and it is set explicitly because a future caching change made for performance would otherwise silently apply to authenticated responses.

## 7.10 Method Restrictions

```nginx
# snippets/deny-methods.conf
if ($request_method ~ ^(TRACE|TRACK)$) {
    return 405;
}
```

`../08_SECURITY/API_SECURITY.md` §6.3. Both echo the request including headers, and `TRACE` has been used to read an `Authorization` header from a context that could send but not read a request.

Rejected at the edge, before the application sees them.

---

# 8. Security Headers

```nginx
# snippets/security-headers.conf
add_header Strict-Transport-Security
           "max-age=63072000; includeSubDomains; preload" always;
add_header X-Content-Type-Options    "nosniff" always;
add_header X-Frame-Options           "DENY" always;
add_header Referrer-Policy           "strict-origin-when-cross-origin" always;
add_header X-DNS-Prefetch-Control    "off" always;
```

## 8.1 `always` Is Load-Bearing

Without it, `add_header` applies only to `200`, `204`, `301`, `302`, `303`, `304`, `307`, and `308`.

`../08_SECURITY/HEADERS.md` §9.1: when the application returns `502`, Nginx generates the response and application headers are absent. A browser that learns the HSTS policy only from successful responses has a gap during an outage — and `../09_TESTING/SECURITY_TESTING.md` §9.3 asserts HSTS on a proxy-generated `502` specifically.

`always` is what makes that assertion pass.

## 8.2 Nginx Sets HSTS in Addition to the Application

Both layers, deliberately. `../08_SECURITY/HEADERS.md` §9.1's principle: headers that must never be missing are set at the layer that always responds.

## 8.3 Nginx Does Not Set the Content-Security-Policy

The application does, in `next.config.ts` and middleware.

`../08_SECURITY/HEADERS.md` §5.9: the CSP requires a per-request nonce coordinated with the rendered markup, and Nginx cannot generate a value the application will embed in its script tags. A reused nonce is equivalent to `'unsafe-inline'` for anyone who has seen it once.

The API's CSP — `default-src 'none'` — is also set by the application, so both surfaces have one owner.

## 8.4 `add_header` Replaces Rather Than Merges

If a `location` block adds any header, it discards inherited `add_header` directives from the parent context.

That is why §7.3's `/_next/static/` location repeats `X-Content-Type-Options` — omitting it would silently drop `nosniff` on every static asset, which `../08_SECURITY/API_SECURITY.md` §7.4 identifies as a stored-XSS vector wherever a response contains scanned-site content.

This is the most common Nginx security misconfiguration and it produces no error.

---

# 9. Edge Rate Limiting

## 9.1 Zones

| Zone | Key | Rate | Burst |
|------|-----|-----:|------:|
| `general` | Client IP | 120/min | 40–60 |
| `auth` | Client IP | 20/min | 8 |
| `perip` | Client IP | — | 24–32 connections |

## 9.2 The Edge Limit Is Coarse and Deliberately So

`../04_API/RATE_LIMITING.md` implements the real scheme: cost-weighted buckets, per-user identity, three authentication counters, and per-domain ceilings.

The edge cannot do any of that — it has no notion of a user, a cost, or a target domain. What it can do is absorb volumetric abuse before it reaches the application, and hold when the application's limiter has failed open.

## 9.3 Edge Limits Must Not Deny Legitimate Traffic

The general zone is set well above expected per-user rates.

`../09_TESTING/LOAD_TESTING.md` §6.1's expected mix produces far fewer than 120 requests per minute from one client. A tight edge limit would produce denials that the application's more precise limiter would not have imposed — and those denials would be attributed to InspectWP being broken rather than to a limit being applied.

## 9.4 `nodelay` Rather Than Queueing

`limit_req` without `nodelay` delays excess requests to smooth them to the configured rate. With `nodelay`, burst requests are served immediately and the excess is rejected.

Queueing a request holds a connection and increases latency invisibly. Rejecting with `503` is a signal the client can act on — and `../04_API/RATE_LIMITING.md` §9's `429` with `Retry-After` from the application is the informative version, which the client reaches when it stays within the edge limit.

## 9.5 `limit_conn` Bounds Concurrent Connections Per IP

Separate from request rate. A client opening two hundred concurrent connections consumes worker connections regardless of how few requests it sends.

Twenty-four for the application domain — enough for a browser's parallel asset fetches with headroom — and thirty-two for the API.

---

# 10. Static Assets and Caching

## 10.1 Cache Definition

```nginx
proxy_cache_path /var/cache/nginx/static
                 levels=1:2
                 keys_zone=static_cache:32m
                 max_size=2g
                 inactive=7d
                 use_temp_path=off;
```

## 10.2 Only Static Assets Are Cached

| Cached | Not Cached |
|--------|-----------|
| `/_next/static/*` | Any API response |
| `/_next/image` output | Any authenticated response |
| `/favicon.ico`, `/robots.txt` | Server-rendered pages |
| Fonts | Report downloads |

## 10.3 Server-Rendered Pages Are Not Cached

`../05_FRONTEND/ROUTING.md` renders authenticated pages per request, and those responses depend on the session.

Caching them at the edge would serve one user's rendered page to another — a cross-tenant disclosure through a performance optimization. `../08_SECURITY/AUTHORIZATION.md` §12's HTTP-caching rule.

## 10.4 Report Downloads Are Never Cached

`../07_REPORTS/STORAGE.md` §9 routes every download through the API for per-request authorization, and `../08_SECURITY/AUTHORIZATION.md` §10.1 explains why: an edge cache holding a report would serve it without the API's ownership check.

`proxy_cache off` on the API block covers it, and the download location disables buffering anyway.

## 10.5 `use_temp_path=off` Avoids a Copy

Without it, Nginx writes a cached response to a temporary path and then moves it, which may cross filesystems.

Given the cache lives on a container volume, that copy is wasted I/O.

## 10.6 Fonts Are Served From Our Origin

`../05_FRONTEND/PERFORMANCE.md` §7 self-hosts fonts, and `../08_SECURITY/PRIVACY.md` §7.4 notes the privacy consequence: no font CDN sees a request for every page view.

`../08_SECURITY/HEADERS.md` §5.2's `font-src 'self'` enforces it at the browser.

---

# 11. Error Pages

```nginx
error_page 404 /errors/404.html;
error_page 500 502 503 504 /errors/50x.html;

location ^~ /errors/ {
    internal;
    root /usr/share/nginx/html;
    include snippets/security-headers.conf;
}
```

## 11.1 Error Pages Are Static and Self-Contained

No server-side includes, no upstream call, no external resources.

An error page that depends on the application is an error page that fails when the application is down — which is precisely when it is needed.

## 11.2 Error Pages Carry the Security Headers

Repeated because §8.4's replacement behaviour applies: without the include, the `/errors/` location would lose every inherited header.

An HSTS-less `502` is exactly the gap `../09_TESTING/SECURITY_TESTING.md` §9.3 asserts against.

## 11.3 API Errors Are Not HTML

The API server block does not set `error_page` for `5xx`. Nginx returns its default response body.

`../08_SECURITY/API_SECURITY.md` §10.2's fixed `500` body comes from the application. When the application is unreachable, Nginx's own `502` is returned — and an HTML page would be wrong for a JSON client.

A future improvement would return a JSON body matching the error envelope; for now, the status code is the contract and the `Content-Type` is honest.

## 11.4 Error Pages Disclose Nothing

No version, no hostname, no upstream address, no request detail.

`../08_SECURITY/API_SECURITY.md` §10.2's discipline applied at the proxy layer.

---

# 12. Reload

## 12.1 Configuration Changes Reload Without Downtime

```
Update the configuration file
      │
      ▼
nginx -t                              ── fail ──► reload aborted
      │
      ▼
nginx -s reload
      │
      ▼
New worker processes start with the new configuration
Old workers finish in-flight requests, then exit
      │
      ▼
No dropped connections
```

## 12.2 `nginx -t` Runs Before Every Reload

A reload with invalid configuration is rejected and the old configuration continues — Nginx does not partially apply a broken file.

Testing first means the failure is reported by the deployment tool rather than discovered by an operator wondering why a change had no effect.

## 12.3 A Certificate Renewal Requires a Reload

`HTTPS.md` §5. Nginx reads certificates at startup, so a renewed certificate is not used until a reload.

`../08_SECURITY/ENCRYPTION.md` §9.2 monitors certificate expiry **independently of the renewal job**, for exactly this reason: a renewal that succeeded while Nginx never reloaded produces an expired certificate served from a valid file on disk. Monitoring the served certificate rather than the file catches it.

## 12.4 The Health Check Validates Configuration

`DOCKER_COMPOSE.md` §6.1 uses `nginx -t` as the health check.

It confirms the configuration parses. It does not confirm upstreams are reachable — that is `max_fails` in §5.4 and the upstream containers' own health checks.

---

# 13. Rules

| Rule |
|------|
| Nginx terminates TLS and is trusted for nothing else |
| Configuration files are numbered to enforce load order |
| Shared behaviour lives in snippets, never duplicated |
| Configuration is mounted read-only |
| `server_tokens off` plus explicit `Server` header clearing |
| Body, header, and buffer sizes are bounded at the edge |
| Body and header timeouts defend against slow-drip clients |
| Access logs truncate the client IP and reduce the user agent |
| Nginx **appends** to `X-Forwarded-For`; it never replaces it |
| Rate limit zones key on Nginx's own observed address at full precision |
| `least_conn` load balancing, with upstream keepalive |
| The API domain returns `426` for cleartext, never a redirect |
| `TRACE` and `TRACK` are rejected at the edge |
| Every `add_header` uses `always` |
| A `location` that adds any header re-includes the full security header set |
| Nginx sets HSTS in addition to the application |
| Nginx does **not** set the Content-Security-Policy |
| API responses are never cached at the edge |
| Server-rendered pages are never cached |
| Report downloads stream without buffering and are never cached |
| Authentication endpoints get a tighter edge limit |
| Edge limits are coarse and set above legitimate per-user rates |
| `nodelay` rather than request queueing |
| `limit_conn` bounds concurrent connections per IP |
| Error pages are static, self-contained, and carry the security headers |
| `nginx -t` precedes every reload |
| A certificate renewal requires a reload, and the served certificate is monitored |

---

# 14. Summary

Nginx establishes exactly one thing the application trusts: that TLS was terminated. Everything else — identity, rate-limit attribution, header integrity — is re-established by the application, and the configuration here is written to make that separation work rather than to blur it.

The most consequential detail is that Nginx **appends** to `X-Forwarded-For` while the application walks the chain to find the leftmost untrusted entry. Taking the leftmost value unconditionally would hand every client the ability to choose its own rate-limit identity, and rotating it would defeat login throttling, general limiting, and abuse detection simultaneously. A mismatch between Nginx's forwarding and the application's trusted-proxy set produces no error and no symptom — either every user shares one bucket or attacker-supplied values are trusted — which is why it is asserted against a synthetic chain rather than assumed.

Two header details are easy to get wrong and produce no error either. `add_header` without `always` applies only to successful status codes, so a proxy-generated `502` would carry no HSTS — leaving a browser that only ever saw an outage without the policy. And `add_header` in a `location` block **replaces** rather than merges inherited headers, which means the static-asset location must repeat `nosniff` or every asset silently loses it. Both are asserted by test because neither announces itself.

Three choices are deliberately unhelpful and correct anyway. The API domain returns `426` for cleartext rather than redirecting, because a redirect arrives after the client has already sent its `Authorization` header in the clear — the redirect makes the leak succeed and then hides it. API responses are never cached at the edge, and `proxy_cache off` is set explicitly even though `no-store` already covers it, so a future performance change cannot silently apply caching to authenticated responses. And report downloads stream without buffering, because buffering a multi-megabyte PDF writes it to a size-limited `tmpfs` that a concurrent burst would fill.

The edge rate limits are coarse by design and set above legitimate per-user rates. They cannot know a user, a request cost, or a target domain — the application's limiter does all of that. Their value is volumetric absorption and, more importantly, holding when the application's limiter has failed open during a Redis outage, which is the one moment the platform has no other protection at layer 2.

Finally, Nginx does not set the Content-Security-Policy, and that is not an omission. A per-request nonce must be coordinated with the markup that carries it, which a proxy cannot do — and a reused nonce is equivalent to `'unsafe-inline'` for anyone who has seen it once.

---

# 15. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `DOCKER_COMPOSE.md`
- `HTTPS.md`
- `LOGGING.md`
- `MONITORING.md`
- `PRODUCTION_CHECKLIST.md`
- `../04_API/RATE_LIMITING.md`
- `../05_FRONTEND/ROUTING.md`
- `../05_FRONTEND/PERFORMANCE.md`
- `../07_REPORTS/STORAGE.md`
- `../08_SECURITY/API_SECURITY.md`
- `../08_SECURITY/HEADERS.md`
- `../08_SECURITY/AUTHORIZATION.md`
- `../08_SECURITY/RATE_LIMITING.md`
- `../08_SECURITY/JWT.md`
- `../08_SECURITY/CSRF.md`
- `../08_SECURITY/ENCRYPTION.md`
- `../08_SECURITY/AUDIT_LOGGING.md`
- `../08_SECURITY/PRIVACY.md`
- `../08_SECURITY/VERIFICATION.md`
- `../09_TESTING/API_TESTING.md`
- `../09_TESTING/SECURITY_TESTING.md`
- `../09_TESTING/LOAD_TESTING.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Nginx specification |
