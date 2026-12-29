# Contributing

This is a small service with a small surface. The rules below exist because the cheap failures here are all the same failure: a change that looks right, ships, and quietly changes what a link does.

## Run it

```bash
python -m pip install -r requirements-dev.txt
export SHORTLINK_API_KEY=dev-secret
python -m uvicorn app.main:app --reload
```

Tests:

```bash
python -m pytest -q          # the whole suite
python -m pytest tests/test_regressions.py -v
```

The suite uses an in-memory database and a fake settings object, so it never touches a real file and never needs the network.

## What a change needs before it is merged

1. **An issue first, for anything that changes behaviour.** A bug report with steps, actual, expected and the response body is enough. Small fixes to a test or a typo do not need one.
2. **A test that fails before the change and passes after it.** If the change is a bug fix, the test belongs next to the report - `tests/test_regressions.py` is where those live, named after the issue number.
3. **No invented data.** Not in tests, not in the README, not in a changelog. A number in this repository has to come from a run someone can repeat.
4. **A changelog line.** `CHANGELOG.md` gets the entry under a new version, with the issue link.

## Style

- Python 3.10+, standard library where it fits, FastAPI and Pydantic where they earn their place.
- Type hints on public functions. No ORM: the SQL is written out and parameterised.
- Errors are JSON with a `detail` field, and the status code says what happened: `401` for a bad key, `404` never existed, `409` code taken, `410` expired, `422` invalid input, `429` rate limited.
- Comments explain *why*, not what. A comment that restates the line above it is noise.

## Commits and releases

- One change per commit, imperative subject line, body explaining the reason and the trade-off.
- A release is a version bump in `CHANGELOG.md` plus the same version in `create_app(version=...)`, pushed together with the change it describes.

## Security

Do not open an issue for a vulnerability that is not already public. Report it privately first, and give the maintainer a chance to ship a fix before the details are written down where anyone can read them.
