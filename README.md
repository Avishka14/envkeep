# envkeep

[![CI](https://github.com/Avishka14/envkeep/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Avishka14/envkeep/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Avishka14/envkeep)](https://github.com/Avishka14/envkeep/releases)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://github.com/Avishka14/envkeep)
[![License: MIT](https://img.shields.io/github/license/Avishka14/envkeep)](LICENSE)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
<!-- After the first real PyPI release, add:
[![PyPI](https://img.shields.io/pypi/v/envkeep)](https://pypi.org/project/envkeep/)
-->

**Keep your `.env` files in sync with `.env.example`, and catch undefined Docker Compose variables before they break your deploy.**

envkeep treats your `.env.example` (or a small schema file) as the source of truth. It checks your real `.env` for missing, empty, and invalid variables, syncs and generates example files without touching your existing values, compares environments, and scans `docker-compose.yml` for `${VAR}` references that are never defined. Every command uses exit codes, so it drops straight into CI and pre-commit hooks.

## Contents

- [Install](#install)
- [Quick start](#quick-start)
- [Commands](#commands)
- [Schema file](#schema-file)
- [Exit codes](#exit-codes)
- [Use it in CI](#use-it-in-ci)
- [Privacy](#privacy)
- [Development](#development)
- [License](#license)

## Install

Requires Python 3.10 or newer. This installs the `envkeep` command.

From the test index (the current release):

```bash
pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ envkeep
```

From source:

```bash
pip install git+https://github.com/Avishka14/envkeep.git
```

Once published to PyPI, this will be just `pip install envkeep`.

## Quick start

```bash
envkeep check              # compare .env against .env.example
envkeep sync               # add any missing variables to .env
envkeep compose            # find undefined variables in docker-compose.yml
```

## Commands

| Command | What it does |
|---|---|
| `envkeep check` | Compares `.env` to `.env.example` (or an `envkeep.yml` schema). Reports missing, empty, invalid, and extra variables. |
| `envkeep generate` | Builds `.env.example` from `.env`, stripping values and keeping comments. |
| `envkeep sync` | Adds variables that exist in `.env.example` but not in `.env`. Never changes existing values. |
| `envkeep diff A B` | Shows differences between two env files, for example dev and staging. |
| `envkeep compose` | Finds `${VAR}` references and `env_file:` entries in a Compose file that are undefined or missing. |

Run `envkeep <command> --help` for every option.

### check

```bash
envkeep check --env .env --example .env.example
envkeep check --env .env --schema envkeep.yml
```

```text
       tests/fixtures/dev.env vs tests/fixtures/example.env
┏━━━━━━━━━┳━━━━━━━━━━━━┓
┃ Status  ┃ Variable   ┃
┡━━━━━━━━━╇━━━━━━━━━━━━┩
│ missing │ SECRET_KEY │
│ empty   │ PORT       │
│ extra   │ REDIS_URL  │
└─────────┴────────────┘
FAILED 1 missing, 1 empty, 1 extra
```

Missing and empty variables fail the check. Extra variables (in `.env` but not in the example) are warnings only.

### generate

```bash
envkeep generate --env .env --output .env.example
```

Keeps comments, blank lines, key order, and `export` prefixes. Values are removed, or replaced with `--placeholder`. It refuses to overwrite an existing file without `--force`, and refuses outright if the input and output are the same file.

### sync

```bash
envkeep sync --dry-run     # show what would be added
envkeep sync               # add it
```

`sync` only appends, so existing lines, comments, and values are never modified. Line endings (LF or CRLF) are preserved, and the file is replaced atomically, so a failed write can't leave a half-written `.env`.

### diff

```bash
envkeep diff dev.env staging.env
envkeep diff dev.env staging.env --keys-only
```

Values are hidden by default because they may be secrets. Use `--show-values` to see them, or `--keys-only` to compare just which variables exist.

### compose

```bash
envkeep compose                              # finds compose.yaml / docker-compose.yml
envkeep compose docker-compose.yml --env .env.production
envkeep compose --shell-env                  # also count variables set in your shell
```

```text
                          examples/compose.yaml
┏━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Status       ┃ Name          ┃ Where                               ┃
┡━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ undefined    │ DB_PASSWORD   │ services.db.environment.POSTGRES_…  │
│ empty        │ SECRET_KEY    │ services.web.environment.SECRET_KEY │
│ missing file │ ./secrets.env │ services.db.env_file                │
│ missing file │ ./web.env     │ services.web.env_file               │
└──────────────┴───────────────┴─────────────────────────────────────┘
FAILED 1 undefined, 1 empty, 2 missing env_file (1 with defaults)
```

envkeep follows Compose's interpolation rules:

| Syntax | Reported when |
|---|---|
| `$VAR`, `${VAR}` | The variable is undefined |
| `${VAR:?msg}` | Undefined, or defined but empty |
| `${VAR?msg}` | Undefined (empty is accepted) |
| `${VAR:-x}`, `${VAR-x}`, `${VAR:+x}`, `${VAR+x}` | Never (counted as optional) |
| `env_file:` entry | The file is missing (unless `required: false`) |

Variables in an `env_file` path are expanded first. If one is undefined, that variable is reported instead of the file. Nested expressions such as `${IMAGE:-${FALLBACK:?set FALLBACK}}` are evaluated only when their branch is active. Values are never printed.

## Schema file

A schema adds types and rules. Pass it with `--schema`:

```yaml
# envkeep.yml
variables:
  DATABASE_URL:
    type: url              # str (default), int, float, bool, url
  PORT:
    type: int
    default: 8000          # has a default, so it may be missing or empty
  DEBUG:
    type: bool
    default: false
  SECRET_KEY:              # no rules: a required string
  REDIS_URL:
    type: url
    required: false        # optional: may be missing or empty
```

A variable is required unless it has a `default` or `required: false`. Typos in rule names, unknown types, duplicate keys, and contradictory rules are rejected with a clear message.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Everything is fine |
| 1 | A check failed: missing, empty, or invalid variables, files that differ, or undefined Compose variables |
| 2 | Usage error: a file is missing or unreadable, a file can't be parsed, or the output would overwrite something |

## Use it in CI

Save this as `.github/workflows/env.yml` in your project:

```yaml
name: env

on:
  push:
  pull_request:

permissions:
  contents: read

jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"
      - run: pip install envkeep
      - run: envkeep check --env .env.ci --example .env.example
      - run: envkeep compose docker-compose.yml --env .env.ci
```

`.env.ci` is a committed env file with safe, non-secret values for CI. Never commit a real `.env`.
The job fails when a variable is missing, empty, or invalid, because envkeep exits with code 1.

## Privacy

envkeep never prints variable values by default, in `check`, `diff`, `compose`, or error messages. YAML errors report a line and column, never the source text.

## Development

```bash
git clone https://github.com/Avishka14/envkeep
cd envkeep
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

Tagging a version such as `v0.1.0` runs the release workflow, which builds the package, publishes it to TestPyPI, and creates a GitHub release.

## License

MIT. See [LICENSE](LICENSE).