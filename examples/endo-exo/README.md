# Endo and exo Diels–Alder additions of cyclopentadiene to maleic anhydride

**Three cluster runs on 2 and 3 December 2026. The third connected both pathways: from cyclopentadiene + maleic anhydride the endo barrier is 18.90 kcal/mol and the exo barrier 20.91 kcal/mol.** In the first run both transition states, both reaction paths and all four end minima passed at their first attempt, and the reviewer agreed at every job checkpoint. The check of cyclopentadiene stopped on a defect of the log reader, which is corrected since. Every barrier of this plan is measured from cyclopentadiene + maleic anhydride, so that run gave none. After the user closed that branch, the report gave the exo transition state 2.00 kcal/mol above the endo one in free energy, and barriers of 16.47 (endo) and 17.88 (exo) kcal/mol from the two reactant complexes. The table review disagreed with the report’s wording that the steps “are not connected”: both paths are connected, and only the reference is missing. A second run the same day passed every job it submitted, cyclopentadiene included. The reviewer disagreed at the checkpoint of the endo reactant-end minimum, and the user closed that branch. The reviewed table of that run gives the exo barrier, 20.91 kcal/mol from cyclopentadiene + maleic anhydride, and the exo reaction free energy, −15.50 kcal/mol. The endo transition state lies 2.00 kcal/mol below the exo one, a difference of verified states that the table of that run marked unresolved because its endo step was not complete. A third run from 2 to 3 December passed all 26 jobs at the first attempt with nobody acting from the approval to the reviewed report. Every review was AGREE, the endo reactant-end checkpoint included. The user counted that run as passed, so the example has passed its cluster test. [Cluster tests after release 1](../../docs/releases/2026-12-01-after-release-1.md)

## What the third run gave

Gas phase, 298.15 K and 1 atm, kcal/mol, from cyclopentadiene + maleic anhydride unless a row says otherwise. All 13 states are verified and both steps are connected.

| Difference | ΔE | ΔH | ΔG harmonic | ΔG quasi-harmonic |
|---|---:|---:|---:|---:|
| Endo transition state | 4.52 | 5.58 | **18.90** | 19.10 |
| Exo transition state | 6.51 | 7.64 | **20.91** | 21.07 |
| Exo transition state minus endo transition state | 1.98 | 2.06 | **2.00** | 1.98 |
| Endo adduct | −32.90 | −29.31 | **−15.18** | −14.92 |
| Exo adduct | −33.42 | −29.76 | **−15.50** | −15.35 |
| Exo adduct minus endo adduct | −0.52 | −0.44 | −0.32 | −0.43 |
| Endo reactant complex | −8.40 | −7.19 | 2.43 | 3.49 |
| Exo reactant complex | −7.16 | −6.00 | 3.02 | 4.45 |
| Endo transition state from its reactant complex | 12.92 | 12.77 | 16.47 | 15.61 |
| Exo transition state from its reactant complex | 13.67 | 13.63 | 17.88 | 16.62 |

The endo transition state is the lower one by 2.00 kcal/mol, and the exo adduct is the more stable one by 0.32 kcal/mol. The report states the sensitivity beside the difference. If both additions were irreversible and the difference exact, the endo adduct would form about 29 times as fast as the exo adduct at 298.15 K. A change of 0.5 kcal/mol in the difference changes that ratio by a factor of about 2.3, and this level of theory has not been validated for differences this small. In all three runs every end minimum converged to a minimum at its first attempt, so `follow_imaginary` was not needed. All four reaction-path directions ended at Gaussian's corrector limit and passed the path rule on their completed points.

## The question

What are the free-energy barriers of the endo and the exo Diels–Alder additions of cyclopentadiene to maleic anhydride, which of the two is lower and by how much, and what are the two reaction free energies, measured from the separated reactants, in the gas phase at 298.15 K and 1 atm?

## Atom numbers

C1=C2–C3=C4 follows the diene in ring order. C5 is the methylene bridge between C4 and C1. C6 and C7 are the anhydride alkene carbons beside C1 and C4 respectively. The carbonyl on C6 is C8=O9 and the one on C7 is C10=O11. O12 joins the carbonyl carbons. Both adducts, transition states and complexes use the same twenty positions.

