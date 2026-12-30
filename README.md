# Personal Cash Flow

A private, self-hosted planner for income, estimated taxes and expenses.

## What it does

- Tracks income from several sources and applies only the taxes you pick to each one.
- Works from tax brackets and deductions **you** enter. No rates are built in.
- Measures expenses against a 50/30/20 split, which you can change for each plan.
- Lets an expense be a formula based on income, taxes or other expenses.
- Simulates changes next to the saved plan before you apply them.
- Copies a plan to the next year, so old years keep their own rates.
- Shows how much to set aside for taxes each month and quarter.

This software produces estimates, not tax or legal advice.

## Formulas

Formulas use monthly amounts, numbers, `+ - * /`, parentheses, `min()` and `max()`.

| Name | Meaning |
|---|---|
| `pension.gross`, `pension.net` | One income before and after taxes |
| `pension.tax`, `pension.federal_tax` | All tax on that income, or one tax |
| `income.gross`, `income.tax`, `income.net` | Totals for all income |
| `rent` | Another expense |

For example, half of ten years' worth of a twenty-year pension, after federal tax:

```
(pension.gross - pension.federal_tax) * 120 / 240 / 2
```

When several incomes share a tax, each expense chooses how to work out the tax on just one
of them: its share of the whole bill, as if it were the only income, or the extra tax it adds.

## Known limits

- No tax credits, itemized deductions, or self-employment tax calculation.
- A tax with a yearly wage cap can be entered as two brackets, the second at 0%.

## Run it

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv run python manage.py migrate
uv run python manage.py runserver
```

Open http://127.0.0.1:8000/accounts/signup/ to create the first account. Sign-up then
closes; set `PCF_ALLOW_SIGNUP=1` to let more people register.

### Docker

```sh
docker compose up --build
```

This serves the app on this machine only and keeps data in a Docker volume.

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
