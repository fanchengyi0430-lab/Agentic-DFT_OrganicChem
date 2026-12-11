# Chloride substitution at bromomethane with tetramethylammonium as counterion

**On 2 December 2026 the fourth cluster run of this example went from the user's approval to a reviewed report with nobody acting on it, and passed the cluster test.** The bridging pathway is connected. Its barrier is 25.53 kcal/mol from tetramethylammonium chloride and bromomethane, and the reaction free energy is −3.31 kcal/mol. The chloride-end placement gave no transition state: its held guess reached the step limit and the lead closed the search, so the effect of cation placement is unresolved. Three earlier runs on 1 and 2 December each stopped short. An end minimum of the bridging path did not converge in the first two, and the table review of the third disagreed over one row label. [Cluster test record](../../docs/releases/2026-12-01-after-release-1.md#ion-pair-substitution)

## What the run verified

The free ions, both methyl halides and both salts passed. For the bridging placement the transition state had one imaginary mode at 459.8i cm⁻¹, with C–Cl at 2.361 Å and C–Br at 2.408 Å. Both directions of the reaction path passed on a half-step retry. The reactant end gave a minimum with 63 real vibrations, the lowest at 41.8 cm⁻¹. The product end stopped at its step limit, and a restart from its lowest-energy step gave a minimum whose lowest vibration is 22.7 cm⁻¹. The configured reviewer agreed at the transition state, the reaction path, both end minima and the energy table.

| Difference between verified states, gas phase at 298.15 K and 1 atm | Harmonic ΔG (kcal/mol) | Quasi-harmonic ΔG (kcal/mol) |
|---|---:|---:|
| Tetramethylammonium chloride + bromomethane → bridging transition state | 25.53 | 26.32 |
| Bridging reactant complex → bridging transition state | 24.53 | 24.24 |
| Bridging reactant complex relative to tetramethylammonium chloride + bromomethane | +1.00 | +2.08 |
| Tetramethylammonium chloride + bromomethane → tetramethylammonium bromide + chloromethane | −3.31 | −3.31 |
| Bridging product complex relative to tetramethylammonium bromide + chloromethane | +0.23 | +1.68 |
| Chloride + bromomethane → bromide + chloromethane | −8.35 | −8.35 |
| Association of tetramethylammonium with chloride | −89.07 | −89.05 |
| Association of tetramethylammonium with bromide | −84.02 | −84.00 |

Both complexes lie above their separated partners in free energy. The report therefore measures the barrier from the separated ion pair and bromomethane and prints the value from the complex beside it. Between the two complexes ΔG is −4.08 kcal/mol harmonic and −3.70 quasi-harmonic.

## Where the two searches stopped

- **Bridging placement.** The end minima lie on a flat surface, and the optimiser took a different course in each run. In the first run the reactant end cycled between two points 0.17 kcal/mol apart until the step limit at 138. In the second the product end stopped at its limit. In the third both converged at the first attempt. In the fourth the product end ran to 138 steps with a large excursion. The lead restarted it from its lowest-energy step with fresh force constants (`lowest_step` in the recovery table), and the restart converged.
- **Chloride-end placement.** In the first three runs the guess froze only the C–Cl and C–Br distances, and the cation slid to the bridging position inside the guess. In the first run N···Br fell from 6.51 to 3.82 Å. The revised plan freezes N7–Br3 at 6.51 Å in the guess as well. In the fourth run that distance held, but the optimisation alternated between points 0.6 kcal/mol apart and did not converge in its 100 steps. The recovery table has the lead close a frozen-distance job at its limit, so the transition-state search for this placement has not run on the cluster. Whether a transition state exists with the cation at the chloride end is still open at this level. On 3 December 2026 the user decided to keep this placement in the example as it stands. It shows how the lead closes a branch and how the report leaves that step without a barrier. A study of this placement would need a better start for the held guess.

## The question

What is the free-energy barrier of the substitution of bromide by chloride at bromomethane when the chloride arrives as its tetramethylammonium ion pair, does the position of the cation in the transition state matter, and what are the reaction free energy and the ion-pairing free energies, in the gas phase at 298.15 K and 1 atm?

## Atom numbers

The substitution forms C1–Cl2 and breaks C1–Br3. H4–H6 stay on C1. N7, the four carbons C8–C11 and their twelve hydrogens are present in every transition structure and IRC-end complex. Each IRC-end minimum must retain the molecular graphs on its intended side.

| Separate species | Local positions in the XYZ | Corresponding pathway positions |
|---|---|---|
| Chloride or bromide | Halide 1 | Cl2 or Br3 |
| Bromomethane or chloromethane | C1, halogen 2, H3–H5 | C1, Br3 or Cl2, H4–H6 |
| Tetramethylammonium | N1, C2–C5, H6–H17 | N7, C8–C11, H12–H23 |
| Either ion pair | Halide 1, N2, C3–C6, H7–H18 | Cl2 or Br3, N7, C8–C11, H12–H23 |

H12–H14 are on C8, H15–H17 on C9, H18–H20 on C10 and H21–H23 on C11.

