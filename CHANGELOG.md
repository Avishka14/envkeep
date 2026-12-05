# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/), and the project
uses [Semantic Versioning](https://semver.org/).

## [0.1.1] - 2026-12-05

First release.

### Added

- `envkeep check`: compare a `.env` file against `.env.example` or an `envkeep.yml`
  schema, reporting missing, empty, invalid, and extra variables, with CI-friendly exit codes.
- `envkeep generate`: build `.env.example` from `.env`, keeping comments and removing values.
- `envkeep sync`: add missing variables without changing existing ones, with `--dry-run`,
  line-ending preservation, and atomic writes.
- `envkeep diff`: compare two env files, with values hidden by default.
- `envkeep compose`: find undefined `${VAR}` references and missing `env_file` entries in
  Docker Compose files, including nested expressions.
- `envkeep.yml` schema with `str`, `int`, `float`, `bool`, and `url` types, defaults, and
  optional variables.