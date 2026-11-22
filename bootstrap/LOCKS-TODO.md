# Bootstrap is unverified

`windows-x64.lock` records the Python packages of one developer environment: RDKit 2026.9.1, NumPy 2.5.4 and Matplotlib 3.11.2 with their dependencies, each pinned to the SHA-256 of its PyPI wheel for CPython 3.12 on Windows x64. It was resolved on 21 November 2026 and the offline suite passed under it. Rebuild that environment from a checkout with an existing CPython 3.12:

```text
python -m venv .venv
.venv\Scripts\python -m pip install --only-binary :all: --require-hashes -r bootstrap\windows-x64.lock
```

RDKit 2026.9.1 and NumPy 2.5.4 are the versions that produced the prepared structures used by the private regression. Matplotlib 3.11.2 is the version the diagram was ported and tested with.

Still pending:

- The lock does not supply or pin the Python interpreter. The developer environment borrows a CPython 3.12.14 that another application installed and may replace. The specification (§14) calls for the installer to fetch its own checksum-pinned Python distribution into user application storage.
- `macos-arm64.lock` and `macos-x64.lock` do not exist.
- The launchers `install.cmd` and `install.sh` still exit before fetching or changing anything.
- Fresh-install, interruption and reuse tests.