## The structures and where each came from

The drawing shows both salts as charged fragments and each methyl halide as a neutral molecule. The mapped request groups the cation and halide of each salt and also reads the free ions separately. All species are closed-shell singlets. [ChemDraw drawing](ion-pair.cdxml) · [Structure read-back](readback/readback.md)

| Species | Origin | Source |
|---|---|---|
| Free chloride, bromide and tetramethylammonium | user-drawn | Fragments 20, 70 and 10 |
| Bromomethane and chloromethane | user-drawn | Fragments 30 and 80 |
| Tetramethylammonium chloride and bromide | user-drawn | Fragments 10 + 20 and 60 + 70 |
| Bridging transition structure | literature | Harder, Streitwieser, Petty and Schleyer, J. Am. Chem. Soc. 1995, 117, 3253–3259, describe bending and bridging for alkali-metal halides. The workstation geometry is the lead's. |
| Chloride-end transition structure | agent-proposed | The lead proposed a second placement with the cation beyond the chloride. |
| Reactant and product complexes of both paths | agent-proposed | Each starts at its own IRC end, identified by the changes in both reacting distances. |

## The steps

1. Compute large-basis single points for the two free halides. Optimise the other five drawn species, check their frequencies and compute single points at the qualified minima.
2. Freeze the two reacting distances in each guess. The chloride-end guess also freezes N7–Br3 at 6.51 Å, which holds the cation at the chloride end. Release every frozen distance for the transition-state search. Check the N7–Cl2 and N7–Br3 windows at the guess, transition state and single point. The bridging windows are 3.2–4.6 and 3.6–5.2 Å. The chloride-end windows are 3.0–4.4 and 6.0–8.0 Å.
3. After transition-state review, run each IRC in both directions. After IRC review, optimise the complex at each end. Check its bonds against the drawn associated reactants or products. The single point on each end minimum waits for review.
4. Measure each connected barrier from tetramethylammonium chloride plus bromomethane. Compare placements only when both paths connect. From the same states compute the reaction energy, the two salt association energies, the reaction energy for free-anion exchange, and the barriers between each pair of connected complexes.

The three hydrogens on C1 swing through the plane of the carbon as it inverts, and in the lead's check one of them carries about a quarter of the motion along the reaction coordinate. They are core atoms. They are not on the list of hydrogens checked for transfer, because that check allows one atom at most 0.15 of the motion and these would exceed it without any transfer taking place. The twelve hydrogens of the cation are on the list. The spectators are the nitrogen and the methyl groups of the cation that point away from the halogens; the methyl groups that touch a halide follow it a little and are left unassigned. A methyl group points away when its carbon is more than 3.6 Å from both halogens in the starting structure. That gives C9 and C11 in the bridging guess and C11 alone in the chloride-end guess, where three methyl groups lie against the chloride.

## Method

`m062x-631gd-6311pgdp-gas-tight`, revision 2, with harmonic and quasi-harmonic free energies.

The calculation is in the gas phase because the method menu has no solvent entry yet. For an ion pair that is a real limit: in a polar solvent the ions are partly or fully separated, and the gas-phase ion pair is bound far more strongly than any ion pair in solution. The plan measures a connected barrier from the associated ion pair and bromomethane. The report labels each ion-pairing energy as a gas-phase number.

The geometries and frequencies use 6-31G(d), which has no diffuse functions. For anions that is a known weakness; the single points, with 6-311+G(d,p), have them.

## Cost

The 30 first attempts request 8 cores, 8 GB for Gaussian and 10 GB from Slurm. The planned limits sum to 2,140 minutes. The five-minute margin on each reservation adds 150 minutes, giving **305⅓ core-hours against a cap of 400**.

| Jobs | Planned minutes | Ceiling in minutes |
|---|---:|---:|
| Single points and methyl halide minima | 20 | 20 |
| Tetramethylammonium minimum | 40 | 40 |
| Salt minima | 60 | 120 |
| Frozen guesses and transition states | 120 | 240 |
| IRC directions | 180 | 360 |
| IRC-end minima | 120 | 240 |

The bridging guess and transition-state rungs allow three and four attempts (180,000 and 240,000 core-seconds). Both chloride-end rungs allow two (120,000 core-seconds each). Each end minimum allows eight attempts, subject to the project cap.

## How the starting structures were made

Gaussian keeps the point group of its input and prints the rotational symmetry number that belongs to it, and the tool uses the printed number. A force-field shape with no symmetry would give 1 where 12 or 3 is right, which is an error of RT ln 3 = 0.65 kcal/mol in the barrier.

`build_structures.py` places each free halide at the origin, builds the tetrahedral cation with symmetry number 12 and builds both salts and methyl halides with threefold symmetry. Each preparation record checks the point-group operations on the coordinates rounded to eight decimals. The named XYZ files are byte copies of the corresponding seeds. Each preparation folder also contains the single symmetry-built candidate and selected seed in mapped SDF format.

