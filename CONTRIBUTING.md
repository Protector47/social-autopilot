# Contributing

Thanks for helping. Bug reports, platform rule corrections, and new adapters
are all welcome.

## Setup

```bash
git clone https://github.com/Protector47/social-autopilot.git
cd social-autopilot
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## Before you open a pull request

```bash
ruff check .
pytest
python scripts/check_dashes.py
npx --yes markdownlint-cli2 "**/*.md" "#node_modules"
```

CI runs the same checks on Python 3.10 and 3.12.

## Ground rules

- **No network in tests.** The `conftest.py` fixture blocks requests. Use
  `FakeLLM` for model calls and `FakeSession` for HTTP.
- **Keep the approval gate intact.** Changes must not add any path that
  publishes without an approved, unchanged draft and an explicit `--live`.
- **Offline first.** Every generator needs a deterministic fallback that works
  with no API key.
- **Never log secrets.** Build error messages from response bodies, not from
  request headers or exception text that might contain a token.
- **Writing style.** Plain, specific sentences. No em or en dashes anywhere in
  code, docs, or generated templates; CI fails on them.

## Adding a publisher

1. Create `src/social_autopilot/publishers/<platform>.py` with a class that
   subclasses `Publisher` and returns a `PublishResult`.
2. Raise `PublisherUnavailable` for missing credentials and `PublisherError`
   for API failures.
3. Accept an injectable `session` so tests can use `FakeSession`.
4. Wire it up in `publishers/factory.py`, set `publishable=True` in
   `platforms.py`, and document the OAuth steps in the README.

## Reporting bugs

Open an issue with the command you ran, the config (remove anything private),
and the output. For security issues, see [SECURITY.md](SECURITY.md).
