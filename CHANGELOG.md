# Changelog

Every release is a real commit range in this repository, dated the day it was pushed. Versions follow semantic versioning; the date is the local date of the release commit.

## 1.2.0 - 2026-12-30

### Added

- **Optional CORS for browser clients** ([#5](https://github.com/YoussefAxiom/shortlink-api/issues/5)). `SHORTLINK_CORS_ORIGINS` takes a comma-separated list of explicit origins (for example `https://app.example,http://localhost:5173`); `*` is rejected because the API authenticates with an API key. When the list is set, `CORSMiddleware` answers preflight requests for `GET`, `HEAD`, `POST` and `DELETE` and allows the `X-API-Key` and `Content-Type` headers; an origin outside the list gets no `Access-Control-Allow-Origin` header. When the setting is unset, no CORS headers are added, as before. Regression tests for the issue live in `tests/test_regressions.py`.

## 1.1.1 - 2026-12-29

### Fixed

- **`HEAD /health` answered `404`** once `HEAD` was allowed on the redirect route: the catch-all `/{code}` route started matching the liveness endpoint, so a monitor checking with `HEAD` saw a dead service. `/health` now answers both methods, and `test_head_on_health_still_answers_200` pins it. Found by re-reading the deployed instance after the deploy, not by the test suite, which is the point of checking the live thing.

## 1.1.0 - 2026-12-29

Three defects found by exercising the running service, filed as issues, fixed, and pinned with regression tests in `tests/test_regressions.py`.

### Fixed

- **Unknown fields are rejected instead of silently dropped** ([#1](https://github.com/YoussefAxiom/shortlink-api/issues/1)). A create request carrying `code` or `expires_at` instead of `custom_code` and `expires_in_days` used to answer `201` with a random, permanent link. It now answers `422` naming the field. This is a behaviour change: a caller that was sending extra fields was getting a wrong link, not a working one, so the old behaviour was never safe to rely on - which is why this is a minor release rather than a major one.
- **The URL fragment is preserved** ([#2](https://github.com/YoussefAxiom/shortlink-api/issues/2)). `https://example.com/p?x=1#frag` used to be stored as `https://example.com/p?x=1`, landing the visitor at the top of the page instead of the section. The fragment now survives normalisation and reaches the `Location` header.
- **`HEAD` on a short link answers like `GET`** ([#3](https://github.com/YoussefAxiom/shortlink-api/issues/3)). The redirect route answered `405 Method Not Allowed` to `HEAD` when the app was served directly, which breaks link checkers and uptime monitors. It now returns `307` with the same `Location`, and a `HEAD` is deliberately **not** counted as a click.

### Added

- `tests/test_regressions.py`: seven tests, one per defect and one per boundary (a known field still accepted, a percent-encoded fragment, `HEAD` on an unknown code).
- `CHANGELOG.md`, `CONTRIBUTING.md` and an issue template, so the next change has a place to be described.


## 1.0.0 - 2026-12-29

First release, pushed the day the service was built: create, redirect, delete, click analytics, API-key writes, rate limiting keyed on the caller, expiring links, SQLite in WAL mode, a Dockerfile that runs as a non-root user, and a live instance on a free tier.

This entry says the honest thing about the version number: everything above landed in one day, so `1.0.0` marks the first deployable state, not a year of hardening. What makes it a release rather than a draft is that it runs, it is tested end to end, and it is deployed.
