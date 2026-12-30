# Personal Cash Flow

A private, self-hosted planner for income, estimated taxes and expenses.

## What it does

- Tracks income from several sources and applies only the taxes you pick to each one.
- Works from tax brackets and deductions **you** enter. No rates are built in.
- Can leave out the standard deduction, if you prefer to set aside extra.
- Measures expenses against a 50/30/20 split. Each plan can change the percentages and names.
- Lets an expense be a formula based on income, taxes or other expenses.
- Edits many expenses on one page, and sorts any table by name or amount.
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

Get the stable version from the `main` branch. The default branch, `dev`, is work in progress.

```sh
git clone -b main https://github.com/fundatillus/personalcashflow.git
cd personalcashflow
```

Then use either uv or Docker.

### uv

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv run python manage.py migrate
uv run python manage.py runserver
```

Open http://127.0.0.1:8000/accounts/signup/ to create the first account. Sign-up then
closes; set `PCF_ALLOW_SIGNUP=1` to let more people register.

### Docker

```sh
docker compose up --build -d
```

This builds the app from this folder and serves it at http://127.0.0.1:8000, on this
machine only. Data is kept in a Docker volume, separate from `./data`.

| Task | Command |
|---|---|
| Stop | `docker compose down` |
| Start again | `docker compose up -d` |
| Update after changing the code | `docker compose up --build -d` |
| See what it is doing | `docker compose logs -f` |

If port 8000 is already in use, put `PCF_PORT=8001` (or any free port) in a file named `.env`
next to `compose.yaml`, then start the app again and use that port in the address.

**Never add `-v` to `docker compose down`:** that deletes your data.

To replace the data in Docker with the data in `./data`, stop both copies of the app, then:

```sh
docker compose run --rm -v "$PWD/data:/from:ro" app \
  sh -c 'cp /from/db.sqlite3 /from/secret_key /data/'
```

To save a backup to the current folder:

```sh
docker compose stop
docker compose cp app:/data/db.sqlite3 ./backup.sqlite3
docker compose start
```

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

After 10 failed logins for a username, that username is locked for up to 15 minutes.

The app is designed for your own computer or a trusted network. If you make it reachable from
elsewhere, put it behind a proxy that provides HTTPS, set `PCF_HTTPS=1`, and create your
account before opening it up.

## Development

```sh
uv run ruff check . && uv run ruff format --check .
uv run coverage run manage.py test && uv run coverage report
```

Coverage must stay at 100%. GitHub Actions runs the same checks on every push to `dev` and
every pull request into `dev` or `main`. See [AGENTS.md](AGENTS.md) for the project's rules.

## License

Copyright (C) 2026 Adam Clements

This program is free software: you can redistribute it and/or modify it under the terms of the GNU Affero General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version. See [LICENSE](LICENSE) for the full text.

## AI Attribution

This project was built with AI assistance. Development tools used include:

- Claude

Human review was applied to all generated code before merging.