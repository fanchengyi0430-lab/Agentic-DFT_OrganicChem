# Butadiene + ethylene Diels–Alder pilot

A first run on 30 November 2026 gave no barrier: Gaussian's symmetry step failed on the ethylene starting geometry, which was symmetric to 2 × 10⁻⁶ Å but not exactly, and it did not recognise the twofold axis of the cyclohexene starting geometry, so that free energy carried the wrong symmetry number. The starting geometries of ethylene, butadiene and cyclohexene are now exactly symmetric. The second cluster run, the same day, passed every job at its first attempt. At M06-2X/6-311+G(d,p)//M06-2X/6-31G(d) in the gas phase at 298.15 K and 1 atm it gives a free-energy barrier of 33.05 kcal/mol from the separated reactants and a reaction free energy of −29.36 kcal/mol to half-chair cyclohexene. Gaussian used D2h for ethylene, C2h for butadiene and C2 for cyclohexene. Both IRC directions reached the corrector limit, after 16 and 21 completed points, and passed the path rule. These are the numbers of this level of theory, whose protocol awaits a computational chemist's review. The run is described in the [release record](../../docs/releases/2026-11-29-release-1.md).

## The question

What are the free-energy barrier and the reaction free energy of the Diels–Alder reaction of 1,3-butadiene with ethylene to cyclohexene through the concerted transition state, measured from the separated reactants, in the gas phase at 298.15 K and 1 atm?

## Atom numbers

C1–C2–C3–C4 follow the butadiene chain. C5 and C6 come from ethylene, with C5 beside C4 and C6 beside C1. The transition state, encounter complex and product all use these sixteen positions. The two separate reactants each have their own XYZ numbering. The drawing maps identify the same atoms across the step.

| Atom | Step number | Hydrogen numbers in the step | Local reactant carbon and hydrogens |
|---|---:|---|---|
| Butadiene end | 1 | 7, 8 | 1 with 5, 6 |
| Butadiene centre | 2 | 9 | 2 with 7 |
| Butadiene centre | 3 | 10 | 3 with 8 |
| Butadiene end | 4 | 11, 12 | 4 with 9, 10 |
| Ethylene | 5 | 13, 14 | 1 with 3, 4 |
| Ethylene | 6 | 15, 16 | 2 with 5, 6 |

The step forms C1–C6 and C4–C5 together. C1–C2, C3–C4 and C5–C6 change from double to single. C2–C3 changes from single to double. Every hydrogen stays with its carbon.

## The structures and where each came from

The [ChemDraw drawing](diels-alder.cdxml) stands in for the drawing a chemist would bring. Check the redrawn structures, atom maps and bond changes before approving the plan. [Structure read-back](readback/readback.md)

| Species | Origin | Source |
|---|---|---|
| 1,3-Butadiene, C4H6 | user-drawn | fragment 10 |
| Ethylene, C2H4 | user-drawn | fragment 40 |
| Cyclohexene, C6H10 | user-drawn | fragment 60 |
| Concerted transition state, C6H10 | literature | Houk, Lin and Brown, *J. Am. Chem. Soc.* **1986**, *108*, 554. The lead made the frozen-distance starting geometry. |
| Butadiene–ethylene encounter complex, C6H10 | agent-proposed | The lead's own proposal. The reactant-side IRC end supplies its starting geometry. The two molecules lie beside each other with no bond between them. |

All five species are neutral singlets.

## The steps

1. Optimise the separate reactants and one cyclohexene half-chair, with frequencies. Give each qualified minimum a single point.
2. Optimise the guess with C1–C6 and C4–C5 held at 2.25 Å. Release both distances for the transition-state optimisation. The imaginary mode must move both pairs in the same sense. The six carbons and the eight hydrogens on the four forming-bond carbons are the reacting core. H9 and H10 are spectators. All ten hydrogens are checked for transfer.
3. Give the qualified transition state a single point. After its review, follow the IRC in both directions. The changes in the two distances identify the side reached by each direction.
4. After review of the IRC pair, optimise both ends with frequencies and compute their single points. Check for the disconnected encounter complex on the reactant side and cyclohexene on the product side. Both ends are expected to arrive with the mirror plane of the transition state: a boat-shaped cyclohexene and a complex with a planar s-cis butadiene, each a saddle point for another motion. The lead then follows the imaginary mode to the minimum (recipe `follow_imaginary`), so each end minimum may take two or three attempts. The plan allows five for cyclohexene and eight for the complex, whose flat surface may also use attempts on the optimiser's step limit and on the convergence recheck.
5. Measure the barrier and reaction energy from the sum of the two separate reactant energies. Use the lower qualified product shape of the independently prepared half-chair and the IRC-end minimum, once both are qualified. Report the energy of the complex relative to the separate reactants and give the barrier from the complex beside the main barrier.

## Method

`m062x-631gd-6311pgdp-gas-tight`, revision 2. The report gives harmonic free energies and the quasi-harmonic comparison.

1,3-Butadiene, ethylene, the concerted transition state and cyclohexene are neutral, closed-shell, main-group species of at most 16 atoms in the gas phase, which is the class this protocol entry admits. M06-2X with a 6-31G(d) geometry and a 6-311+G(d,p) single point is a level in common use for barriers of pericyclic reactions of organic molecules, and it is the level whose job inputs and checks this tool was built and tested with. Only the concerted, closed-shell path is computed; a stepwise path through a diradical is outside this protocol. The entry is a pilot entry: its accuracy for this barrier has not been validated here, and the report states the level beside every number.