| Step atom | Step hydrogen(s) | Local atom and hydrogen(s) in the separate reactant |
|---|---|---|
| C1, C2, C3, C4 | H13, H14, H15, H16 respectively | cyclopentadiene C1–C4 with H6–H9 respectively |
| C5 | H17, H18 | cyclopentadiene C5 with H10, H11 |
| C6, C7 | H19, H20 respectively | maleic anhydride C1, C2 with H8, H9 respectively |
| C8, O9, C10, O11, O12 | — | maleic anhydride C3, O4, C5, O6, O7 |

Both steps form C1–C6 and C4–C7. C1–C2, C3–C4 and C6–C7 change from double to single. C2–C3 changes from single to double. Every hydrogen stays on its carbon.

## The structures and where each came from

The wedges on the two drawn adducts specify the approaches. The read-back shows the numbered structures, stereocentres and bond changes for review. [ChemDraw drawing](endo-exo.cdxml) · [Structure read-back](readback/readback.md)

| Species | Origin | Source |
|---|---|---|
| Cyclopentadiene, C5H6 | user-drawn | fragment 10 |
| Maleic anhydride, C4H2O3 | user-drawn | fragment 40 |
| Endo and exo adducts, C9H8O3 | user-drawn | fragments 70 and 110 respectively |
| Endo and exo transition states, C9H8O3 | literature | The concerted approaches described by Alder and Stein's endo rule. The lead made both frozen-distance guesses. |
| Endo and exo reactant complexes, C9H8O3 | agent-proposed | Each reactant-side IRC end supplies its own starting geometry, with the two molecules alongside each other. |

All eight species are neutral singlets.

## The steps

1. Optimise the two rigid reactants and the lowest force-field shape of each drawn adduct, with frequencies. Compute a single point for each qualified minimum.
2. On each path, optimise the guess with C1–C6 and C4–C7 frozen at 2.20 Å, then release both distances for the transition-state optimisation. The imaginary mode must move both pairs together. C1–C7 and H13, H16–H20 are the core. Both CH2 hydrogens belong there because the bridge rocks as C1 and C4 pyramidalise. H14, H15 and the anhydride group C8/O9/C10/O11/O12 are the three spectators. Check all eight hydrogens for transfer.
3. Check the bridge C5 and the mean position of the carbonyl carbons C8 and C10 against the plane fitted to C1/C4/C6/C7. They must lie on opposite sides for endo and on the same side for exo. The complexes have no such descriptor. Give each qualified transition state its single point. After review, follow the IRC in both directions and identify each end by the changes in the forming distances.
4. After review of each IRC pair, optimise both ends with frequencies. Verify the separated molecular graphs in the complex and the bonds and stereo descriptor of the adduct. Both paths retain the mirror plane of their transition state, so either end may first optimise to a saddle point for another motion. The lead then follows the imaginary mode to the minimum (recipe `follow_imaginary`), so each end minimum may take two or three attempts. The plan allows eight attempts for each complex minimum and five for each adduct end minimum. The four end single points each wait for review of their own minimum.
5. Use the sum of the two separated reactant free energies for both forward barriers. Give their difference once both paths are connected. On each path use the lower of the independently prepared and IRC-end adducts once both qualify. Give the reaction free energies, the energies of the complexes relative to the reactants and the forward and reverse barriers between the connected states.

## Method

`m062x-631gd-6311pgdp-gas-tight`, revision 2, with harmonic and quasi-harmonic free energies.

Cyclopentadiene, maleic anhydride, the two transition states and the two adducts are neutral, closed-shell, main-group species of at most 20 atoms in the gas phase, which is the class this protocol entry admits. M06-2X with a 6-31G(d) geometry and a 6-311+G(d,p) single point is a level in common use for barriers of pericyclic reactions of organic molecules, and it is the level whose job inputs and checks this tool was built and tested with. The question turns on the difference between two barriers, which is expected to be a few kcal/mol or less: the entry is a pilot entry, its accuracy for a difference this small has not been validated here, and the report says so beside the difference. Only the two concerted, closed-shell paths are computed.

## Cost

Each job requests 8 cores, 8 GB for Gaussian and 10 GB from Slurm. The 26 first attempts reserve 1,670 minutes on 8 cores, or **222⅔ core-hours**, including the rehearsal site's five-minute margin on each reservation. The cap is 300 core-hours including retries.

| Job | Planned minutes | Ceiling when extended |
|---|---:|---:|
| Reactant minima and all single points | 20 | 20 |
| Independently prepared adduct minima | 40 | 40 |
| Frozen guesses and transition states | 60 | 120 |
| Each IRC direction | 180 | 360 |
| Reactant-complex end minima | 90 | 180 |
| Adduct end minima | 40 | 80 |

