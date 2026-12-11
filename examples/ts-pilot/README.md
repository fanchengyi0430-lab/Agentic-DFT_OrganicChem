# Claisen transition-state pilot

**Status: run to its end on a real cluster on 22 November 2026. All nineteen jobs passed, the transition state is verified, and the IRC connects it in both directions to allyl vinyl ether and 4-pentenal.** The free-energy barrier is 33.0 kcal/mol from the lowest reactant shape found and the reaction free energy is −17.3 kcal/mol; see [what the second run showed](#what-the-second-run-showed). A first run on 21 November stopped at the transition-state search; see [what the first run showed](#what-the-first-run-showed). The edits to the plan after the second run are described in [changes after the second run](#changes-after-the-second-run), so its fingerprint is no longer the one that ran; the second run's own logs, with site details removed, are in [`replay/`](replay/) and let you [rehearse the whole example offline](#rehearse-it-offline). The plan, the rule files and the method entry are drafts awaiting review by a computational chemist, and the barrier accuracy of this method has not been validated here. This folder holds the plan and the starting structures for the first transition-state example: the Claisen rearrangement of allyl vinyl ether to 4-pentenal through the chair transition state. It is the worked example for the [lead instructions](../../agents/lead.md).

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

The reaction comes as a ChemDraw drawing, [`claisen.cdxml`](claisen.cdxml): allyl vinyl ether, an arrow, 4-pentenal. It stands in for the drawing a chemist would bring; the lead wrote it with [`make_drawing.py`](make_drawing.py), which reproduces it byte for byte. The tool reads each molecule from the drawing and numbers its atoms as the plan does. The [structure read-back](readback/readback.md) shows the redrawn picture of each structure with its formula, charge and multiplicity. Check it before approving the plan.

| Species | Origin | Supplied by |
|---|---|---|
| Allyl vinyl ether, C5H8O, neutral singlet | user-drawn | the user, fragment 10 of `claisen.cdxml` |
| 4-Pentenal, C5H8O, neutral singlet | user-drawn | the user, fragment 40 of `claisen.cdxml` |
| Chair transition state | literature | the lead agent built the starting geometry with two held distances |

Until 23 November the two molecules were given as typed structure text (SMILES) instead; the drawing gives the same molecules, the same atom numbers and byte-identical starting structures and Gaussian inputs.

Literature: L. Claisen, *Ber. Dtsch. Chem. Ges.* **1912**, *45*, 3157 (the reaction). F. W. Schuler and G. W. Murphy, *J. Am. Chem. Soc.* **1950**, *72*, 3155 (gas-phase kinetics of this ether). R. L. Vance, N. G. Rondan, K. N. Houk, F. Jensen, W. T. Borden, A. Komornicki and E. Wimmer, *J. Am. Chem. Soc.* **1988**, *110*, 2314 (chair and boat transition structures). The measured activation energy is usually quoted as close to 30 kcal/mol; [literature values](../../docs/REFERENCE-VALUES.md#claisen-rearrangement) gives the figure and how it was checked. It is context for the reader, not a pass mark for the calculation. All three citations were matched to their bibliographic records on 11 December 2026.

## The steps

Nineteen jobs. Each is checked by the rule file for its kind before anything that depends on it may start.

1. **Shape check.** Two starting shapes of allyl vinyl ether and three of 4-pentenal, the lowest ones from a force-field screen, are each optimised with frequencies and then given a single point. This is a check on the reference shapes, not a conformer search.
2. **Frozen-distance guess.** A chair-shaped structure with C1–C6 held at 2.30 Å and O3–C4 held at 1.90 Å. Everything else is optimised and the frequencies are computed. The check requires one imaginary mode that moves those two pairs in opposite senses.
3. **Transition state.** Optimised from the guess with nothing frozen, with frequencies. The check requires exactly one imaginary mode along the two reacting pairs. Up to three attempts. The second and third may use the smaller-step and then the `NoEigenTest` routes of the recovery table, each by a recorded decision.
4. **IRC, both directions**, from the transition state's checkpoint, after a fresh reviewer has looked at the transition state. Which of Gaussian's two directions runs to which side is known only afterwards. In the second run "Forward" went to the product.
5. **Two end minima.** The last structure on each side is optimised with frequencies, after the reviewer has looked at the IRC. One must be allyl vinyl ether and the other 4-pentenal. Each of these jobs names the side it wants. The tool takes the last structure of whichever direction reached that side and records that direction as the job's parent. In `plan.json` the `parent` of an end minimum names one direction and stands for the pair.
6. **Single points** on the transition state and both end minima.
7. **Energies, report and diagram**, after the reviewer has looked at the energy table.

The step, its barrier and the diagram are measured from the lowest shape found on each side: of the reactant's three shapes (the IRC end and the two from the shape check) and of the product's four. The report and the diagram name such a state by the shape chosen, for example "allyl vinyl ether, shape 2 (lowest of 3)", and the diagram's zero is that shape. A "lowest of" state counts only when every one of its shapes has passed, so if any shape-check job fails, the step is reported without a barrier and the report names the shape that is missing. The energy table also gives the same step measured between the two IRC-end shapes (`barrier_connected`, `reaction_connected`), which needs no shape-check job, and two rows that use only the shape-check states, so a run that stops before the IRC still reports a reaction energy.

If the transition state is not found and verified within its attempts, the report says so, gives no barrier, and carries the lead's assessment of whether a further search is worth its cost. A scan-based search would need a new plan.

For the check of the imaginary mode the plan names twelve atoms as the reacting core: the six ring atoms, and the six hydrogens on C1, C4 and C6, because those three carbons change between planar and tetrahedral as the bonds change. H9 and H12 are left out of the core and named as spectators: each may carry at most 5 % of the mode. All eight hydrogens are named as atoms that must not move to another atom: each may carry at most 15 % of the mode, and the mode may stretch its bond to its own carbon by at most 0.05 in the rule's projection. These roles were added after the second run, with its data in view (see [changes after the second run](#changes-after-the-second-run)).

## Method

`m062x-631gd-6311pgdp-gas-tight`, revision 2 (revision 2 only adds a route for a wavefunction stability check, which this example does not use; both live runs used revision 1): M06-2X/6-31G(d) for geometries and frequencies with tight optimisation and an ultrafine grid, M06-2X/6-311+G(d,p) single points, gas phase. The protocol's free energies are the plain harmonic ones. The report prints a quasi-harmonic value beside each for comparison and never in its place. These are the levels and routes that the repository's job inputs and checks were ported with, which is why they were chosen for the first transition-state run. The protocol entry is a pilot entry awaiting review by a computational chemist.

## Cost

Each job asks for 8 cores, 8 GB for Gaussian and 10 GB from the scheduler. Time limits: 20 minutes for a minimum and for the guess, 30 for the transition state, 90 for each IRC direction, 10 for a single point.

- If every job ran once to its full time limit: 60 core-hours (8 cores × 450 minutes). A site that adds a margin to each job reserves more: with 5 minutes per job, about 73.
- Expected use: about 5 core-hours. The second run used 4.4 core-hours for all nineteen jobs and one failed transition-state attempt. On 8 cores a shape-check minimum took about 100 to 130 seconds, an end minimum about 3 minutes, the frozen-distance guess about 2 minutes, each transition-state attempt under 2 minutes, each IRC direction about 5.5 minutes and a single point about 15 seconds.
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
| `structure_sources` in `plan.json` | lists the drawing, atom mapping, read-back and preparation records. A project carries these files under `plan/sources/`. |
| `states.csv`, `changes.csv` | the energy states and the differences the report will give |
| `claisen.cdxml`, `make_drawing.py` | the ChemDraw drawing of the reaction, and the script that wrote it |
| `structures.json` | the structure request behind the read-back and the starting shapes: which fragment of the drawing is which species, and how its atoms are numbered |
| `readback/` | the redrawn structures and their facts |
| `prepared/` | every force-field candidate with its review |
| `*.xyz` | the six starting structures named in the plan |
| `build_ts_guess.py`, `ts_guess.json` | how the chair starting structure was built, and its record |
| `rehearsal-site.toml` | a simulated site large enough for this plan |
| `replay/` | the Gaussian logs of all twenty attempts of the second run, with site details replaced (see below), for the offline rehearsal |

## Rehearse it offline

This runs the whole example on your computer in a few minutes, with the simulated cluster answering every job with the real Gaussian log of the second run. Nothing contacts a cluster. You see the same checks, the same held transition-state search and its recorded retry, the reviewer checkpoints, and at the end the live run's energies in the table, report and diagram.

The logs in [`replay/`](replay/) are the second run's own output with every site detail replaced by a placeholder of the same length: the Gaussian install folder, the scratch folder (which carried the scheduler's job number), process numbers, and the node and login names in the archive blocks. Line numbers and line lengths are unchanged, and only those lines differ from the originals. Replayed, the cleaned logs give the same verdicts, the same check values and the same energy table as the original logs.

From the repository root, with a new project folder outside the checkout. First write five short text files in that parent folder (any names will do; these are the names used below):

- `retry.txt`: one sentence, the lead's reason for restarting the transition-state search, for example "Restart from step 3 with the smaller-step route; forces were falling steadily."
- `recovery.json`: `{"recipe": "ts_search", "step": 3}`
- `review-ts.txt`, `review-irc.txt`, `review-table.txt`: a reviewer's answer. The first line must be `AGREE`, `DISAGREE` or `CANNOT TELL`, and only `AGREE` lets the next jobs start. In a real project a fresh reviewer writes these; here, write `AGREE` and a sentence of your own.

```text
python dft project init --project "../claisen rehearsal" --plan examples/ts-pilot/plan.json --site examples/ts-pilot/rehearsal-site.toml --replay-dir examples/ts-pilot/replay
python dft next --project "../claisen rehearsal"
python dft cluster submit --project "../claisen rehearsal" --job guess
python dft sim advance --project "../claisen rehearsal" --seconds 600
python dft resume --project "../claisen rehearsal"
python dft cluster submit --project "../claisen rehearsal" --job ts --fault job_fails
python dft sim advance --project "../claisen rehearsal" --seconds 600
python dft resume --project "../claisen rehearsal"
python dft status --project "../claisen rehearsal"
python dft decide --project "../claisen rehearsal" --attempt HELD_TS_ATTEMPT --verdict transition_state --kind retry --reason-file ../retry.txt --recovery-file ../recovery.json
python dft cluster submit --project "../claisen rehearsal" --job ts
python dft sim advance --project "../claisen rehearsal" --seconds 600
python dft resume --project "../claisen rehearsal"
python dft job review --project "../claisen rehearsal" --job irc_f --reason-file ../review-ts.txt
python dft job review --project "../claisen rehearsal" --job irc_r --reason-file ../review-ts.txt
python dft cluster submit --project "../claisen rehearsal" --job irc_f --fault job_fails
python dft cluster submit --project "../claisen rehearsal" --job irc_r --fault job_fails
python dft sim advance --project "../claisen rehearsal" --seconds 6000
python dft resume --project "../claisen rehearsal"
python dft job review --project "../claisen rehearsal" --job ave_irc_min --reason-file ../review-irc.txt
python dft job review --project "../claisen rehearsal" --job pent_irc_min --reason-file ../review-irc.txt
python dft next --project "../claisen rehearsal"
```

Then submit each job that `next` lists (the five shape-check minima, `ts_sp` and the two end minima) with `python dft cluster submit --project "../claisen rehearsal" --job JOB`, and finish:

```text
python dft sim advance --project "../claisen rehearsal" --seconds 6000
python dft resume --project "../claisen rehearsal"
python dft sim advance --project "../claisen rehearsal" --seconds 6000
python dft resume --project "../claisen rehearsal"
python dft status --project "../claisen rehearsal"
python dft energies --project "../claisen rehearsal"
python dft review-table --project "../claisen rehearsal" --answer agree --reason-file ../review-table.txt
python dft report --project "../claisen rehearsal"
python dft diagram --project "../claisen rehearsal"
```

What to look for on the way:

- The first `resume` reports the guess as PASS. The second reports the transition-state search as HOLD, with Gaussian's message that the Hessian has two negative eigenvalues. `status` shows that attempt's ID under `attempts` → `ts` → `attempt`; put it in place of `HELD_TS_ATTEMPT`. The `decide` command records the lead's retry from step 3, and the next attempt passes.
- `--fault job_fails` tells the simulator what the real scheduler reported: Gaussian ended the first transition-state attempt and both IRC directions with an error message (for the IRCs, at the corrector limit the IRC rule accepts), so Slurm recorded them as failed. The checks read the logs and judge them as on the real run.
- After the IRC, `status` shows both directions passed and the two end minima waiting for the reviewer. After the end minima pass, `resume` starts the single points by itself: a single point on a passed minimum needs no further decision.
- `results/report.md` and `results/energy-diagram.png` in the project folder: the barrier of 33.0 kcal/mol from "allyl vinyl ether, shape 2 (lowest of 3)" and the reaction free energy of −17.3 kcal/mol, the same numbers as the live run. A public test in `tests/sim/test_ts_pilot_example.py` runs these commands and checks every number.

## What the first run showed

One run on one Slurm site, 21 November 2026, under the plan as it then stood.

- All five shape-check minima are true minima, and their five single points passed. The single points read the parent job's checkpoint.
- The frozen-distance guess passed: one imaginary mode, 530i cm⁻¹, which shortens C1–C6 while lengthening O3–C4, and the structure stayed a chair.
- The transition-state optimisation stopped at its third step with Gaussian's message that the Hessian had two negative eigenvalues where one is wanted. The forces had been falling steadily (0.0140, 0.0039, 0.0018 hartree/bohr) and the second negative eigenvalue was very small (−0.0008). The check returned HOLD. The lead judged a restart from that step with the smaller-step route to be the right recovery, the tool refused to record it after a HOLD, and the lead closed the branch as unresolved. No barrier was reported.
- The flat shape of allyl vinyl ether (shape 2) came out lower than shape 1, the force field's lowest, by 0.3 kcal/mol in free energy.
- From the verified shapes, lowest to lowest: ΔG = −17.3 and ΔH = −16.5 kcal/mol for allyl vinyl ether to 4-pentenal. A fresh reviewer recomputed all five states from the logs and agreed with the table. The plan then had no row for this comparison, so the figure is the lead's own subtraction; the plan has that row now.

What changed after the first run: the recovery table (revision 1) lets the lead answer a transition-state search held for this reason with the smaller-step route from a named step; the status check no longer fails while a job is queued on a site without accounts; the report shows absolute energies and names. The chemistry of the plan is unchanged, so the next run should stop the same way on its first transition-state attempt and then exercise the repaired retry.

## What the second run showed

One run on the same site, 22 November 2026, under this plan: nineteen jobs, twenty attempts, every check passed, 4.4 core-hours.

M06-2X/6-311+G(d,p)//M06-2X/6-31G(d), gas phase, 298.15 K, 1 atm, kcal/mol:

| Quantity | ΔG harmonic | ΔG quasi-harmonic | ΔH | Row of the differences table |
|---|---:|---:|---:|---|
| Barrier from the lowest reactant shape found | 33.0 | 32.8 | 31.4 | `barrier_from_lowest_reactant` |
| Reaction, lowest shape found to lowest shape found | −17.3 | −17.1 | −16.5 | `reaction_lowest_to_lowest` |
| Barrier from the reactant shape the IRC end optimised to | 31.9 | 31.3 | 29.2 | `barrier_connected` |
| Reaction between the two IRC-end shapes | −17.6 | −17.8 | −17.8 | `reaction_connected` |

The first two rows answer the question. The lowest reactant shape found is the flat shape 2 of the shape check, 1.1 kcal/mol in free energy below the shape the IRC end optimised to. The diagram draws the second pair, because the plan ties the diagram to the IRC-connected states. For context only: the computed ΔH‡ is of the same size as the measured activation energy usually quoted for this ether (see the literature note above). That is not a validation of the method.

- The first transition-state attempt stopped exactly as on 21 November. The lead recorded a retry from step 3 with the smaller-step route, and the second attempt converged in three steps: one imaginary mode, 576i cm⁻¹, C1–C6 2.152 Å, O3–C4 1.818 Å, a chair. The Hessian computed afresh at the restart geometry had a single negative eigenvalue, so the second, very small negative value of the first attempt came from the Hessian update. The `NoEigenTest` route was not needed.
- Gaussian's "Forward" direction ran to 4-pentenal (19 points; C1–C6 1.557 Å and O3–C4 2.737 Å at the last one) and "Reverse" to allyl vinyl ether (14 points; 2.867 and 1.446 Å). Both ended when Gaussian's corrector gave up ("Maximum number of corrector steps exceded"), which the IRC rule accepts after ten completed points. Each end was then still about 8 kcal/mol above the minimum it was optimised to.
- Both end structures optimised to the intended minima with no imaginary mode. The reactant end unfolded on the way: the C1=C2–O3–C4 torsion went from about 90° to 180° and the C1···C6 distance from 2.87 to 4.99 Å.
- Three fresh reviewers, each given files only, agreed: on the transition state before the IRC, on the IRC before the end minima, and on the energy table before the report. The third rebuilt all eight state energies and all twelve differences from the logs.
- The status check answered correctly while every job ran. No job was seen waiting in the queue, because each started within seconds.

The run exposed six faults in the tool's bookkeeping and presentation. None changed a number.

1. The verdict on the IRC pair was recorded for the direction collected second only. The first direction, and the end minimum that depends on it, stayed blocked until its status was asked a second time.
2. Each end minimum took its starting structure from the right side but recorded the other direction as its parent.
3. The review of the energy table had no place in the project, reviewer answers did not appear in the report, and report and diagram said "awaiting independent review" whatever had been recorded.
4. The lead could not attach a note to a resolved step, for instance to say which row answers the question.
5. The check file of the held transition-state attempt named revision 0 of its rule file instead of revision 1.
6. The note under the diagram broke a line between "ΔG‡" and the states it refers to.

All six are repaired and tested offline, including a replay of this run's own logs, now in [`replay/`](replay/). The repairs have not yet run on a real site.

## Changes after the second run

The plan has changed since the run of 22 November. None of these edits changes a number of that run.

1. **Atoms that must not move.** The guess and the transition-state jobs now name H9 and H12 as spectators and all eight hydrogens as atoms that must not transfer (see [the steps](#the-steps)). In the second run these limits were not applied, and a reviewer checked by hand that no C–H stretch takes part. The roles were chosen after seeing that run's data, which weakens them as a test of that run. On its logs the guess and the transition state pass every one of them: the largest share of the mode on one hydrogen is 0.128 in the guess and 0.104 in the transition state (both H8, limit 0.15), the largest C–H stretch 0.030 (H9, transition state, limit 0.05), and the spectators carry at most 0.005 (limit 0.05).
2. **The zero of the diagram.** The step, its barrier and the diagram now start from the lowest reactant shape found and end at the lowest product shape found (see [the steps](#the-steps)). The step barrier becomes 33.0 kcal/mol instead of 31.9, and the diagram draws the numbers that answer the question. The differences table is unchanged.
3. **Method revision.** The plan pins revision 2 of the method entry, which adds only a stability route.
4. **A drawing as the starting point.** Allyl vinyl ether and 4-pentenal are now read from the ChemDraw drawing `claisen.cdxml` (see [the structures](#the-structures-and-where-each-came-from)), as the release test asks. Only the plan's notes on where the two molecules came from changed: every starting structure, and the Gaussian input and job script of all nineteen jobs, are byte-identical to the previous plan's, and the offline replay gives the same verdicts and energies.
5. **Plan review of 29 November.** The plan now names the source files and who made the starting geometries, gives the reason for the protocol, and labels the endpoint states `user-drawn`. See the [plan review](plan-review.md#review-by-the-configured-reviewer-29-november-2026).

Because of these changes the plan's fingerprint differs from the one the user approved for the second run. A new live run needs a new approval.

The tool also changed after the run: besides the six repairs above, a job stopped by the scheduler alone (for example a node failure) can now be resubmitted by a recorded lead decision (recovery table revision 2), and a stability check and a spin check exist. Recovery table revision 3 lets the lead follow an imaginary mode when a minimum ends at a saddle point. The two grid retries added in recovery table revision 6 are tested offline only.

## Limits of this example

Gas phase only. One transition state (chair); the boat is not computed. The shape check covers the lowest force-field shapes only, and two of the five starting shapes are exactly planar, so two shapes may optimise to the same structure. Every species is treated as a closed-shell singlet. The tool can now run a wavefunction stability check, but this example does not include one, so whether the closed-shell description holds at the transition state has not been tested. No tunnelling correction. The barrier accuracy of this protocol has not been validated here.

Seen in the second run: the barrier is quoted from the lowest reactant shape found, and a lower shape that the check missed would raise it. Both IRC directions stopped well before a minimum, so the shape of each end minimum owes much to the optimisation that followed; what the IRC and that optimisation establish is which bonds exist on each side.

Gaussian printed "out of a maximum of 100" steps in every optimisation, although the routes ask for 100 (the guess), 160 or 240 (the two transition-state attempts) and 200 (the minima), and the logs show those numbers passed on to the optimiser unchanged (internal option 1/6). Gaussian's reference for its internal options describes a separate option, 1/152, as the allocated maximum number of steps of the optimiser, computed by default from the number of variables. That allocation is the probable cause of the ceiling of 100. It has not been proven by a test job. Its consequence: an optimisation can take at most 100 steps per attempt, after which the `max_steps` retry continues from the last geometry. No job of the second run came near 100 steps (the longest took 18). Changing the routes, either to ask for 100 or to set option 1/152, would be a revision of the method for a computational chemist to review, and the cluster helper's allow-list does not accept that option today.

## Optional outputs

Use `dft report --project PROJECT` with `--si` for supporting information, `--structures` for labelled 3D pictures, or `--plain-decisions` for the decision history. The flags can be combined.