Both transition-state guesses come from searches the lead ran on a workstation with another program (M06-2X/def2-SVP, gas phase) before any cluster time was planned. The bridging search ended at a transition state with one imaginary frequency. The chloride-end search did not: the cation left the chloride end and slid towards the bridging position. The plan runs both searches at the cluster level all the same, with windows on the two nitrogen-halogen distances that tell the positions apart, so that the tool reports what happens.

The workstation program was ORCA. It used def2-SVP because its 6-31G(d) basis does not cover bromine. The bridging structure had a 449i cm⁻¹ mode and real modes at 5, 6 and 10 cm⁻¹. C1–Cl2 and C1–Br3 were 2.31 and 2.47 Å, the Cl2–C1–Br3 angle was 158°, and N7–Cl2 and N7–Br3 were 3.81 and 4.42 Å. The chloride-end search reached 2.19 and 2.60 Å at the reacting bonds, with N7–Br3 at 6.5 Å. A second negative curvature appeared before the cation slid towards the bromide. A third start at the bromide end moved to bridging while the reacting distances were still frozen.

After the plan was revised, the lead checked the held guess the same way (workstation, M06-2X/def2-SVP, not a cluster result). With N7–Br3 frozen at 6.51 Å beside the two reacting distances, the guess converged in 17 steps with one imaginary mode at 395i cm⁻¹ and N7–Cl2 at 3.67 Å. Released from there, the transition-state search moved the cation to the bridging position within about 40 steps and converged at C1–Cl2 2.31, C1–Br3 2.48, N7–Cl2 3.80 and N7–Br3 4.45 Å, which is the bridging arrangement, 7.5 kcal/mol lower in electronic energy than the held guess. Its frequencies have the substitution mode at 444i cm⁻¹ and a second, small imaginary mode at 37i cm⁻¹, which the lead did not follow. At that level the search found no transition state with the cation at the chloride end. The cluster run went differently. With Gaussian at M06-2X/6-31G(d) the held guess did not converge in 100 steps, so the released search did not run.

`build_ts_guess.py` reads those two saved coordinate sets and moves Cl2 and Br3 along their original C1–halogen axes. For the chloride-end guess it also moves the cation as a rigid body by 0.0002 Å along the line from Br3 to N7, so that the distance the guess freezes is 6.51 Å. The guess records give the targets, distances before and after, placement angle, two nitrogen–halogen distances and shortest other nonbonded contact, and for the chloride-end guess the held distance and the shift.

```text
python examples/ion-pair/make_drawing.py
python dft structures read --request examples/ion-pair/structures.json --output NEW_READBACK
python examples/ion-pair/build_structures.py NEW_SEEDS
python examples/ion-pair/build_ts_guess.py NEW_GUESSES
```

## Files

| File | What it contains |
|---|---|
| `plan.json`, `states.csv`, `changes.csv` | Species, jobs, energy assignments and comparisons |
| `make_drawing.py`, `ion-pair.cdxml`, `structures.json`, `readback/` | The charged fragments, mapped request, numbered pictures and read-back |
| `build_structures.py`, `prepared/`, seven named minimum or free-ion XYZ files | Symmetry-built geometries and preparation records |
| `lead_search_*.xyz`, `build_ts_guess.py`, `ts_guess_*.xyz`, `ts_guess_*.xyz.json` | Workstation coordinates, generator, frozen guesses and measurements |
| `rehearsal-site.toml` | Simulated site and reservation margin |

## Rehearse it offline

Use a fresh project folder outside the checkout.

```text
python dft plan check --file examples/ion-pair/plan.json --site examples/ion-pair/rehearsal-site.toml
python dft project init --project "../ion-pair rehearsal" --plan examples/ion-pair/plan.json --site examples/ion-pair/rehearsal-site.toml
python dft review packet --project "../ion-pair rehearsal" --plan
python dft next --project "../ion-pair rehearsal"
python dft job show --project "../ion-pair rehearsal" --job cl_sp
```

The nine ready inputs are `cl_sp`, `br_sp`, `nme4`, `mebr`, `mecl`, `nme4cl`, `nme4br`, `guess_bridge` and `guess_cl_end`. Each can be previewed with `job show`. The offline rehearsal ends there.

## Limits of this example

The workstation bridging guess had modes below 20 cm⁻¹. At the verified cluster transition state the lowest real vibration was 52.5 cm⁻¹. Soft modes of the loosely held cation make the harmonic entropy uncertain. The report prints quasi-harmonic values alongside the harmonic free energies to show their sensitivity to those modes.

Only the substitution at bromomethane is computed. A tetramethylammonium halide can also react with itself, the halide attacking a methyl group of the cation to give trimethylamine and a methyl halide; that pathway is not computed.

A species of one atom first ran on the cluster in this example. The single-point checks passed for free chloride and bromide, and the report used ideal-gas translational thermal terms for each.

Experiment for comparison: halide exchange between tetraethylammonium chloride and alkyl bromides was measured in dimethylformamide by Cook and Parker (J. Chem. Soc. B, 1968, 142–148). That is another cation in a polar solvent; no number from it is used here. See [literature values](../../docs/REFERENCE-VALUES.md#chloride-and-bromomethane).
