# Test fixtures

Real tag files from [docker-library/repo-info](https://github.com/docker-library/repo-info)
(Apache License 2.0), unchanged. They check that the parser works on the file format of both the start and
the end of the observation period.

| File | Tag file in `repos/` | `repo-info` commit |
|---|---|---|
| `python_2024.md`, `python_2026.md` | `python/remote/3.12-alpine.md` | `202a697c5f40`, `019226010be7` |
| `php_2024.md`, `php_2026.md` | `php/remote/8.3-cli-alpine.md` | `202a697c5f40`, `019226010be7` |
| `temurin_2024.md`, `temurin_2026.md` | `eclipse-temurin/remote/21-jre.md` | `202a697c5f40`, `019226010be7` |
| `corretto_2024.md`, `corretto_2026.md` | `amazoncorretto/remote/21-al2023-headless.md` | `202a697c5f40`, `019226010be7` |
| `not_published.md` | `python/remote/3.13.1-slim.md` | `356f340f7521` |
| `empty_index.md` | `python/remote/3.10.15-alpine.md` | `745b70b859f6` |
