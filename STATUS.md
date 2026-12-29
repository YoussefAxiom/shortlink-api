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
| Practiced | yes | the exercise solutions and tests in this repository |
| Mastered | **not recorded** | needs evidence beyond the level above, and the cell stays empty without it |

## Maintenance cycle (29 December 2026)

| step | what happened | evidence |
| --- | --- | --- |
| Exercised the running service | probes against a local `uvicorn` and the deployed instance, including malformed bodies, `HEAD`, fragments, rate limits and concurrency | three defects found, none invented |
| Filed | issues #1, #2 and #3 with the exact request, the actual response and what was expected | https://github.com/YoussefAxiom/shortlink-api/issues |
| Fixed | extra fields rejected, fragment preserved, `HEAD` answered without counting a click | `app/models.py`, `app/main.py` |
| Regression tests | seven tests in `tests/test_regressions.py`, each failing before the fix | run in CI on every push |
| Release | `1.1.0` in `CHANGELOG.md` and in the app's own version | `CHANGELOG.md` |
| Ready for an outside contributor | `CONTRIBUTING.md`, an issue template, and two issues labelled `good first issue` | #2 and #3 |
