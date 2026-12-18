# Contributing

Issues and pull requests are welcome.

```sh
python -m pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest
```

* Keep the package free of runtime dependencies.
* Every reader change needs a test with a small hand-written sample in
  `tests/`; never copy upstream library text into the repository.
* A claim about a real library goes in `docs/RESULTS.md` together with the
  pinned commits and the exact commands that produce it.
* The Lean exporter is only exercised in CI; if you change it, say which
  toolchain you ran it on.