## Cost

Each job requests 8 cores, 8 GB for Gaussian and 10 GB from Slurm. Most minima and the frozen guess have 20 minutes each. The complex minimum has 60 minutes, the transition state 30, each IRC direction 90 and each single point 10. The fifteen first attempts at their full reservations total 430 minutes on 8 cores, or 57⅓ core-hours on the rehearsal site. The proposed hard cap is 100 core-hours, including retries. There are no measured timings for this reaction. If one of the longer jobs runs to its time limit, the lead may repeat it with more time, up to the ceiling the plan sets: 60 minutes for the frozen guess, the transition state and the cyclohexene end minimum, 180 minutes for each IRC direction and for the complex.

## How the starting structures were made

From the repository root with the structures extra installed, regenerate the drawing and generate the read-back and candidates in new output folders:

```text
python examples/diels-alder/make_drawing.py
python dft structures read --request examples/diels-alder/structures.json --output NEW_READBACK
python dft structures prepare --request examples/diels-alder/structures.json --output NEW_PREPARED
python examples/diels-alder/build_ts_guess.py NEW_GUESS
```

The preparation requested 30 embeddings per molecule, with ETKDGv3, the repository seed 20261113 and MMFF94. Each named starting XYZ is a byte copy of the corresponding `prepared/ID/seed.xyz`. Structure preparation makes a seed exactly symmetric when the force field leaves it symmetric to within 0.005 Å and the symmetry includes a rotation axis; the record is in that species' preparation.json.

| Starting file | Choice |
|---|---|
| `but_c1.xyz` | Candidate 0, planar s-trans (chain torsion 180°). Only one distinct embedding survived pruning. No twisted s-cis shape was returned, so the plan has one butadiene minimum and no second-shape comparison. |
| `eth.xyz` | Candidate 0, planar ethylene. |
| `chx_c1.xyz` | Candidate 2, the lowest half-chair. The four retained candidates were repeats or mirror images at the same MMFF94 energy (2.89144 kcal/mol). |
| `ts_guess.xyz` | Lowest qualifying approach from 200 seeded placements of ethylene above the s-cis diene, using the two prepared reactant seeds. |

For the guess, the lead rotated butadiene about C2–C3 to s-cis, placed the ethylene bond parallel to C1–C4, and varied its roll and approach angle. MMFF94 relaxed each placement with interfragment interactions and both forming distances restrained. The script selected a same-face approach with an s-cis diene and a mirror plane exchanging the two forming pairs, then set both distances exactly. All 200 placements converged and met the shape checks. Placement 94 had the lowest restrained energy. In the written coordinates both distances are 2.250000 Å, and the shortest other nonbonded contact is H11···H12 at 1.847255 Å. [Guess record](ts_guess.json)

## Files

| File | What it is |
|---|---|
| `plan.json`, `states.csv`, `changes.csv` | The plan, state-to-job assignments and energy differences. |
| `make_drawing.py`, `diels-alder.cdxml`, `structures.json` | Drawing generator, drawing and mapped structure request. |
| `readback/`, `prepared/` | Redrawn structures, facts, candidates and preparation records. |
| `but_c1.xyz`, `eth.xyz`, `chx_c1.xyz` | Selected minimum starting structures. |
| `build_ts_guess.py`, `ts_guess.xyz`, `ts_guess.json` | Guess generator, coordinates and measurements. |
| `rehearsal-site.toml` | Simulated site with the resources for this plan. |

## Rehearse it offline

From the repository root, choose a new project folder outside the checkout. These commands create the project, build the plan packet and show the first inputs:

```text
python dft project init --project "../diels-alder rehearsal" --plan examples/diels-alder/plan.json --site examples/diels-alder/rehearsal-site.toml
python dft review packet --project "../diels-alder rehearsal" --plan
python dft next --project "../diels-alder rehearsal"
python dft job show --project "../diels-alder rehearsal" --job but_c1
python dft job show --project "../diels-alder rehearsal" --job eth
python dft job show --project "../diels-alder rehearsal" --job chx_c1
python dft job show --project "../diels-alder rehearsal" --job guess
```

The packet includes the drawing, facts and preparation records. The four inputs are ready for submission on an approved live site. The simulator requires a pinned replay log to accept a job. There are no Gaussian logs for this reaction, so the offline rehearsal ends at the input previews.

## Limits of this example

Gas phase, one concerted closed-shell path. Each separate molecule uses the ideal-gas standard state at 1 atm and 298.15 K. The free-energy barrier from separated reactants includes the entropy cost of bringing two molecules together and would differ at another standard state. The encounter complex is weakly held, and both end minima are expected to need the repair described in step 4. Published values for comparison are in [literature values](../../docs/REFERENCE-VALUES.md#butadiene-and-ethylene).

Gaussian's printed symmetry number is used as printed. The report warns when it differs from the expected number. The expected values are 2 for butadiene, 4 for ethylene, 2 for cyclohexene, 1 for the transition state and 1 for the complex.
