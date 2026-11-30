**Prepared for a first cluster run.** The drawing, starting structures and plan are ready for review. There are no Gaussian logs or measured barriers for this example.

# Chloride substitution at bromomethane with tetramethylammonium as counterion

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
2. Freeze the two reacting distances in each guess, then release both for the transition-state search. Check the N7–Cl2 and N7–Br3 windows at the guess, transition state and single point. The bridging windows are 3.2–4.6 and 3.6–5.2 Å. The chloride-end windows are 3.0–4.4 and 6.0–8.0 Å.
3. After transition-state review, run each IRC in both directions. After IRC review, optimise the complex at each end. Check its bonds against the drawn associated reactants or products. The single point on each end minimum waits for review.
4. Measure each connected barrier from tetramethylammonium chloride plus bromomethane. Compare placements only when both paths connect. From the same states compute the reaction energy, the two salt association energies, the reaction energy for free-anion exchange, and the barriers between each pair of connected complexes.

The three hydrogens on C1 swing through the plane of the carbon as it inverts, and in the lead's check one of them carries about a quarter of the motion along the reaction coordinate. They are core atoms. They are not on the list of hydrogens checked for transfer, because that check allows one atom at most 0.15 of the motion and these would exceed it without any transfer taking place. The twelve hydrogens of the cation are on the list. The spectators are the nitrogen and the methyl groups of the cation that point away from the halogens; the methyl groups that touch a halide follow it a little and are left unassigned.

## Method

`m062x-631gd-6311pgdp-gas-tight`, revision 2, with harmonic and quasi-harmonic free energies.

The calculation is in the gas phase because the method menu has no solvent entry yet. For an ion pair that is a real limit: in a polar solvent the ions are partly or fully separated, and the gas-phase ion pair is bound far more strongly than any ion pair in solution. The barrier given here is the barrier of the associated ion pair in the gas phase. The separated ions appear only as an ion-pairing energy, which the report labels as a gas-phase number.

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

`build_ts_guess.py` reads those two saved coordinate sets and moves only Cl2 and Br3 along their original C1–halogen axes. The guess records give the targets, distances before and after, placement angle, two nitrogen–halogen distances and shortest other nonbonded contact.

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

The harmonic free energy of the transition state contains several modes below 20 cm-1 from the loosely held cation. Such modes make the harmonic entropy large and uncertain. The quasi-harmonic value printed beside each free energy is the one to read first here, and the difference between the two is a measure of this uncertainty.

Only the substitution at bromomethane is computed. A tetramethylammonium halide can also react with itself, the halide attacking a methyl group of the cation to give trimethylamine and a methyl halide; that pathway is not computed.

A species of one atom is new in this example. Its single-point log has never been read by this tool, because no such log existed when the reader was written. The first live run tests it.

Experiment for comparison: halide exchange between tetraethylammonium chloride and alkyl bromides was measured in dimethylformamide by Cook and Parker (J. Chem. Soc. B, 1968, 142–148). That is another cation in a polar solvent; no number from it is used here.
