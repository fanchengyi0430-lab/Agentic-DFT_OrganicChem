# Cross-check with GoodVibes and cclib

The tool reads Gaussian output with its own reader and computes free energies with its own arithmetic. The cross-check repeats both with two established packages and reports where they differ:

- [cclib](https://github.com/cclib/cclib) (BSD-3-Clause) reads the energy, the frequencies and the final geometry.
- [GoodVibes](https://github.com/patonlab/GoodVibes) (MIT) computes the enthalpy correction, the Gibbs correction and the quasi-harmonic free energy from the frequency calculation.

It is optional. Nothing else in the tool needs these packages, and a project that never runs the cross-check is unchanged.

## What it shows and what it does not

All three programs read the same Gaussian output files. Agreement shows that this tool read the files and did the thermochemistry arithmetic as two independent programs do. It says nothing about the quality of the method, the basis set or the structures, and it is not a second calculation.

The cross-check changes no verdict, no energy and no review status. A difference is printed as a warning for the user and the reviewer to look at.

## Install

The packages are pinned with hashes in a second lock file for each platform. Install the tool first, then run this from the repository root.

Windows:

```
.venv\Scripts\python.exe -m pip install --no-deps --only-binary :all: --require-hashes -r bootstrap\windows-x64-verify.lock
```

macOS (Apple silicon):

```
.venv/bin/python -m pip install --no-deps --only-binary :all: --require-hashes -r bootstrap/macos-arm64-verify.lock
```

The download is about 115 MB on Windows, most of it GoodVibes and SciPy, and takes about 300 MB on disk. [Third-party notices](../THIRD-PARTY-NOTICES.md) lists every package and its licence.

## Run

```
dft energies --project PROJECT --cross-check
```

The command builds the energy table as usual, then compares every verified single-species state and writes `results/cross-check.json`. While the check matches the current table, the report has a section "Independent check", and the reviewer's packet for the energy table carries the same result. If the packages are missing, the command stops before it changes anything and prints the install line.

## What is compared

| Quantity | Read or computed by | Agreement means |
|---|---|---|
| Electronic energy of the frequency calculation and of the single point | cclib | within 1 × 10⁻⁷ hartree |
| Frequencies | cclib and GoodVibes | the same number of modes, each within 0.01 cm⁻¹ |
| Final geometry | cclib | the same elements in order, every interatomic distance within 0.0001 Å |
| Enthalpy correction and Gibbs correction | GoodVibes | within 0.002 kcal/mol |
| Quasi-harmonic shift of the free energy | GoodVibes | within 0.001 kcal/mol |
| Symmetry number printed by Gaussian | GoodVibes | equal |

GoodVibes runs with the settings of this tool's own rule file, [references/energy.json](../references/energy.json): Grimme's quasi-harmonic entropy with a reference of 100 cm⁻¹ and an average moment of 10⁻⁴⁴ kg m², harmonic enthalpy, unscaled frequencies, and the temperature and pressure of the energy table. The tolerances are in [references/verify.json](../references/verify.json) with their origin. Gaussian prints its thermal corrections to 10⁻⁶ hartree, which is 0.0006 kcal/mol, so smaller differences are rounding.

## Result on the worked examples

On 11 December 2026 the comparison was run on the energy tables of the finished cluster runs of the five examples: 42 verified species, two of them single atoms. All 42 agree. Three unresolved states of the ion-pair example were not checked. The largest differences:

| Quantity | Claisen | Diels–Alder | Radical closure | Ion pair | Endo and exo |
|---|---:|---:|---:|---:|---:|
| Species that agree | 8 | 6 | 8 | 10 | 10 |
| Electronic energy (hartree) | 0 | 3 × 10⁻¹⁴ | 3 × 10⁻¹⁴ | 5 × 10⁻¹³ | 0 |
| Frequencies (cm⁻¹) | 0 | 0 | 0 | 0 | 0 |
| Interatomic distances (Å) | 0 | 0 | 0 | 0 | 0 |
| Enthalpy correction (kcal/mol) | 0.00019 | 0.00024 | 0.00029 | 0.00032 | 0.00032 |
| Gibbs correction (kcal/mol) | 0.00030 | 0.00030 | 0.00031 | 0.00018 | 0.00028 |
| Quasi-harmonic shift (kcal/mol) | 1 × 10⁻⁷ | 3 × 10⁻⁷ | 2 × 10⁻⁷ | 3 × 10⁻⁷ | 3 × 10⁻⁷ |
| Symmetry number printed by Gaussian | equal | equal | equal | equal | equal |

The energy differences are one rounding step of the conversion between electronvolts and hartree inside cclib. The run folders stay on the development computer; the Claisen comparison can be repeated from the output files in `examples/ts-pilot/replay`.

## Limits

- A species of one atom has no frequency calculation. Its energy is compared; its thermal terms are not.
- A state the tool left unresolved is not compared.
- The symmetry number found from the geometry is compared only where the `pymsym` package is installed. It has no Windows build, so on Windows that row reads "not checked".
- The macOS lock file was looked up from a Windows computer and has not been installed on a Mac.
- The cross-check has not been run by an unattended lead. The command works in attended and unattended sessions.

## References

- G. Luchini, J. V. Alegre-Requena, I. Funes-Ardoiz and R. S. Paton, *F1000Research* **2020**, *9*, 291. [doi:10.12688/f1000research.22758.1](https://doi.org/10.12688/f1000research.22758.1)
- N. M. O'Boyle, A. L. Tenderholt and K. M. Langner, *J. Comput. Chem.* **2008**, *29*, 839–845. [doi:10.1002/jcc.20823](https://doi.org/10.1002/jcc.20823)
- S. Grimme, *Chem. Eur. J.* **2012**, *18*, 9955–9964. [doi:10.1002/chem.201200497](https://doi.org/10.1002/chem.201200497)
