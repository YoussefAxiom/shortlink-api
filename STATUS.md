# Status

| item | status | evidence |
| --- | --- | --- |
| URL shortener API, FastAPI + SQLite | done | `app/`, documented endpoints in the README |
| Deployed | done, live | https://shortlink-api-hv4c.onrender.com (free plan, no card) |
| Tests and CI | done | `tests/`, `.github/workflows/ci.yml` |
| Container | done | `Dockerfile`, `render.yaml` |

## Mastery

| level | state | evidence |
| --- | --- | --- |
| Uploaded | done | this repository |
| Explained | done | the README argues each design decision: auth split, rate-limit keying, public vs owner views, 410 vs 404 |
| Practiced | done | built, tested end to end, deployed and serving |
| Mastered | **not claimed** | would need a multi-process deployment with the rate limiter moved to a shared store, and load numbers to justify it |
