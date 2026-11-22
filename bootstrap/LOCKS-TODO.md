# Bootstrap is unverified

`windows-x64.lock` records the Python packages of one developer environment: RDKit 2026.9.1, NumPy 2.5.4 and Matplotlib 3.11.2 with their dependencies, each pinned to the SHA-256 of its PyPI wheel for CPython 3.12 on Windows x64. It was resolved on 21 November 2026 under CPython 3.12.14 and the offline suite passed under it, and again after the environment was rebuilt from the lock on CPython 3.12.16. Rebuild that environment from a checkout with an existing CPython 3.12:

```text
python -m venv .venv
.venv\Scripts\python -m pip install --only-binary :all: --require-hashes -r bootstrap\windows-x64.lock
```

RDKit 2026.9.1 and NumPy 2.5.4 are the versions that produced the prepared structures used by the private regression. Matplotlib 3.11.2 is the version the diagram was ported and tested with.

Still pending:

- The lock does not supply the Python interpreter, and the launchers do not fetch one. Since 21 November 2026 the developer environment runs on a portable CPython 3.12.16 unpacked into the user's own folder: `cpython-3.12.16+20261110-x86_64-pc-windows-msvc-install_only_stripped.tar.gz` from the python-build-standalone release 20261110, SHA-256 `355ee61b8207b91574491b1c6dc9b0ebb4408fc56bfafe498f3ef439314b52dc`. The offline suite passes under it with the locked packages. The specification (§14) calls for the installer to do this fetch itself with the checksum pinned.
- `macos-arm64.lock` and `macos-x64.lock` do not exist.
- The launchers `install.cmd` and `install.sh` still exit before fetching or changing anything.
- Fresh-install, interruption and reuse tests.
