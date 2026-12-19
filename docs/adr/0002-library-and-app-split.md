# Adapters and model are a library the app depends on, never the reverse

The format adapters and the program model live in the `plcmodel` package; the differ, renderer, CLI and Git host code live in `plcdiff`. `plcmodel` may not import `plcdiff`, and a test fails if it does. Other tools (first the machine compliance kit, which reads firmware versions and safety signatures) import `plcmodel` without pulling in diff or PR code. Both packages stay in one repo and one `pyproject.toml` until a second consumer actually ships, because two repos double the CI and release work for one person.
