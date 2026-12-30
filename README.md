# Personal Cash Flow

A private, self-hosted planner for income, estimated taxes and expenses.

**Status:** early development. Accounts and plans work. The tax and formula engine is
tested but not connected to the interface yet.

This software produces estimates, not tax or legal advice.

Tax rates are never built in. You will enter and update them yourself each year.

## Run it

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv run python manage.py migrate
uv run python manage.py runserver
```

Open http://127.0.0.1:8000/accounts/signup/ to create the first account. Sign-up then
closes; set `PCF_ALLOW_SIGNUP=1` to let more people register.

## Privacy

- No telemetry, third-party assets or outside requests.
- Users see only their own plans. The admin site manages accounts, not plans.
- Your database and secret key live in `data/`, which git ignores.
- The database is **not encrypted**. Anyone who can read the files on the host can read
  the data, so use full-disk encryption and only share an install with a host you trust.

## Settings

| Variable | Default | Purpose |
|---|---|---|
| `PCF_DATA_DIR` | `./data` | Where private data is stored |
| `PCF_ALLOW_SIGNUP` | off | Keep sign-up open after the first account |
| `PCF_ALLOWED_HOSTS` | localhost only | Comma-separated host names |
| `PCF_CSRF_TRUSTED_ORIGINS` | none | Origins such as `https://cash.example.com` |
| `PCF_HTTPS` | off | Secure cookies and HSTS; turn on for any network use |
| `PCF_SECRET_KEY` | generated | Overrides the generated key |
| `PCF_DEBUG` | off | Development only |

Login attempts are not rate-limited yet, so do not expose this to the internet.

## Development

```sh
uv run python manage.py test
uv run ruff check . && uv run ruff format --check .
```

## License

[AGPL-3.0-or-later](LICENSE)
