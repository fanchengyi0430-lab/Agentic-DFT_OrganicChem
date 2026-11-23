# Platform bootstrap

Windows x64 pins the python-build-standalone CPython 3.12.16 archive from release 20261110 in `runtime-windows-x64.json`. The package lock pins RDKit 2026.9.1, NumPy 2.5.4, Matplotlib 3.11.2 and their dependencies to the SHA-256 of each Windows wheel. The lock was resolved on 21 November 2026 under CPython 3.12.14. The offline suite also passed on a developer environment rebuilt from that lock on the portable interpreter.

`install.cmd` verifies the archive, publishes the interpreter under the user's profile, and invokes the shared `install.py` to build and smoke-check the checkout environment. The installer recognizes completed installations by their markers. Offline tests exercise the launcher with a test archive, the package stage with a stand-in runner, and a renamed virtual environment with its own importable package.

## Pending platform tests

- Run the real Windows installer on a clean, unprivileged account. Exercise the downloaded interpreter, the entire wheel lock, reuse and the installed `dft.cmd` together.
- Produce runtime tables and wheel locks on Apple silicon and Intel macOS and verify the native bootstrap there. The macOS launcher refuses installation while these inputs are missing.