Each path has two search rungs. Each rung allows three attempts and 93,600 core-seconds, equal to three full 65-minute reservations on 8 cores.

## How the starting structures were made

From the repository root with the structures extra installed, use fresh output folders. The guess generator reads the reactant seeds in this example's `prepared/` folder.

```text
python examples/endo-exo/make_drawing.py
python dft structures read --request examples/endo-exo/structures.json --output NEW_READBACK
python dft structures prepare --request examples/endo-exo/structures.json --output NEW_PREPARED
python examples/endo-exo/build_ts_guess.py NEW_GUESSES
```

ETKDGv3 requested 30 embeddings per molecule with repository seed 20261113. MMFF94 selected candidate 0 for each reactant and candidate 1 for each adduct. Each named minimum XYZ is a byte copy of its `prepared/ID/seed.xyz`. The starting geometries of cyclopentadiene and maleic anhydride are exactly C2v-symmetric: structure preparation makes a seed exact when the force field leaves it symmetric to within 0.005 Å and the symmetry includes a rotation axis.

For the guesses the lead aligned the anhydride alkene parallel to C1–C4 and varied its roll and approach angle above the diene. All 200 seeded placements converged under MMFF94 with interfragment interactions and both forming distances restrained. Of the qualifying approaches, 102 were endo and 97 exo. The lowest force-field energy within each group selected placement 23 for endo and 103 for exo. The script then set both forming distances to 2.200000 Å. The maximum deviations upon reflection are 0.000018 Å for endo and 0.000006 Å for exo. The shortest other nonbonded contact is H17···H18 in each, 1.768445 Å and 1.760641 Å respectively. [Endo guess record](ts_guess_endo.json) · [Exo guess record](ts_guess_exo.json)

## Files

| File | What it contains |
|---|---|
| `plan.json`, `states.csv`, `changes.csv` | Job plan, assignment of energies to states and comparisons |
| `make_drawing.py`, `endo-exo.cdxml`, `structures.json` | Drawing generator, drawing and mapped request for both additions |
| `readback/`, `prepared/` | Redrawn structures, mapped facts, candidates and selection records |
| `cpd.xyz`, `ma.xyz`, `endo_c1.xyz`, `exo_c1.xyz` | Selected minimum starting geometries |
| `build_ts_guess.py`, `ts_guess_endo.xyz`, `ts_guess_exo.xyz`, and their JSON records | Guess generator, starting coordinates and shape checks |
| `rehearsal-site.toml` | Simulated site for this plan |

## Rehearse it offline

From the repository root, use a fresh project folder outside the checkout.

```text
python dft project init --project "../endo-exo rehearsal" --plan examples/endo-exo/plan.json --site examples/endo-exo/rehearsal-site.toml
python dft review packet --project "../endo-exo rehearsal" --plan
python dft next --project "../endo-exo rehearsal"
python dft job show --project "../endo-exo rehearsal" --job cpd
python dft job show --project "../endo-exo rehearsal" --job ma
python dft job show --project "../endo-exo rehearsal" --job endo_c1
python dft job show --project "../endo-exo rehearsal" --job exo_c1
python dft job show --project "../endo-exo rehearsal" --job guess_endo
python dft job show --project "../endo-exo rehearsal" --job guess_exo
```

The packet includes the drawing, structure facts and preparation records. These six inputs are ready for submission on an approved live site. Offline the simulator needs a pinned replay log to submit, so this rehearsal ends at the input previews.

## Limits of this example

The calculation is in the gas phase. The experiment is usually run in solution. Only the two concerted, closed-shell paths are computed. Each separate molecule uses the ideal-gas standard state at 1 atm and 298.15 K, so the barriers include the entropy cost of bringing the reactants together. The answer turns on a small difference between two computed barriers. A difference of 1 kcal/mol or less should be read as “too close to call at this level”. Published values for comparison are in [literature values](../../docs/REFERENCE-VALUES.md#cyclopentadiene-and-maleic-anhydride).

The textbook expectation is that the endo adduct forms faster and the exo adduct is more stable. It is given for comparison and was not used to choose anything. Gaussian's printed symmetry number is used for the energies. The expected numbers are 2 for each separate reactant and 1 for all six combined species.
