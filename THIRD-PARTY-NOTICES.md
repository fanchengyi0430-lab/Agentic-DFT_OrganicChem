# Third-party notices

This repository is released under the [MIT licence](LICENSE). This page records what it uses from other projects and the rule for adding anything.

## Rule for adding code or packages

1. Code copied or adapted from another project must come from a project under the MIT licence or a BSD licence (2- or 3-clause). Keep its copyright notice with the code and add the project to this page in the same change.
2. A new package dependency must be under the MIT licence, a BSD licence or a public-domain dedication, and so must every package it brings with it. Pin it with a hash in the lock files and add it to the tables below. A compiled package may carry numerical libraries under their own terms; name them in its row.
3. Tools under other licences, including Apache-2.0, LGPL, GPL and non-commercial licences, are not copied from and not added as dependencies. They may be cited and compared; see [related work](docs/RELATED-WORK.md).
4. Ideas, published methods and published numbers are free to use with a citation.
5. Keep the core install free of dependencies. Anything borrowed goes in an optional extra.

## Source code from other projects

None. No file in this repository is copied from another project.

The twenty logs under `examples/ts-pilot/replay` are output of Gaussian 16 from this project's own cluster run, with site details removed. Each begins with Gaussian's copyright banner, kept as the program printed it.

## Rules and values adopted from other projects

| Project | Licence | What was adopted | Where |
|---|---|---|---|
| [AQME](https://github.com/TheAlegreGroup/aqme), module QCORR | MIT, Copyright (c) 2020 jvalegre | The duplicate test and its two limits (0.0001 hartree, 0.1 GHz). The list of items compared across a set of calculations (program, grid, level of theory, dispersion, solvation). The bonded definition of the isomerisation filter with its two fractions (0.50, 1.10) and the van der Waals and covalent radii of twelve elements from its tables. | `references/energy.json` (revision 2), `references/gates/minimum.json` (revision 3), `references/gates/bonded_radii.json` |
| [pyQRC](https://github.com/patonlab/pyQRC) | MIT, Copyright (c) 2018-2025 Robert Paton | The quick-reaction-coordinate fallback: displacement of a transition state along its imaginary mode in both senses, with the default amplitude 0.3 on the unit-norm mode. The figures quoted from its comparison with IRC. | `references/recovery.json` (revision 9) |

No AQME or pyQRC code is included. The rules were written anew in this repository's own code from the published defaults. AQME's licence text is reproduced below because the two radius tables are copied values.

```text
MIT License

Copyright (c) 2020 jvalegre

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Packages installed by the optional extras

The core of the tool uses the Python standard library only. The installer adds these pinned packages for reading drawings, preparing structures and drawing diagrams. They are installed from PyPI beside the tool and are not part of this repository. The same versions are pinned for Windows x64 and Apple silicon. Licences are as each package declares on PyPI, read on 11 December 2026.

| Package | Version | Licence | Why it is installed |
|---|---|---|---|
| rdkit | 2026.9.1 | BSD-3-Clause | Reads drawings, builds and checks 3D structures |
| numpy | 2.5.4 | BSD-3-Clause; bundled parts under 0BSD, MIT, Zlib and CC0-1.0. The Windows build also carries OpenBLAS (BSD-3-Clause) with a GCC runtime library under GPL-3.0 with the GCC runtime library exception | Arrays for structure preparation and the diagram |
| matplotlib | 3.11.2 | Matplotlib licence (based on the Python Software Foundation licence) | Draws the free-energy diagram |
| contourpy | 1.4.0 | BSD-3-Clause | Required by matplotlib |
| cycler | 0.12.1 | BSD-3-Clause | Required by matplotlib |
| fonttools | 4.68.0 | MIT | Required by matplotlib |
| kiwisolver | 1.5.1 | BSD-3-Clause | Required by matplotlib |
| packaging | 26.3 | Apache-2.0 or BSD-2-Clause, at the user's choice | Required by matplotlib |
| pillow | 13.0.0 | MIT-CMU | Required by matplotlib and rdkit |
| pyparsing | 3.3.3 | MIT | Required by matplotlib |
| python-dateutil | 4.0.0 | BSD-3-Clause | Required by matplotlib |
| tzdata | 2026.6 | Apache-2.0 | Brought in with the packages above |

Four of these were pinned before the rule above was written and are not under the MIT licence or a BSD licence by name: matplotlib, pillow, packaging (which offers BSD-2-Clause as a choice) and tzdata. All four are permissive and are installed, not copied.

## Packages installed for the optional cross-check

The [cross-check](docs/CROSS-CHECK.md) compares the tool's reading and arithmetic with cclib and GoodVibes. These packages are installed only when the user installs the second lock file, `bootstrap/windows-x64-verify.lock` or `bootstrap/macos-arm64-verify.lock`. They are not part of this repository. Licences are as each package declares on PyPI and in its own licence file, read on 11 December 2026.

| Package | Version | Licence | Why it is installed |
|---|---|---|---|
| cclib | 1.8.1 | BSD-3-Clause | Reads Gaussian output for the cross-check |
| goodvibes | 4.4.0 | MIT | Computes the thermochemistry for the cross-check |
| markdown-it-py | 4.3.0 | MIT | Required by rich |
| mdurl | 0.1.2 | MIT | Required by markdown-it-py |
| periodictable | 2.1.0 | Public domain; one file under a BSD-3-Clause licence | Required by cclib |
| pygments | 2.21.0 | BSD-2-Clause | Required by rich |
| pymsym | 0.3.5 | MIT | macOS only. Finds the symmetry number from the geometry |
| rich | 15.0.0 | MIT | Required by goodvibes |
| scipy | 1.18.1 | BSD-3-Clause. The Windows build also carries OpenBLAS (BSD-3-Clause) with a GCC runtime library under GPL-3.0 with the GCC runtime library exception | Required by cclib |

The GCC runtime library exception lets a program use that library without taking on the GPL. The same library has been part of the NumPy build since the first release of this tool.

## Python runtime fetched by the installer

The installer downloads a standalone CPython 3.12 build from the [python-build-standalone](https://github.com/astral-sh/python-build-standalone) project and checks it against a pinned hash. CPython is under the Python Software Foundation licence, and the build carries the licences of the libraries it bundles. The runtime is not part of this repository.

## Programs the user provides

The tool drives programs that it does not ship and that have their own licences: Gaussian 16 on the cluster, under the licence held by the user's site; the cluster's Slurm scheduler; the OpenSSH client of the user's computer; and the user's own Claude Code or Codex.
