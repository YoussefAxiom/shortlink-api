# shortlink-api

**A small URL shortener that behaves like a real service, not a tutorial.**

Create short links with an API key, redirect them, and see who clicked. Built with FastAPI and SQLite, containerised, tested end to end, and deployable on a free tier.

[![ci](https://github.com/YoussefAxiom/shortlink-api/actions/workflows/ci.yml/badge.svg)](https://github.com/YoussefAxiom/shortlink-api/actions/workflows/ci.yml)

## What it does

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/health` | – | liveness probe, returns the link count |
| `POST` | `/api/links` | API key | create a short link (custom code and expiry optional) |
| `GET` | `/api/links` | API key | the newest 20 links (owner view) |
| `GET` | `/api/links/{code}` | API key | full metadata for one link (owner view) |
| `GET` | `/api/public/links/{code}` | – | the limited public view: code, short URL, expiry |
| `DELETE` | `/api/links/{code}` | API key | remove a link and its click history |
| `GET` | `/api/links/{code}/stats` | API key | total clicks, last 14 days, top referrers |
| `GET` | `/{code}` | – | 307 redirect to the target, logging the click (no JSON, no metadata) |

Design decisions that matter in an interview:

- **Writes are authenticated, reads are not.** `X-API-Key` is compared with `secrets.compare_digest`, so a wrong key cannot be guessed by timing. A server with no key configured refuses writes with `503` instead of quietly accepting them.
- **Rate limiting keyed on the caller's identity, not on a header it controls.** An authenticated request is limited by its API key (hashed); anonymous requests fall back to the socket peer address. `X-Forwarded-For` is only read when `SHORTLINK_TRUSTED_PROXY_HOPS` says how many proxies sit in front (Render needs `1`); with the default `0` the header is ignored, so a caller cannot mint itself a fresh budget by spoofing an address. The window is `SHORTLINK_CREATES_PER_HOUR`, default **30** - the same number the deployed blueprint uses. Exceeding it returns `429` with `Retry-After`. It is in-process on purpose: one small service, one process. A multi-process deployment would move it to Redis.
- **Public and private views are separate.** `GET /api/public/links/{code}` returns three fields and nothing else: no target, no note, no creation time. Everything else - the list, full metadata, click analytics with referrers - requires the API key, because referrers and notes are the owner's business.
- **Expiring links** return `410 Gone`, not `404`, so a caller can tell "never existed" from "used to exist".
- **Validation at the edge:** only `http`/`https` URLs with a real domain, custom codes limited to `[A-Za-z0-9_-]{3,32}` and a reserved-word list (`api`, `docs`, `health`, ...) so a short link can never shadow a route.
- **SQLite in WAL mode, every query parameterised.** No ORM, no string-built SQL.
- **Errors are JSON everywhere:** `404`, `409` (code taken), `410` (expired), `422` (validation), `429` (rate limit) all return `{"detail": ...}`.

## Run it

```bash
python -m pip install -r requirements-dev.txt   # includes pytest and httpx; the image installs requirements.txt only
export SHORTLINK_API_KEY=dev-secret
python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` for the generated OpenAPI documentation. The API key is declared as a security scheme, so the **Authorize** button takes the key once and every protected call works from the page.

Docker:

```bash
docker build -t shortlink-api .
docker run -p 8000:8000 -e SHORTLINK_API_KEY=dev-secret shortlink-api
```

Free deployment: `render.yaml` is a Render blueprint (Docker runtime, free plan). Render's free instances have an ephemeral disk, so the blueprint points `SHORTLINK_DB` at `/tmp/links.db` and the data resets on redeploy or when the service wakes from sleep; attach a disk and change the path to `/data/links.db` if the links must survive. The image itself defaults to `/data/links.db` and runs as an unprivileged user (`appuser`, uid 10001) that owns only that directory.

## Live instance

Deployed on Render's free plan: **https://shortlink-api-hv4c.onrender.com/docs** — the interactive API docs. The root path serves nothing. A free instance sleeps after about 15 minutes without traffic, and the
first request afterwards can hang rather than merely be slow: measured on 31 Dec 2026, repeated
requests did not wake it and a redeploy did. `healthwatch` probes this service's `/health` every 60
seconds to keep it awake.

The block below is a real session recorded against that instance. The database lives on the free plan's ephemeral disk, so the `cf-youssef` link from that session is gone after a redeploy; recreate it with the POST call.

```
$ curl https://shortlink-api-hv4c.onrender.com/health
{"status":"ok","links":1}

$ curl -X POST https://shortlink-api-hv4c.onrender.com/api/links \
    -H 'Content-Type: application/json' -H 'X-API-Key: <key>' \
    -d '{"url":"https://codeforces.com/profile/Youssef_CS","custom_code":"cf-youssef","expires_in_days":30}'
{"code":"cf-youssef","short_url":"https://shortlink-api-hv4c.onrender.com/cf-youssef",
 "target":"https://codeforces.com/profile/Youssef_CS","expires_at":"2027-01-28T10:00:49Z"}

$ curl -sI https://shortlink-api-hv4c.onrender.com/cf-youssef | head -1
HTTP/1.1 307 Temporary Redirect

$ curl https://shortlink-api-hv4c.onrender.com/api/links/cf-youssef/stats
{"code":"cf-youssef","total_clicks":1,"clicks_by_day":[{"day":"2026-12-29","clicks":1}],
 "top_referrers":[{"source":"https://t.me/icpc_obour","clicks":1}]}
```

A free instance sleeps after about 15 minutes without traffic, and the first request afterwards can
hang rather than merely be slow; `healthwatch` probes this service's `/health` every 60 seconds to
prevent that. If it is asleep anyway, trigger a deploy.

## A real session

This is an actual run of the server on this machine, not an illustration:

```
$ curl -s http://127.0.0.1:8099/health
{"status":"ok","links":0}

$ curl -s -X POST http://127.0.0.1:8099/api/links \
    -H 'Content-Type: application/json' -H 'X-API-Key: demo-secret' \
    -d '{"url":"https://codeforces.com/problemset/problem/4/A","custom_code":"cf-4a","note":"first problem"}'
{"code":"cf-4a","short_url":"http://127.0.0.1:8099/cf-4a",
 "target":"https://codeforces.com/problemset/problem/4/A",
 "created_at":"2026-12-29T09:34:11Z","expires_at":null,"note":"first problem"}

$ curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8099/api/links \
    -H 'Content-Type: application/json' -d '{"url":"https://example.com"}'
401

$ curl -s -o /dev/null -D - -H 'Referer: https://t.me/icpc_obour' http://127.0.0.1:8099/cf-4a | head -1
HTTP/1.1 307 Temporary Redirect

$ curl -s http://127.0.0.1:8099/api/links/cf-4a/stats
{"code":"cf-4a","target":"https://codeforces.com/problemset/problem/4/A","total_clicks":1,
 "clicks_by_day":[{"day":"2026-12-29","clicks":1}],
 "top_referrers":[{"source":"https://t.me/icpc_obour","clicks":1}]}

$ curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8099/does-not-exist
404
```

## Data, retention and schema

- **One file, WAL mode.** `SHORTLINK_DB` is the only storage setting: `/data/links.db` in the image, `/tmp/links.db` on the free Render blueprint.
- **Retention.** On startup the app deletes clicks older than `SHORTLINK_RETENTION_DAYS` (default 90) and links that are both expired and older than the window. An active link is never removed for age alone.
- **Schema versioning.** `app/db.py` keeps a `schema_version` table and applies numbered steps from `MIGRATIONS`, so a deploy upgrades an existing database instead of guessing at its shape.
- **Concurrency.** The endpoints are plain `def`, not `async def`: FastAPI runs them in its threadpool, so SQLite work never blocks the event loop.

## Tests

```bash
python -m pytest tests -q      # 40 passed
```

Covered: health (including the exact link count), URL normalisation before storing, creating with a valid and an invalid key, generated codes being unique, duplicate and reserved custom codes, bad URLs, redirect plus click recording, `404` for unknown codes, `410` for expired links, delete (and delete without the key), newest-first listing, the rate limiter blocking the third create in a window, the limiter's sliding window on a fake clock, empty stats for a fresh link, the private endpoints returning `401` without the key, the public view exposing exactly three fields, deleting a link after a click (analytics disappear with it), the expiry timestamp matching the requested days, rate limiting following the API key rather than a spoofable `X-Forwarded-For`, and the hardening cases: the security headers on every response (HSTS only when the service is really on TLS), an over-long code path answered without sizing a lookup or an error message, and the stored referrer capped like the user agent. CI runs the suite on Python 3.10 and 3.12 and then boots a real uvicorn process and polls `/health`.

## Project layout

```
app/main.py       routes, error handlers, app factory
app/store.py      all SQL: links, clicks, stats
app/db.py         connection and schema
app/models.py     Pydantic request/response models and validators
app/security.py   API key dependency and sliding-window limiter
app/config.py     environment settings
tests/            40 tests: the API end to end, the filed regressions, the hardening cases
Dockerfile        python:3.12-slim image with a healthcheck
render.yaml       free Render blueprint
```

## License

MIT

---

## بالعربي

**خدمة اختصار روابط صغيرة بس شغالة بجد.**

بتعمل لينك قصير بمفتاح API، وبتوجّه الزائر للرابط الأصلي، وبتسجّل كل ضغطة مع مصدرها. مبنية بـFastAPI وSQLite، ليها Dockerfile، واختبارات كاملة، وتنفع تتنشر على خطة مجانية.

**قرارات التصميم المهمة**

- **الكتابة محمية والقراءة مفتوحة.** الطلبات اللي بتغيّر حاجة محتاجة هيدر `X-API-Key`، والمقارنة بتتعمل بـ`compare_digest` فمفيش تسريب توقيت. لو السيرفر مش متظبّط عليه مفتاح، بيرفض الكتابة بـ`503` بدل ما يقبل من أي حد.
- **حد لعدد اللينكات لكل هوية مش لكل هيدر.** الطلب المسجّل بيتحدد بمفتاح الـAPI بتاعه (مُهشّر)، والطلب المجهول بيرجع لعنوان الـsocket؛ و`X-Forwarded-For` مبيتقراش غير لما `SHORTLINK_TRUSTED_PROXY_HOPS` تحدد عدد البروكسيات (Render محتاجة `1`). النافذة متحركة، والافتراضي **٣٠ في الساعة** (`SHORTLINK_CREATES_PER_HOUR`)، ولو تعدّيت بيرجع `429` مع `Retry-After`.
- **اللينك المنتهي بيرجع `410`** مش `404`، عشان تعرف تفرّق بين "مش موجود" و"كان موجود وانتهى".
- **تحقق صارم من المدخلات:** بس `http` و`https` بدومين حقيقي، والكود المخصص حروف وأرقام و`-` و`_` من ٣ لـ٣٢ حرف، وكلمات محجوزة زي `api` و`docs` و`health` ممنوعة.
- **SQLite بوضع WAL وكل الاستعلامات parameterised** — مفيش ORM ومفيش SQL متجمّع بالنص.
- **كل الأخطاء JSON** بنفس الشكل: `{"detail": ...}`.

**التشغيل**

```bash
python -m pip install -r requirements-dev.txt   # includes pytest and httpx; the image installs requirements.txt only
export SHORTLINK_API_KEY=dev-secret
python -m uvicorn app.main:app --reload
```

وتلاقي توثيق الـAPI كامل على `/docs`.

**مثال حقيقي من تشغيل فعلي**

```
$ curl -s http://127.0.0.1:8099/health
{"status":"ok","links":0}

$ curl -s -X POST http://127.0.0.1:8099/api/links \
    -H 'Content-Type: application/json' -H 'X-API-Key: demo-secret' \
    -d '{"url":"https://codeforces.com/problemset/problem/4/A","custom_code":"cf-4a"}'
{"code":"cf-4a","short_url":"http://127.0.0.1:8099/cf-4a", ... }

$ curl -s http://127.0.0.1:8099/api/links/cf-4a/stats
{"code":"cf-4a","total_clicks":1,"clicks_by_day":[{"day":"2026-12-29","clicks":1}],
 "top_referrers":[{"source":"https://t.me/icpc_obour","clicks":1}]}
```

**الاختبارات:** ٤٠ اختبار (`python -m pytest tests -q`) — الـAPI كامل، والـregressions، وحالات الهاردننج — وCI بيشغّل السيرفر فعليًا ويتأكد من `/health`.

## License

MIT

## Interview question

**Why is the rate limit keyed on the API key or the socket peer address instead of `X-Forwarded-For`?**

Because the caller writes that header. Trusting it by default lets anyone mint a fresh budget per request by inventing an address. The socket peer address cannot be spoofed at this layer, and an authenticated caller already has a stable identity - the key - so the limit follows that. `X-Forwarded-For` is only read when `SHORTLINK_TRUSTED_PROXY_HOPS` states how many proxies sit in front, which is the one case where the header is trustworthy.

## Maintenance

This is a service, not a demo: it has a changelog, a contributing guide, an issue template, and a habit of filing what goes wrong before fixing it.

- [`CHANGELOG.md`](CHANGELOG.md) - every release, dated, with the issue it closed.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) - how to run it, what a change needs, and the rule that no number in this repository may be invented.
- [Issues](https://github.com/YoussefAxiom/shortlink-api/issues) - three defects were found by exercising the running service on 29 December 2026, filed with the exact request and response, fixed, and pinned with `tests/test_regressions.py`.

Two behaviours worth knowing before you write a client:

- **Unknown fields in a create request are rejected** with `422`, not ignored. The fields are `url`, `custom_code`, `expires_in_days` and `note`; a typo is an error.
- **`HEAD` on a short link** answers like `GET` and is not counted as a click, so a monitor can check a link without inflating its analytics.
