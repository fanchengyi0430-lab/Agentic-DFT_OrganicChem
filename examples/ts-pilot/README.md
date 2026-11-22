# Claisen transition-state pilot

**Status: run once on a real cluster on 21 November 2026; the transition state is not yet verified.** Eleven of the nineteen jobs ran and passed. The transition-state search was held, the tool could not then make the retry this plan provides for, and that defect has been repaired. See [what the first run showed](#what-the-first-run-showed). This folder holds the plan and the starting structures for the first transition-state example: the Claisen rearrangement of allyl vinyl ether to 4-pentenal through the chair transition state. It is the worked example for the [lead instructions](../../agents/lead.md).

## The question

What are the free-energy barrier and the reaction free energy of the rearrangement in the gas phase at 298.15 K and 1 atm?

## Atom numbers

Every structure in this example uses the same 14 atoms in the same order, so a bond can be named by two numbers.

| Number | Atom | In allyl vinyl ether | In 4-pentenal |
|---|---|---|---|
| 1 | C | vinyl CH2= | CH2 next to the aldehyde |
| 2 | C | vinyl =CH–O | aldehyde CH=O |
| 3 | O | ether oxygen | aldehyde oxygen |
| 4 | C | allyl O–CH2 | alkene =CH2 |
| 5 | C | allyl –CH= | alkene –CH= |
| 6 | C | allyl =CH2 | CH2 next to the alkene |
| 7, 8 | H | on C1 | on C1 |
| 9 | H | on C2 | on C2 |
| 10, 11 | H | on C4 | on C4 |
| 12 | H | on C5 | on C5 |
| 13, 14 | H | on C6 | on C6 |

The rearrangement breaks the O3–C4 bond and forms the C1–C6 bond. Four other bonds change order: C1–C2 and C5–C6 go from double to single, C2–O3 and C4–C5 from single to double. No hydrogen changes its carbon.

## The structures and where each came from

The [structure read-back](readback/readback.md) shows the redrawn picture of each structure with its formula, charge and multiplicity. Check it before approving the plan.

| Species | Origin | Supplied by |
|---|---|---|
| Allyl vinyl ether, C5H8O, neutral singlet | user-described | the user, by naming the reaction |
| 4-Pentenal, C5H8O, neutral singlet | literature | the agent, as the product of the named reaction |
| Chair transition state | literature | the agent; the two starting distances are the agent's own |

Literature: L. Claisen, *Ber. Dtsch. Chem. Ges.* **1912**, *45*, 3157 (the reaction). F. W. Schuler and G. W. Murphy, *J. Am. Chem. Soc.* **1950**, *72*, 3155 (gas-phase kinetics of this ether). R. L. Vance, N. G. Rondan, K. N. Houk, F. Jensen, W. T. Borden, A. Komornicki and E. Wimmer, *J. Am. Chem. Soc.* **1988**, *110*, 2314 (chair and boat transition structures). The measured activation energy is usually quoted as close to 30 kcal/mol; read the 1950 paper before citing a number. It is context for the reader, not a pass mark for the calculation. Only the 1950 citation was checked against a bibliographic record while this example was prepared; check the other two before citing them.

## The steps

Nineteen jobs. Each is checked by the rule file for its kind before anything that depends on it may start.

1. **Shape check.** Two starting shapes of allyl vinyl ether and three of 4-pentenal, the lowest ones from a force-field screen, are each optimised with frequencies and then given a single point. This is a check on the reference shapes, not a conformer search.
2. **Frozen-distance guess.** A chair-shaped structure with C1–C6 held at 2.30 Å and O3–C4 held at 1.90 Å. Everything else is optimised and the frequencies are computed. The check requires one imaginary mode that moves those two pairs in opposite senses.
3. **Transition state.** Optimised from the guess with nothing frozen, with frequencies. The check requires exactly one imaginary mode along the two reacting pairs. Up to three attempts. The second and third may use the smaller-step and then the `NoEigenTest` routes of the recovery table, each by a recorded decision.
4. **IRC, both directions**, from the transition state's checkpoint, after a fresh reviewer has looked at the transition state.
5. **Two end minima.** The last structure on each side is optimised with frequencies, after the reviewer has looked at the IRC. One must be allyl vinyl ether and the other 4-pentenal.
6. **Single points** on the transition state and both end minima.
7. **Energies, report and diagram**, after the reviewer has looked at the energy table.

The diagram shows the connected step: the reactant shape the IRC reaches, the transition state and the product shape the IRC reaches. The energy table also gives the barrier measured from the lowest reactant shape found, and the reaction energy between the lowest shapes found on each side. Two of its rows use only the shapes from the shape check, so a run that stops before the IRC still reports a reaction energy.

If the transition state is not found and verified within its attempts, the report says so, gives no barrier, and carries the lead's assessment of whether a further search is worth its cost. A scan-based search would need a new plan.

For the check of the imaginary mode the plan names twelve atoms as the reacting core: the six ring atoms, and the six hydrogens on C1, C4 and C6, because those three carbons change between planar and tetrahedral as the bonds change. H9 and H12 are left out.

## Method

`m062x-631gd-6311pgdp-gas-tight`, revision 1: M06-2X/6-31G(d) for geometries and frequencies with tight optimisation and an ultrafine grid, M06-2X/6-311+G(d,p) single points, gas phase. The protocol's free energies are the plain harmonic ones. The report prints a quasi-harmonic value beside each for comparison and never in its place. These are the levels and routes that the repository's job inputs and checks were ported with, which is why they were chosen for the first transition-state run. The protocol entry is a pilot entry awaiting review by a computational chemist.

## Cost

Each job asks for 8 cores, 8 GB for Gaussian and 10 GB from the scheduler. Time limits: 20 minutes for a minimum and for the guess, 30 for the transition state, 90 for each IRC direction, 10 for a single point.

- If every job ran once to its full time limit: 60 core-hours (8 cores × 450 minutes). A site that adds a margin to each job reserves more: with 5 minutes per job, about 73.
- Expected use: about 10 core-hours. In the first run a minimum took about 100 seconds on 8 cores, the frozen-distance guess about 2 minutes and a single point about 15 seconds; eleven jobs and one failed attempt used 1.7 core-hours. The IRC has not run yet and its time is the least certain part.
- Proposed hard cap: 100 core-hours, confirmed by the user at approval.

Every job may be tried up to three times, but three tries of everything would not fit under the cap. The cap is the limit that binds: a retry is admitted only while its full reservation still fits.

## How the starting structures were made

All of them are force-field geometries. None is a computed result.

| File | Made by | Choice |
|---|---|---|
| `ave_c1.xyz` | `dft structures prepare` | lowest force-field shape of allyl vinyl ether (candidate 8) |
| `ave_c2.xyz` | `dft structures prepare` | next distinct shape, 0.37 kcal/mol higher in the force field (candidate 12) |
| `pent_c1.xyz` | `dft structures prepare` | lowest force-field shape of 4-pentenal (candidate 1) |
| `pent_c2.xyz` | `dft structures prepare` | 0.17 kcal/mol higher (candidate 13) |
| `pent_c3.xyz` | `dft structures prepare` | 0.22 kcal/mol higher (candidate 10) |
| `ts_guess.xyz` | `build_ts_guess.py` | lowest chair of 200 force-field shapes with the two distances held |

Candidates with the same force-field energy as a chosen one are its mirror image or a repeat and were not taken twice. The lead agent made these choices. The full candidate lists are in [`prepared/`](prepared/), and [`ts_guess.json`](ts_guess.json) records the guess.

The force field finds no shape of allyl vinyl ether folded the way the transition state is. The IRC end minimum supplies that shape.

## Files

| File | What it is |
|---|---|
| `plan.json` | the plan: species, step, jobs, method, cap |
| `states.csv`, `changes.csv` | the energy states and the differences the report will give |
| `structures.json` | the structure request behind the read-back and the starting shapes |
| `readback/` | the redrawn structures and their facts |
| `prepared/` | every force-field candidate with its review |
| `*.xyz` | the six starting structures named in the plan |
| `build_ts_guess.py`, `ts_guess.json` | how the chair starting structure was built, and its record |
| `rehearsal-site.toml` | a simulated site large enough for this plan |

## Rehearse it offline

From the repository root, with a new project folder outside the checkout:

```text
python dft project init --project "../claisen rehearsal" --plan examples/ts-pilot/plan.json --site examples/ts-pilot/rehearsal-site.toml
python dft next --project "../claisen rehearsal"
python dft job show --project "../claisen rehearsal" --job guess
python dft status --project "../claisen rehearsal"
```

`next` lists the five shape-check minima and the guess. `job show` prints the exact Gaussian input and batch script. The simulator has no recorded outputs for this reaction yet, so the rehearsal stops there. Later jobs become ready only after their parents pass on a real cluster.

## What the first run showed

One run on one Slurm site, 21 November 2026, under the plan as it then stood.

- All five shape-check minima are true minima, and their five single points passed. The single points read the parent job's checkpoint.
- The frozen-distance guess passed: one imaginary mode, 530i cm⁻¹, which shortens C1–C6 while lengthening O3–C4, and the structure stayed a chair.
- The transition-state optimisation stopped at its third step with Gaussian's message that the Hessian had two negative eigenvalues where one is wanted. The forces had been falling steadily (0.0140, 0.0039, 0.0018 hartree/bohr) and the second negative eigenvalue was very small (−0.0008). The check returned HOLD. The lead judged a restart from that step with the smaller-step route to be the right recovery, the tool refused to record it after a HOLD, and the lead closed the branch as unresolved. No barrier was reported.
- The flat shape of allyl vinyl ether (shape 2) came out lower than shape 1, the force field's lowest, by 0.3 kcal/mol in free energy.
- From the verified shapes, lowest to lowest: ΔG = −17.3 and ΔH = −16.5 kcal/mol for allyl vinyl ether to 4-pentenal. A fresh reviewer recomputed all five states from the logs and agreed with the table. The plan then had no row for this comparison, so the figure is the lead's own subtraction; the plan has that row now.

What changed afterwards: the recovery table (revision 1) lets the lead answer a transition-state search held for this reason with the smaller-step route from a named step; the status check no longer fails while a job is queued on a site without accounts; the report shows absolute energies and names. The chemistry of the plan is unchanged, so the next run should stop the same way on its first transition-state attempt and then exercise the repaired retry.

## Limits of this example

Gas phase only. One transition state (chair); the boat is not computed. The shape check covers the lowest force-field shapes only, and two of the five starting shapes are exactly planar, so two shapes may optimise to the same structure. Every species is treated as a closed-shell singlet and no wavefunction stability check is run; that check is not built yet. No tunnelling correction. The barrier accuracy of this protocol has not been validated here.
