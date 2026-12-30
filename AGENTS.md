# Guide for coding agents

Personal Cash Flow is a self-hosted Django app for planning income, taxes and expenses.
It holds people's private financial data, so privacy and correct arithmetic come first.
See [README.md](README.md) for features, settings and formulas.

## Commands

```sh
uv sync                                                # install
uv run python manage.py migrate
uv run python manage.py runserver
uv run ruff check --fix . && uv run ruff format .      # lint and format
uv run coverage run manage.py test && uv run coverage report
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py check --deploy --fail-level WARNING   # with PCF_HTTPS=1
```

Run one test module with `uv run python manage.py test plans.tests.test_budget`.
Add dependencies with `uv add`, and only when the standard library and Django won't do.

## Layout

- `engine/`: tax and formula calculations. Pure Python; it must not import Django.
- `plans/calculator.py`: turns a stored plan into results using the engine.
- `plans/services.py`: copying plans, and applying or comparing simulations.
- `plans/`, `accounts/`: models, forms, views and URLs.
- `templates/`, `static/`: server-rendered HTML and one stylesheet.
- `config/`: settings, middleware and secret key handling.

## Rules

**Privacy**
- Every query for personal data starts from the signed-in user: `Plan.objects.for_user(user)`,
  or items filtered by a plan fetched that way. Anything else returns 404, never 403.
- Set the owner in the view. Never accept it from submitted data.
- New personal data gets a test proving that another user, and a superuser, cannot reach it.
- Do not register plan data in the admin.
- No telemetry, outside requests, CDNs, or inline scripts and styles. The content security
  policy blocks them, and must not be loosened.
- Never read, print, copy or commit anything in `data/`. Do not log financial values.
- Use invented figures and names in tests, docs, commits and screenshots.

**Money and taxes**
- Use `Decimal`, never `float`. Round with `to_cents`.
- Never put real tax rates, brackets or deductions in the code. Users enter their own.
- Never run formulas with `eval` or `exec`. Extend the allow-list in `engine/formulas.py`,
  with tests for what must be rejected.
- Saving or deleting a plan item goes through `PlanItemMixin.try_change`, which undoes the
  change if the plan can no longer be calculated.

**Copies**
- A simulation is a full copy of a plan. A new plan setting must be added to `SETTINGS` in
  `plans/services.py`. A new kind of plan item must be added to `_copy_contents` and cleared
  in `apply_simulation`.

**Database**
- Never edit a migration that has been committed. Add a new one.

## Finishing a change

- Lint, formatting, migrations and tests all pass, with 100% line and branch coverage. Test
  behavior; do not add `# pragma: no cover` to reach the number.
- Update the README when behavior or settings change.
- Work goes to `dev` and reaches `main` by pull request. Do not commit or push unless asked.
- Pin GitHub Actions to a full commit hash.
