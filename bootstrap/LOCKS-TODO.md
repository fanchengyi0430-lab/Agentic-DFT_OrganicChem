# Platform bootstrap

Windows x64 pins the python-build-standalone CPython 3.12.16 archive from release 20261110 in `runtime-windows-x64.json`. The package lock pins RDKit 2026.9.1, NumPy 2.5.4, Matplotlib 3.11.2 and their dependencies to the SHA-256 of each Windows wheel. The lock was resolved on 21 November 2026 under CPython 3.12.14. The offline suite also passed on a developer environment rebuilt from that lock on the portable interpreter.

`install.cmd` verifies the archive, publishes the interpreter under the user's profile, and invokes the shared `install.py` to build and smoke-check the checkout environment. The installer recognizes completed installations by their markers. Offline tests exercise the launcher with a test archive, the package stage with a stand-in runner, and a renamed virtual environment with its own importable package.

The optional cross-check has two verify lock files, `windows-x64-verify.lock` and `macos-arm64-verify.lock`, looked up on 11 December 2026. The Windows lock was installed once on the development computer. The macOS lock has not been installed on a Mac.

## Pending platform tests

- Run the real Windows installer on a clean, unprivileged account. Exercise the downloaded interpreter, the entire wheel lock, reuse and the installed `dft.cmd` together.
- Run `sh install.sh` on an Apple silicon Mac for the first time. `runtime-macos-arm64.json` pins the interpreter and `macos-arm64.lock` pins the twelve wheels. The hashes were looked up from Windows on 29 November 2026. The installer has been prepared and tested offline with a stand-in archive, not yet run on a Mac. Intel Macs are unsupported because RDKit 2026.9.1 has no CPython 3.12 wheel for Intel macOS.
