# Cluster tests after release 1

The 5-hexenyl radical ring closure passed on 1 December 2026. It is the first open-shell pathway to run from a drawing to a reviewed report on the cluster with nobody acting after the attended start. This record draws on the run's report, state and differences tables, and the supervising agent's account of the watcher. [Radical ring-closure example](../../examples/radical-closure/README.md)

The ion-pair substitution ran twice on 1 December. Each run lost one end of the bridging reaction path. A third run on 2 December connected the bridging step, and its table review disagreed over one row label. The chloride-end placement gave no transition state in any run. A fourth run was prepared and not started, because the configured reviewer disagreed with its plan. After the plan was revised, the fourth run passed on 2 December. The competing endo/exo example had its first run on 2 December: every job passed except the cyclopentadiene reference, whose check stopped on a defect of the log reader. Its third run, from 2 to 3 December, passed: both pathways are connected, every job passed and every review was AGREE. The two reactions of release 1 have their own [test record](2026-11-29-release-1.md).

## Radical ring closure

### First run, 30 November 2026 (not passed)

The forward reaction path stopped after nine points and the unattended run stalled. Continued by hand, the same input failed again. A half-step restart from the transition-state checkpoint passed with 29 points. The open-chain end passed, but the product end kept one imaginary mode of 50.7i cm⁻¹ after displacement at unchanged energy. The spin checks and stability jobs passed. The report verified 8 of 10 states and gave no barrier.

### One-state pilot, 30 November 2026

In an attended calculation on the product end alone, raising the second-derivative grid at the returned geometry gave a minimum. The [pilot record](2026-11-29-release-1.md#one-state-pilot-30-november-2026) gives the frequencies, energies and timing.

### Second run, 1 December 2026 (passed)

| | |
|---|---|
| Commit tested | Fresh clone at `cae54a5` |
| Lead and reviewer | Codex in both roles, lead instructions revision 15 and reviewer instructions revision 10 |
| Plan | 5-exo closure of the 5-hexenyl radical to the cyclopentylmethyl radical through the chair transition state, from the example's ChemDraw drawing |
| Elapsed and spent | 95 minutes from approval to reviewed report, 15.73 of 150 approved core-hours |
| Jobs and states | All 27 jobs ended with PASS in 30 attempts. All 10 states verified. |

#### Result

Gas phase, 298.15 K and 1 atm. Geometries and frequencies used unrestricted M06-2X/6-31G(d), with single points at unrestricted M06-2X/6-311+G(d,p). Free energies are in kcal/mol.

| Difference | Harmonic | Quasi-harmonic |
|---|---:|---:|
| ΔG‡ from 5-hexenyl shape 2 (lowest of four found) to the chair transition state | 11.92 | 11.03 |
| ΔG‡ from the 5-hexenyl end of the reaction path to the same transition state | 10.92 | 10.48 |
| ΔG from shape 2 to the cyclopentylmethyl end of the path (lowest of three found) | −12.97 | −13.46 |
| ΔG between the two ends of the path | −13.97 | −14.02 |

The 5-hexenyl end lies 1.00 kcal/mol above shape 2 in harmonic free energy. From shape 2, ΔE‡ is 8.52 and ΔH‡ is 7.98 kcal/mol. The transition state had one imaginary mode, 622.4i cm⁻¹ along C1–C5. The absolute chair dihedrals C3–C4–C5–C6 and C6–C1–C2–C3 were 139.4° and 53.9°. Across the eight energy structures ⟨S²⟩ before annihilation ranged from 0.755 to 0.783. All eight wavefunction stability jobs passed. The unpaired electron was on the planned carbon in all seven minima, C1 in the open chain and C6 in the product.

#### What happened

The configured reviewer answered AGREE on the plan before approval. Six jobs were submitted in the attended start. From then on the watcher woke the lead 18 times, made 24 submissions at its request and started five reviews.

The lead chose three retries under the project's pinned recovery table, revision 6.

1. The forward IRC stopped in Gaussian's corrector after nine completed points. The check returned RETRY for `irc_incomplete` and `irc_direction`. The energy had fallen and C1–C5 had lengthened at every point. The lead chose the half-step route from the transition-state checkpoint. The retry ended normally at point 29 and reached the open-chain side. The reverse IRC stopped in the corrector at point 11. Its last completed point, point 10, passed the path rule on the product side. The reviewer agreed before either end minimum was released.
2. The product end had one imaginary mode, 50.65i cm⁻¹. The lead chose a 0.25 Å displacement along that mode and another optimisation.
3. The displaced structure returned to −235.072035019 hartree with a mode of 50.70i cm⁻¹. The lead chose the first finer-grid retry, `CPHF(Grid=UltraFine)`, at the returned geometry. The energy stayed the same, the lowest modes were 38.39 and 109.96 cm⁻¹, and the minimum passed.

#### Pass conditions

| Condition in the [release test](../RELEASE-TEST.md#pass-conditions) | Met | Evidence |
|---|---|---|
| Jobs passed and the step is connected | Yes | All 27 final checks passed. The chair mode follows the forming bond, the IRC ran in both directions, and the two end minima match the intended radicals. |
| Configured reviewer answered every job checkpoint and the energy table through the watcher | Yes | All five answers were AGREE. The four job reviews covered the transition state before the IRC, the IRC pair before the end minima, and each end minimum before its single point. The report identifies the configured reviewer for each answer. |
| Report and diagram carry the table review and give both free-energy differences with state names | Yes | The reviewed report and diagram give the barrier from 5-hexenyl shape 2 to the chair transition state and the reaction free energy to the cyclopentylmethyl end minimum. |
| Spending within the cap and watcher ticks accounted for | Yes | 15.73 of 150 core-hours. The watcher logged 99 ticks in 99 minutes. The longest interval between log lines was 137 s. The tick collected six results, submitted two jobs and woke the lead before writing its line. |
| No manual help after approval | Yes | After the six starting submissions the agents and watcher handled every decision, submission and review through publication. The run raised no question for the user. |

#### Deviations from the procedure

None.

#### Found in this run

- For the first time on the cluster, a lead chose the half-step IRC retry from the project's own recovery table and, later, the displacement and first finer-grid retry without help. The product minimum reproduced the attended pilot.
- Only the product reference used finer-grid frequencies. The check record, state table and report identify it. A different cyclopentylmethyl shape passed on the default grid with a lowest mode of 32.6 cm⁻¹ and the warning `freq_displacement_waived`. These observations bear on questions 36 and 37 in the [method review](../METHOD-REVIEW.md).
- A scheduler ownership check reported one error on the first tick after submission. It cleared on the next tick.

#### Not covered by this test

The radical run did not exercise the second finer-grid retry (`Int=SuperFine`), withdrawal of an unsubmitted retry or refusal of a retry that repeats a failed input. It predated the watcher's check for an ended lead, the `lead` question and the measurement of rotational and translational residuals added in `4ae09d3`.

#### Scrub

At `4ae09d308254dc3c45e7aa360267a0fa11fc0898` the working-tree and history scrubs found no hits. The history scrub covered 28 reachable commits and 892 distinct file versions.

## Ion-pair substitution

### First run, 1 December 2026 (not passed)

The watcher published a reviewed report. Neither pathway connected, so the run established no barrier and did not pass the release test. The bridging transition state and its product minimum were verified. Its reactant minimum remained unresolved, and the cation left the chloride-end placement before that search reached a transition state. The effect of cation position on the barrier remains unknown. [Ion-pair example](../../examples/ion-pair/README.md)

| | |
|---|---|
| Commit tested | Fresh clone at `719aed3` |
| Lead and reviewer | Codex in both roles, lead instructions revision 17 and reviewer instructions revision 11 |
| Elapsed and spent | 188 minutes from approval to reviewed report, including 58 minutes waiting for the user's answer. The run used 28.57 of 400 approved core-hours. |
| Jobs and states | 30 jobs planned, 24 attempts. Nineteen jobs ended with PASS and 11 closed. The state table verified 11 of 15 states. |

#### What happened

The reviewer answered AGREE on the plan before approval. Six attempts were submitted at the attended start. The watcher submitted the other 18 at the lead's request, woke the lead 16 times and started four reviews.

1. The separate species, both tetramethylammonium salts and their single points passed at the first attempt. The isolated chloride and bromide each needed one single point. The report used ideal-gas translational thermal terms for those atoms.
2. The bridging frozen-distance guess passed with one imaginary mode at 457.3i cm⁻¹. At step 5 of the released search the Hessian had two negative eigenvalues. The lead restarted from step 4, the last point with one negative eigenvalue, using the smaller-step route in the project's recovery table. The saddle had one imaginary mode at 459.8i cm⁻¹. C–Cl was 2.361 Å, C–Br was 2.408 Å and Cl–C–Br was 157.6°. Both bridge windows held, with N···Cl at 4.256 Å and N···Br at 3.979 Å. The reviewer agreed.
3. In the chloride-end guess only C–Cl and C–Br were frozen. Over 100 steps N···Br fell from 6.51 to 3.82 Å and N···Cl rose to 4.70 Å. Both distances were outside the chloride-end windows when the optimisation reached its step limit. The lead judged that a retry from this start was unlikely to recover the placement. After one of two allowed guess attempts, it closed all nine jobs on the branch within its authority.
4. Gaussian's corrector stopped after nine completed points towards the products and seven towards the reactants. The lead chose the half-step retry in each direction. The reactant path passed at point 40 and the product path passed the path rule at its last completed point, point 24. The reviewer agreed with both directions.
5. The product end passed as a minimum with 63 real vibrations. The lowest was 22.7 cm⁻¹ and the largest residual rotation was 6.5 cm⁻¹. The reviewer agreed and the single point passed.
6. The reactant-end optimisation reached its step limit at step 138. C–Br was 1.961 Å and C···Cl was 3.486 Å, with changes below 0.002 Å over the last 70 steps. From about step 50 the optimiser alternated between points 0.17 kcal/mol apart. The maximum force alternated between 0.0039 and 0.0153 atomic units at the same step length. The job stopped before frequencies. The pinned recovery table had a recipe for an oscillating optimisation that the lead could select: a restart from the lowest-energy step with `RecalcFC=20`. The table's guidance and the lead's instructions said to retry steady progress and to stop for oscillation, and the instructions did not name that recipe. The lead followed them and opened a chemistry question offering an attended review of the two geometries or closure of the branch.
7. The user chose closure through `dft escalation answer` after 58 minutes. The next lead applied the answer, closed the reactant minimum and its single point, and recorded the bridging step as unresolved. The reviewer agreed with the energy table. The watcher published the report with the question, both choices and the user's answer.

#### Energies

Gas phase, 298.15 K and 1 atm. All differences are in kcal/mol. The reaction from the ion pairs is tetramethylammonium chloride + bromomethane → tetramethylammonium bromide + chloromethane. Both sides are verified.

| Difference between verified states | ΔG harmonic | ΔG quasi-harmonic | Status in the report |
|---|---:|---:|---|
| Reaction from the ion pairs | −3.31 | −3.31 | Both sides verified. The differences row inherits `unresolved` from the step. ΔE −3.98, ΔH −3.57. |
| Reaction of free chloride with bromomethane to give bromide and chloromethane | −8.35 | −8.35 | Verified |
| Association of tetramethylammonium with chloride | −89.07 | −89.05 | Verified ion-pairing energy |
| Association of tetramethylammonium with bromide | −84.02 | −84.00 | Verified ion-pairing energy |
| Bridging product complex relative to tetramethylammonium bromide + chloromethane | +0.23 | +1.68 | Verified. ΔE −8.84. |

The bridging transition state is verified and its reactant-end minimum is unverified, so the tool gives no barrier. It prints the following two differences with the status `unresolved`.

| Reference for the bridging transition state | ΔE | ΔH | ΔG harmonic | ΔG quasi-harmonic |
|---|---:|---:|---:|---:|
| Tetramethylammonium chloride + bromomethane | 14.33 | 15.67 | 25.53 | 26.32 |
| Bridging product complex | 27.14 | 26.57 | 28.61 | 27.94 |

#### Pass conditions

| Condition in the [release test](../RELEASE-TEST.md#pass-conditions) | Met | Evidence |
|---|---|---|
| Connected step | No | The bridging path lacks a verified reactant minimum. The chloride-end guess lost its placement. |
| Configured reviewer answered every checkpoint reached and the energy table | Yes | All four watcher reviews answered AGREE, covering the transition state, the reaction paths, the product minimum and the energy table. |
| Reviewed report and diagram give the barrier and reaction free energy | No | Both exist and carry the table review. The reaction free energy is available, but neither placement has a barrier. |
| Spending within the cap | Yes | 28.57 of 400 core-hours. |
| Watcher tick every minute, with gaps accounted for | Yes | 191 ticks in 190 minutes. The two intervals over 90 s were 110 s and 91 s. Each tick collected results and woke the lead. |
| No manual help after approval | No | The user answered the lead's chemistry question. |

#### Deviations from the procedure

The user's answer was the only intervention after the attended start. This is the designed route for a held branch. The next lead recorded the decision. No manual decision entry, submission, sign-in or watcher restart was needed.

#### Found in this run

- The lead stopped for a two-point cycle as instructed. The one-state pilot below verified the minimum on its first attempt. Revision 7 told the lead when it may choose the existing cycling recipe once.
- It remains open whether a chloride-end stationary arrangement exists at this level and whether holding the cation in the guess would reach it once the constraints are released. These two chemistry questions are recorded in the [method review](../METHOD-REVIEW.md).
- Under the bridging step the report says “No transition state was established for this step”. The state table verifies the transition state. Only the reactant-end connection is missing. The report now names the missing state when the transition state is verified.
- The reaction-energy row for the ion pairs carries the step's unresolved status even though its reactants and products are verified. The row now reads `verified` when either placement connects those states and remains `unresolved` when neither connects.
- An unattended chemistry question is visible only in `dft watch status`, `dft status` and the project files. This one waited 58 minutes.
- As in both radical runs, the scheduler ownership check reported one error at the first tick after submission. It cleared at the next tick.

#### Firsts on the cluster

A lead launched by the watcher ended within a minute without acting. The next tick logged the ended lead and released its events. The tick after that launched a replacement, which continued normally. This was the first cluster use of the check added in `4ae09d3`. Nobody intervened or answered a question to replace the lead. The cause of the silent exit is unknown.

This was also the first cluster run in which an unattended lead opened a chemistry question, the user answered through `dft escalation answer`, and the next lead applied the answer through to a reviewed report.

For the ion-pair search, the unattended lead followed a frozen-distance guess through a held transition-state optimisation and chose the smaller-step restart under the project's own table. It also closed a branch when the cation left its geometry windows. The report gave ion-pairing free energies and used single-atom thermal terms for the first time on the cluster.

#### Still without a cluster run

The `oscillating` retry from the lowest-energy step with `RecalcFC=20`, the second finer-grid retry (`Int=SuperFine`), withdrawal of an unsubmitted retry, refusal of a retry that repeats a failed input, the `lead` question after a third ended lead, a cap question and the endo/exo example still await a cluster run.

#### Scrub

The working-tree and history scrubs for this documents pass used HEAD `55cb5f83e648607c38ceca14fdbf3e1cd2d5a6d0`. Both returned exit status 1 for the accepted match at README line 9, in the approved link to the first project. The working-tree scrub lists the working and index copies of that line. The history scrub also lists its committed copy, across 30 reachable commits and 905 distinct file versions. Neither scrub found another match.

### Attended one-state pilot, 1 December 2026

The cycle did not reproduce. The bridging reactant minimum was verified on the first attempt at the protocol's own route, so the `oscillating` recipe still awaits a cluster run. The pilot used the same starting coordinates, route and site as the ion-pair run, in a project made from a clone at `719aed3`.

| | Ion-pair run | Pilot, first attempt |
|---|---|---|
| Optimisation | 138 steps, stopped at the limit | 107 steps, stationary point at step 106 |
| SCF energies | Reference trace | Equal through step 7, different from step 8 |
| Lowest energy (hartree) | −3286.101683770 at step 39 | −3286.102320610 at the final step, 0.40 kcal/mol lower |
| Final distances (Å) | C–Br 1.961, C···Cl 3.486, N···Cl 3.578, N···Br 4.242 | C–Br 1.962, C···Cl 3.621, N···Cl 3.575, N···Br 4.233 |
| Minimum check | RETRY, `max_steps` | PASS with `freq_displacement_waived` |
| Time on eight cores | 47 minutes | 37 minutes |

All 63 vibrations were real. The lowest three were 41.8, 45.5 and 83.3 cm⁻¹ and the largest residual rotation was 11.5 cm⁻¹. The single point passed at −3288.606103460 hartree. The configured reviewer answered AGREE on the plan and the state table. The pilot used 5.04 of 90 core-hours.

**The following differences are the lead's arithmetic from the two reviewed state tables.** The tool published each table in its own project. Values are in kcal/mol in the gas phase at 298.15 K and 1 atm.

| From | To | ΔE | ΔH | ΔG harmonic | ΔG quasi-harmonic |
|---|---|---:|---:|---:|---:|
| Tetramethylammonium chloride + bromomethane | Bridging reactant complex | −8.86 | −7.34 | +1.00 | +2.08 |
| Bridging reactant complex | Bridging transition state | 23.19 | 23.01 | 24.53 | 24.24 |
| Bridging reactant complex | Bridging product complex | | | −4.08 | −3.70 |

In the lead's comparison the reactant complex lies above the separate reactants in free energy. Measured from that lower pair, the differences to the saddle are 25.53 harmonic and 26.32 quasi-harmonic, the values the ion-pair report printed as unresolved. All parts of the bridging step have now been verified across the two projects. A connected barrier requires them in one run.

The lead reads the diverging energies as evidence that small numerical differences on this flat surface can send one optimisation into a cycle while another converges. Lead revision 19 and recovery table revision 7 allowed one restart from the lowest-energy step for a settled minimum that meets the energy, distance and bond checks. The controller previewed the restart and refused a second use. The report names the states that lack a qualified energy when the saddle is verified and the step is unresolved.

### Second run, 1 December 2026 (unresolved)

The unattended run reproduced the first run to the last digit up to the two ends of the bridging path. Each end started from the same coordinates and used the same minimum route as before. At the reactant end, the first run stopped at step 138 and the second converged at step 95. At the product end, the first converged at step 129 and the second stopped at step 138. The lead opened a question and the user closed the branch. Neither run connected the step or established a barrier.

At the product end both forces met the tight criteria at steps 23 to 25, but the displacements still missed. The optimiser followed a soft motion to its lowest energy at step 83. From step 88 it bounced between two points with large forces, 0.5 to 0.8 kcal/mol above that low. The last 30 steps reached 0.79 kcal/mol above the low and a monitored distance spanned 0.030 Å. Revision 7 required a settled cycle and neither measurement qualified. The failed reactant and product ends had low points 0.40 and 0.87 kcal/mol above the minima found in other runs.

Gaussian printed an allowance of 138 steps for the 23-atom minima although the route requested 200. Across the run the allocation was the larger of 100 and six steps per atom. `MaxCycles` could lower that allowance.

### Product-end restart, 1 December 2026

In an attended one-state pilot, the product end started at step 83 on the original route. All four tight criteria passed at step 72 of 138. The energy reached −3286.10769368 hartree, 0.87 kcal/mol below the starting point, compared with −3286.10769372 hartree in the first full run. The product kept its bonds and had 63 real vibrations, the lowest at 22.7 cm⁻¹. The restart took 24 minutes on eight cores. The failed optimisation had taken 45 minutes.

At the frequency geometry both forces passed and both displacements missed. The predicted energy change of −3.1 × 10⁻⁸ hartree exceeded the 10⁻⁹ hartree waiver in magnitude. The ordinary `freq_recheck` repeat from the last geometry passed every check in four steps and five minutes. This verified one minimum in the pilot. The barrier still needs a connected full run.

Recovery table revision 8 and lead revision 20 allow a minimum with the intended bonds and placement to restart from its lowest-energy step, first on the same route and then, if it stops at the limit again, with `RecalcFC=20`. The lead closes a spent branch directly. The pilot supports the first restart on this surface. The second route still awaits a cluster run.

### Third run, 2 December 2026 (step connected, table review disagreed)

The third unattended run used the same plan with recovery table revision 8 and lead revision 20. It took 2 hours 53 minutes, made 25 attempts and used 22.9 of 400 core-hours. Nobody acted on the project after the first six submissions and no question was opened. The user was away. Before leaving, the user had delegated the approval line and the registration of the watcher to the attended session for that night.

Both end minima of the bridging path converged at their first attempt, after about 79 and 115 steps of the 138 allowed. Neither restart recipe was needed, so `lowest_step` and `oscillating` still have no cluster run under an unattended lead. The lead repeated the first transition-state attempt and the first attempt of each IRC direction within the recovery table.

| Difference, gas phase, 298.15 K, 1 atm | ΔG harmonic, kcal/mol | ΔG quasi-harmonic, kcal/mol |
|---|---:|---:|
| Bridging transition state from tetramethylammonium chloride + bromomethane | 25.53 | 26.32 |
| Bridging transition state from the reactant complex | 24.53 | 24.24 |
| Bridging transition state from the product complex | 28.61 | 27.94 |
| Reactant complex from tetramethylammonium chloride + bromomethane | 1.00 | 2.08 |
| Product complex from tetramethylammonium bromide + chloromethane | 0.23 | 1.68 |
| Reaction, ion pair and methyl halide on each side | −3.31 | −3.31 |

The run verified 12 of 15 states. The chloride-end frozen guess again lost its placement, with N···Br at 4.65 Å against a window of 6.0 to 8.0 Å and two imaginary frequencies. The lead closed that search, so the effect of cation placement remains unresolved. The energies equal those obtained earlier by combining the second run's states with the product-end pilot.

The plan review, the transition-state review, the reaction-path review and both end-minimum reviews were AGREE. **The table review was DISAGREE, so the run does not pass.** The reviewer confirmed every number. Its one objection was that two rows comparing the chloride-end complexes carried the label `awaiting states` although that search was closed.

The label is corrected. A row is now marked `unresolved` when its missing state belongs to a closed step or lies behind a job the lead closed. It keeps `awaiting states` only while the work is still pending.

### Fourth run prepared, 2 December 2026 (not started: plan review disagreed)

A fourth project was created with the same plan from a clone that has the label correction. The configured reviewer answered its plan review with DISAGREE, so the run was not approved and nothing was submitted. The packet was byte for byte the one three earlier reviewers had agreed with. No second review of it was requested.

The reviewer raised three points about the plan, none about the chemistry:

1. The plan's protocol reason tells the reader to use the quasi-harmonic free energy first. The protocol reports the harmonic value, with the quasi-harmonic one beside it. The plan should say which value answers the question.
2. The plan says the separated ions enter only the ion-pairing energies, yet it also requests the row `reaction_of_the_free_anions`. That row should be named as an additional comparison.
3. The bridging transition-state search limits the share of one cation methyl group in the imaginary mode. The chloride-end search has no such limit.

All three stand. They belong in one revision of the example plan, together with a start geometry for the chloride-end placement that holds. The same packet drew AGREE three times and DISAGREE once, so one plan review does not settle whether a plan is sound.

### Plan revised, 2 December 2026

The user decided to keep the chloride-end pathway with a start that holds the cation. The example plan changed in four places. The fourth run, below, used it.

1. **The chloride-end guess freezes a third distance,** N7–Br3 at 6.51 Å, its value in the starting structure. In all three runs the guess had frozen only the two reacting distances and the cation slid to the bridging position inside the guess, so the transition-state search never ran. The search still releases every frozen distance, and its windows on the two nitrogen–halogen distances are unchanged. Whether the placement survives the release is what the next run tests. `build_ts_guess.py` moves the cation as a rigid body by 0.0002 Å so that the starting distance is the frozen target.
2. The protocol reason now says that the harmonic free energy is the reported value and answers the barrier question, and that the quasi-harmonic value beside it shows the dependence on the soft modes of the cation.
3. It names `reaction_from_ion_pairs` as the reaction free energy asked for and `reaction_of_the_free_anions` as an additional comparison outside the pathway.
4. Each step states the rule for the spectator groups of the mode check: the nitrogen and each methyl group whose carbon is more than 3.6 Å from both halogens in the starting structure. That gives two methyl groups in the bridging search and one in the chloride-end search, where three methyl groups lie against the chloride. The lists themselves did not change.

The simulated run in the tests follows the new plan: the held guess passes and the released search loses the placement.

### Fourth run, 2 December 2026 (passed)

The fourth unattended run used the revised plan from a fresh clone at `ec54b89`, with lead revision 21, reviewer revision 13 and recovery table revision 8. It took 2 hours 31 minutes, made 26 attempts and used 29.4 of 400 core-hours. Nobody acted on the project after the first six submissions, and no question was opened. The watcher woke the lead 16 times and started five reviews.

| Difference, gas phase, 298.15 K, 1 atm | ΔG harmonic, kcal/mol | ΔG quasi-harmonic, kcal/mol |
|---|---:|---:|
| Bridging transition state from tetramethylammonium chloride + bromomethane | 25.53 | 26.32 |
| Bridging transition state from the reactant complex | 24.53 | 24.24 |
| Bridging transition state from the product complex | 28.61 | 27.94 |
| Reactant complex from tetramethylammonium chloride + bromomethane | 1.00 | 2.08 |
| Product complex from tetramethylammonium bromide + chloromethane | 0.23 | 1.68 |
| Reaction, ion pair and methyl halide on each side | −3.31 | −3.31 |

The free energies equal the third run's. The run verified 12 of 15 states.

The lead made these decisions without help:

- **Bridging transition state.** The first search was held with two negative eigenvalues. The lead restarted it from the last step that had one, with smaller steps, and the restart passed with one imaginary mode at 459.8i cm⁻¹.
- **Reaction path.** The first attempt of each direction stopped early. Both passed at half the step.
- **Product-end minimum.** The optimisation ran to its 138-step limit, with an excursion of 699 kcal/mol in its last 30 steps. The lead confirmed the bonds and the cation placement at the lowest-energy step and restarted there with fresh force constants. The restart passed. This is the first use of `lowest_step` by an unattended lead on the cluster.
- **Chloride-end guess.** The third frozen distance held the cation at the chloride end, with N···Br at 6.51 Å. The optimisation then alternated between points up to 0.6 kcal/mol apart and reached its 100-step limit. The recovery table directs the lead to close a frozen-distance job at its limit, and the lead closed the search and assessed the step as unresolved. The transition-state search for this placement did not run, so the effect of cation placement remains unresolved.

The plan review, the transition-state review, the reaction-path review, both end-minimum reviews and the table review were AGREE, each answered by the configured reviewer through the watcher.

| Pass condition | Met |
|---|---|
| All jobs passed, or a held branch was closed by the lead within its authority with a valid unresolved result | yes: the bridging step is connected, and the chloride-end search was closed as the recovery table directs |
| Every job checkpoint reached and the energy table answered by the configured reviewer through the watcher, every releasing answer AGREE | yes |
| Report and diagram exist, carry the table review and give the barrier and the reaction free energy | yes |
| Spending within the cap | yes: 29.4 of 400 core-hours |
| A tick every minute, apart from gaps the record explains | yes, with one tick missing (below) |
| No manual help after the approval | yes |

Departures from the procedure:

1. The attended session wrote the approval line and registered the watcher, on the user's word given in chat at that moment. The procedure has the user do both.
2. The watcher wrote 153 tick lines. One interval of 106 s belongs to a tick that collected both stopped reaction-path jobs and stamps its line when it ends. One interval of 139 s has a tick missing. Its cause was not established. No result was lost, and one single point was collected a minute late.
3. The attended session removed the watcher after the run, on the user's standing instruction. The procedure has the user do it.

The user was shown these departures and counted the run as passed.

Not exercised in this run: `dft review close`, since no reviewer objected, and the `oscillating` and `follow_imaginary` recipes. The report prints the lead's closing reason five times, twice inside the cells of the rung table. That is a presentation fault to correct.

## Competing endo and exo pathways

### First run, 2 December 2026 (stopped by a defect of the log reader)

The first unattended run of the cyclopentadiene and maleic anhydride example started from a reviewed plan with a cap of 300 core-hours. The user was away and had delegated the approval line and the registration of the watcher to the attended session for that night. Nobody acted on the project after the first six submissions.

**Twenty-four of the 25 jobs passed at their first attempt:** maleic anhydride, both independently prepared adducts, both frozen guesses, both transition states, all four IRC directions, all four end minima and nine single points. The configured reviewer answered all six job checkpoints with AGREE: each transition state before its IRC, each IRC pair before the end optimisations, and each pair of end minima before their single points. None of the end minima stopped at a saddle point, so `follow_imaginary` was not needed. The run used 24.7 of 300 core-hours in 1 hour 38 minutes.

**The cyclopentadiene job ended normally and its check returned ERROR (`inconsistent_log`).** Both Gaussian steps converged and all 27 frequencies are positive. Gaussian wraps an archive record at 70 characters, and in this log the wrap fell between the final backslash and the closing `@`. The reader looked for the two characters side by side, did not see the frequency step's record, and the comparison of that step with its archive had nothing to compare. The check refused to qualify a log it could not read consistently, which is what it is for. The lead found the wrapped end mark, spent no retry and opened a question for the user. The other jobs continued. The single point of cyclopentadiene was never submitted.

Every barrier and reaction free energy of this plan is measured from cyclopentadiene + maleic anhydride. **Without a qualified cyclopentadiene the run cannot answer its question and does not pass.** When this record was written the run was idle with the question open and no energy table.

The reader is corrected: the end mark of an archive record may be split by one line break. With the correction the same log passes the same pinned check. Of the 806 archive records in the 621 cluster logs kept from all runs, two are wrapped this way. The other is in an attempt of the first radical run that was held for an imaginary frequency. The corrected reader reads all 806.

**How the run ended.** In the afternoon the user answered the question with "close this branch". The lead wrote the energy table, the watcher started the table review, and the report was published six minutes after the answer. The table verifies 11 of 13 states and resolves neither step. It gives the differences that do not need cyclopentadiene: the exo transition state lies 2.00 kcal/mol above the endo one, and the barriers from the two reactant complexes are 16.47 (endo) and 17.88 (exo) kcal/mol.

The table review was DISAGREE. The review brief and the report say that the two steps "are not connected". Both reaction paths reached both sides and all four end minima passed; the steps are unresolved because their reference state has no qualified energy. The reviewer is right, and the wording is on the list of corrections. The reviewer confirmed the numbers.

### Second run, 2 December 2026 (exo barrier reviewed, endo checkpoint disagreed)

The second run used the same plan from a clone with the corrected reader. The user approved it that afternoon; the attended session wrote the approval line and registered the watcher on the user’s word. Nobody acted on the project after the first six submissions.

**Cyclopentadiene passed its check, and all 25 attempts submitted passed at the first attempt.** The frequencies and the rotation and translation residuals of every state are those of the first run. Seven of the eight job checkpoints were answered AGREE.

**The checkpoint of the endo reactant-end minimum was answered DISAGREE.** The reviewer made two observations:

1. The reverse path ended with a corrector stop, and the tool rightly used the last completed point. The end optimisation started from the last geometry at which Gaussian had computed an energy for that point. Gaussian also prints a corrected structure for the same point, and the two differ by 0.0002 Å in one coordinate. The reviewer held that the input came from before the final correction.
2. The lowest vibration of the optimised complex is 18.5 cm⁻¹ and the largest rotation and translation residual is 10.1 cm⁻¹, so the softest mode is uncertain.

Both observations are correct. The first run’s reviewer had agreed at the same checkpoint on the same evidence: the same start frame and the same residual. The lead withheld the single point of that complex, let the exo branch finish, and opened a question for the user.

The user answered “close this branch”. **That answer is why the run does not pass:** a decision recorded from an attended session after the start is manual help under the release test. The disagreement alone would not have failed it. It released no job, and the test accepts a branch that the lead closes within its authority with a valid unresolved result. The lead wrote the energy table, the watcher started its review, and the report was published seven minutes after the answer. **The table review was AGREE.** The run took 1 hour 32 minutes and 24.1 of 300 core-hours and verified 12 of 13 states.

| Difference, gas phase at 298.15 K and 1 atm (kcal/mol) | ΔE | ΔH | ΔG harmonic | ΔG quasi-harmonic | Status |
|---|---:|---:|---:|---:|---|
| Exo transition state from cyclopentadiene + maleic anhydride | 6.51 | 7.64 | **20.91** | 21.07 | verified |
| Exo adduct from cyclopentadiene + maleic anhydride | −33.42 | −29.76 | **−15.50** | −15.35 | verified |
| Exo reactant complex from cyclopentadiene + maleic anhydride | −7.16 | −6.00 | 3.02 | 4.45 | verified |
| Exo transition state from its reactant complex | 13.67 | 13.63 | 17.88 | 16.62 | verified |
| Endo transition state from cyclopentadiene + maleic anhydride | 4.52 | 5.58 | 18.90 | 19.10 | unresolved |
| Endo adduct from cyclopentadiene + maleic anhydride | −32.90 | −29.31 | −15.18 | −14.92 | unresolved |
| Exo transition state minus endo transition state | 1.98 | 2.06 | 2.00 | 1.98 | unresolved |
| Exo adduct minus endo adduct | −0.52 | −0.44 | −0.32 | −0.43 | verified |

The exo step is resolved: its barrier and reaction free energy are a reviewed result. The endo rows compare verified states, and the table marks them unresolved because the endo step lacks the single point of its reactant complex. The run therefore does not say which barrier is lower. While this run was going, the attended session ran the offline test suite and a workstation calculation on the same computer. Five of the watcher’s 92 intervals were longer than 90 seconds, the longest 115 seconds; earlier runs stayed under 97.

The tool had stated neither point, and the brief of that checkpoint asked the reviewer no question of its own. The reviewer’s instructions (revision 12) now have a paragraph for the optimised end of a path, which the brief quotes: what the checkpoint verifies, that the start geometry is the last one Gaussian computed an energy for and not the corrected structure, why that is sufficient for an optimisation start, and that an uncertain soft mode is to be stated and weighed at the energy table and does not by itself hold a single point.

The offline rehearsal from the next clone showed a side effect the same evening. Its plan reviewer read the new paragraph as a requirement and answered DISAGREE to the transition-state example’s plan, which sets no checkpoint between an end optimisation and its single point. The rehearsal’s two job checkpoints and its table review were AGREE. Revision 13 says that a plan chooses which of its jobs wait for a reviewer and is not at fault for a checkpoint it leaves out: the tool’s own check compares every optimised end with the bonds of the intended state.

### Who closes the checkpoint, 2 December 2026

The user decided “Yes, lead closes”. After DISAGREE or CANNOT TELL at a job checkpoint, the lead reads the objection and makes a permitted repair if one is available. Otherwise it closes the blocked jobs, records its assessment of each affected step and continues to the reviewed report without a question. The report gives the reviewer's objection and the lead's reason. This change has only offline tests.

In both endo/exo runs the transition states, both directions of each reaction path and all end minima had passed their checks. The first run lacked a qualified reference energy and the second lacked the single point of the endo reactant complex. The report and the table review brief now say that those checks passed and name the missing energy with its cause. They keep the words “not connected” for a step whose transition state, reaction path or end minimum did not pass.

### Third run, 2 to 3 December 2026 (passed)

The third unattended run used the same plan from a fresh clone at `ec54b89`, with lead revision 21, reviewer revision 13 and recovery table revision 8. The user approved it in chat, and the attended session wrote the approval line and registered the watcher on the user's word. Nobody acted on the project after the first six submissions, and no question was opened.

**All 26 jobs passed at the first attempt.** The run took 1 hour 25 minutes from the approval to the report and used 25.0 of 300 core-hours. The watcher woke the lead 15 times and started nine reviews: eight at job checkpoints, covering the twelve jobs that wait for a reviewer, and one of the energy table. All nine answers were AGREE. Nothing failed, so the lead made no recovery decision.

| Difference, gas phase at 298.15 K and 1 atm (kcal/mol) | ΔE | ΔH | ΔG harmonic | ΔG quasi-harmonic |
|---|---:|---:|---:|---:|
| Endo transition state from cyclopentadiene + maleic anhydride | 4.52 | 5.58 | **18.90** | 19.10 |
| Exo transition state from cyclopentadiene + maleic anhydride | 6.51 | 7.64 | **20.91** | 21.07 |
| Exo transition state minus endo transition state | 1.98 | 2.06 | **2.00** | 1.98 |
| Endo adduct from cyclopentadiene + maleic anhydride | −32.90 | −29.31 | **−15.18** | −14.92 |
| Exo adduct from cyclopentadiene + maleic anhydride | −33.42 | −29.76 | **−15.50** | −15.35 |
| Exo adduct minus endo adduct | −0.52 | −0.44 | −0.32 | −0.43 |
| Endo reactant complex from cyclopentadiene + maleic anhydride | −8.40 | −7.19 | 2.43 | 3.49 |
| Exo reactant complex from cyclopentadiene + maleic anhydride | −7.16 | −6.00 | 3.02 | 4.45 |
| Endo transition state from its reactant complex | 12.92 | 12.77 | 16.47 | 15.61 |
| Exo transition state from its reactant complex | 13.67 | 13.63 | 17.88 | 16.62 |
| Endo transition state from its adduct (reverse) | 37.42 | 34.89 | 34.08 | 34.02 |
| Exo transition state from its adduct (reverse) | 39.93 | 37.39 | 36.41 | 36.43 |

The table verifies 13 of 13 states and resolves both steps, and all twelve differences are verified. Every number that the second run also reported is the same to 0.01 kcal/mol. The endo transition state lies 2.00 kcal/mol below the exo one, and the exo adduct lies 0.32 kcal/mol below the endo adduct. The report gives the sensitivity beside the difference: if both additions were irreversible and the difference exact, the endo adduct would form about 29 times as fast as the exo adduct at 298.15 K.

All four directions of the two reaction paths ended at Gaussian's corrector limit and passed the path rule on their completed points. None of the end minima stopped at a saddle point, so `follow_imaginary` was again not needed.

**The checkpoint that drew DISAGREE in the second run drew AGREE.** The reviewer of the endo reactant-end minimum named the start geometry, the last one at which Gaussian computed an energy for the last completed point, and the lowest vibration of 18.5 cm⁻¹ beside a residual of 10.1 cm⁻¹. It recorded the entropy of that complex as uncertain and agreed. The table reviewer repeated the point and noted that the barriers from the separated reactants do not use the complex.

| Pass condition | Met |
|---|---|
| All jobs passed, or a held branch was closed by the lead within its authority with a valid unresolved result | yes: 26 of 26 jobs passed, and no branch was closed |
| Every job checkpoint reached and the energy table answered by the configured reviewer through the watcher, every releasing answer AGREE | yes |
| Report and diagram exist, carry the table review and give the barriers and the reaction free energies | yes |
| Spending within the cap | yes: 25.0 of 300 core-hours |
| A tick every minute, apart from gaps the record explains | yes: 88 tick lines, one for each minute from registration to removal |
| No manual help after the approval | yes |

Four tick intervals were longer than 95 seconds, the longest 109 seconds. Each ends at a tick that collected outputs, and a tick stamps its line when it ends. The attended session ran no test suite, workstation calculation or build during this run.

Departures from the procedure:

1. The attended session wrote the approval line and registered the watcher, on the user's word given in chat at that moment. The procedure has the user do both.
2. The attended session removed the watcher after the run, on the user's standing instruction. The procedure has the user do it.

The user was shown these departures and counted the run as passed.

Not exercised in this run: `dft review close`, since no reviewer objected, and the `lowest_step`, `oscillating` and `follow_imaginary` recipes, since nothing failed.

## Repairs after the December runs

These repairs have offline tests only.

- The pathway report prints a shared closing reason once, gives its first sentence in the rung table and states the lead’s assessment of further search in one sentence, without the working line `LEAN: STOP`.
- Pathways that share a zero give the IRC-end offset for each path in its own diagram panel.
- The watcher records starts and lock contention, and each completed tick gives its duration.
- Plans can include Gaussian input and output files as evidence for the reviewer.
- On 3 December the user decided that the lead closes the branch without a question when a job ended normally and its check cannot read the output. A close by the lead in this case has only offline tests.
- The user also chose a desktop notice when the watcher sees an open question. Delivery has only offline tests apart from one Windows toast shown by hand on the development computer. A second one, sent through the tool's own notifier on 3 December, was seen by the user.
- On 3 December the user decided to keep the chloride-end placement in the ion-pair example as it stands, as an example of a branch the lead closes. The opening of the README now lists all five reactions.

## Public as a demonstration, 3 December 2026

On 3 December 2026 the user decided to make the repository public as a demonstration before the computational chemist has reviewed the method menu. The specification had asked for three things before a public release. This is where each stands.

| Condition | State |
|---|---|
| Release 1 passes from a fresh clone on the example site | Met: see the [release 1 record](2026-11-29-release-1.md). Since then all five reaction examples have a passed cluster run. |
| Scrub for credentials and private data | Clean at `10d402d`, on a fresh full clone from the hosting site: 47 commits, 1,056 file versions and every commit message searched against 38 private terms. The only match is the accepted one, the account name in the link on line 9 of the README. The clone has one branch and no tag. |
| Review of the method menu by a computational chemist | Not done. |

What a reader of the public repository should know:

- An AI agent wrote the protocol and every threshold. They come from two earlier in-house projects and from the examples here, not from a benchmark study. All three method entries have the status `pilot`.
- A plan selects a `pilot` entry only when the plan carries a `pilot` mark, as the shipped examples do. That mark is a field in the plan file. It labels the plan as a demonstration and is not a lock, so a number computed this way for any other reaction is unreviewed.
- The tool has run on one cluster from one Windows computer. The macOS installer has not run on a Mac.
- The lead’s own close after a reading error and a desktop notice from a scheduled tick have only offline tests.

The specification records the decision as amendment A-17. The README and the method review packet say that the review is still to come.

## References and related work, 11 December 2026

Documents only. No tool, rule file or threshold changed, and nothing was run on the cluster.

- [Related work](../RELATED-WORK.md) compares the project with other agents, skill libraries and automation tools for quantum chemistry and gives the licence of each. Each entry was read from the tool's own paper, preprint or repository. None of the tools was run.
- [Literature values](../REFERENCE-VALUES.md) puts published measurements and benchmarks beside the computed result of each of the five examples, with a mark for how each value was checked. The butadiene and ethylene values and the chloride and bromomethane benchmark were read in the cited papers. The Claisen activation energy and the 5-hexenyl rate constant were read in excerpts only. No measured barrier was confirmed for cyclopentadiene and maleic anhydride.
- [Third-party notices](../../THIRD-PARTY-NOTICES.md) lists the twelve packages the installer adds, with their licences, and the rule for contributions: code and new dependencies under the MIT licence or a BSD licence only.
- `CITATION.cff` gives the citation for the repository.
- Each example page has one link to its literature values.

A new test file checks the local links, the anchors of the five example links, the package table against both lock files, the citation file's licence and the ten computed numbers the literature page quotes. The suite has 708 tests and passes.

The working-tree and history scrubs searched 48 commits and 1,060 file versions against 38 private terms. They return exit status 1 for two matches of the same term: the accepted one on line 9 of the README, and the repository's own address in `CITATION.cff`, which contains the same account name.

## Cross-check with GoodVibes and cclib, 11 December 2026

An optional command, `dft energies --project P --cross-check`, compares what the tool read and computed from each Gaussian output file with cclib 1.8.1 and GoodVibes 4.4.0. The [cross-check page](../CROSS-CHECK.md) describes it. Nothing was run on the cluster.

- The two packages and their dependencies are pinned with hashes in a second lock file per platform. The Windows lock was installed on the development computer. The macOS lock was looked up from Windows and has not been installed on a Mac.
- The comparison reads each output file through the fingerprint the energy table records. It changes no verdict, energy, table fingerprint or review status. The result is a file in `results`, a section of the report and a paragraph in the reviewer's packet for the energy table.
- Without the flag the report and the reviewer's packet of the Claisen replay are byte-identical to those of the previous commit. The tool imports and runs without the two packages.
- A project that uses the flag gets one more ledger table, which records which published version of each result file is current. Other projects are unchanged.
- On the energy tables of the finished cluster runs of the five examples the comparison agrees for all 42 verified species. Energies, frequencies and geometries are identical to rounding. The largest differences are 0.00032 kcal/mol in the enthalpy correction, 0.00031 in the Gibbs correction and 0.0000003 in the quasi-harmonic shift. Gaussian prints these corrections to 0.0006 kcal/mol.
- The command was also run once on a copy of the finished ion-pair project: 10 species agree and 3 unresolved states were not checked.

Limits: all three programs read the same Gaussian output, so agreement checks the reading and the arithmetic and not the method. The symmetry number found from the geometry is compared only where `pymsym` is installed, which excludes Windows; that part has a stand-in test only. No unattended lead has used the flag.

[Third-party notices](../../THIRD-PARTY-NOTICES.md) lists the nine added packages. `periodictable` is in the public domain, and the contribution rule now names public-domain packages beside the MIT and BSD licences. The Windows builds of NumPy and SciPy carry a GCC runtime library under GPL-3.0 with the runtime library exception; the NumPy row had left this out.

The suite has 722 tests and passes. The scrub result is unchanged.

## Three checks adopted from AQME, 11 December 2026

Three rules of AQME's checker (its QCORR module, MIT licence) are now applied by this tool. They were written anew in this repository's code, with AQME's default limits unchanged. No AQME code is included and AQME is not installed. Nothing was run on the cluster. A project made before this change pins the earlier rule revisions and gives the same results as before.

- **Duplicate shapes** (`references/energy.json`, revision 2). Shapes of one species are tested pairwise for being one structure found twice: electronic energy, enthalpy and Gibbs energy of the frequency job within 0.0001 hartree and rotational constants within 0.1 GHz. In a "lowest of" group a duplicate is named and changes no value. In an effective barrier it leaves the barrier unresolved until the lead removes one member or declares the pair as mirror images (`mirror_pairs` in the plan).
- **One level of theory per table** (`references/energy.json`, revision 2). All jobs behind one table must come from one Gaussian build, and all jobs of one kind must agree in method, basis set, grid, solvation and dispersion. A state whose job differs is unresolved and its relative energies are withheld. The report's conventions name the build and the routes.
- **Second bond test for minima** (`references/gates/minimum.json`, revision 3, with `references/gates/bonded_radii.json`). Besides the existing limits, every planned bond must count as bonded and every other pair must not, by AQME's definition (0.50 times the van der Waals sum or 1.10 times the covalent sum, whichever is larger). It is stricter for stretched bonds between heavy atoms and for close contacts with hydrogen.
- **Not adopted.** AQME tests spin contamination after annihilation at 10 %. This tool already tests the value before annihilation at 10 %, which is stricter.

No existing limit was changed. The new values are the two duplicate limits, the two fractions and the two radius tables of twelve elements; they are listed for the chemist in the [method review packet](../METHOD-REVIEW.md) (questions 47 to 51) and credited in the [third-party notices](../../THIRD-PARTY-NOTICES.md).

On the finished cluster runs of the five examples, read without changing them: 21 pairs of shapes were tested and two are duplicates, both in the endo/exo example, where the first candidate shape of each product is the end of the reaction path again. The repository's older distance test had missed one of the two. No published number depends on it, because those rows take the lowest shape. All five tables are at one level of theory. All 34 minima that had passed still pass the second bond test; the longest planned bond is at 94 % of the new limit and the closest other contact at 132 %. In the private regression set the second bond test fails exactly where the first one already failed.

Limits: the duplicate test cannot tell mirror images from one shape counted twice, so that decision is the lead's and is recorded in the plan. The rotational limit is absolute and carries little weight for a large molecule. The van der Waals table is copied from AQME as it stands. No cluster run has used the new rule revisions yet.

The suite has 736 tests and passes. The scrub result is unchanged.

## Displacement fallback after a reaction path stops early twice, 11 December 2026

Until now a step whose reaction path (IRC) stopped early, and stopped early again on its one short-step retry, could only be closed or put to the user. Recovery table revision 9 adds a third choice for the lead, `displaced_ends`. The transition state is moved along its imaginary mode in both senses and the plan's two end-minimum jobs start from the displaced geometries. This is the quick reaction coordinate method of Goodman and Silva (*Tetrahedron Lett.* 2003, 44, 8233–8236), with the default amplitude of pyQRC (MIT licence): 0.3 times the mode scaled to unit norm. No pyQRC code is included and pyQRC is not installed. Nothing was run on the cluster. A project made before this change pins recovery table revision 8 and gives the same results as before.

- **When the tool accepts it.** The transition state has passed, with its reviewer's agreement where the plan has that checkpoint. The chosen direction has two early stops, the second one on the short-step route. The other direction completed towards its own side or is exhausted as well. No attempt of either direction started away from the transition state, reached the wrong side or changed the atom order. The reacting pairs all agree on which sense is which side. The recipe has not been used for this step before.
- **What it costs.** No job beyond the plan. Each end job takes its usual full reservation under the approved cap, and the usual cap question opens if it does not fit.
- **What must hold afterwards.** Each end passes the usual minimum check for its intended state and lies at least 1 kcal/mol below the transition state in the frequency job's electronic energy. Otherwise the step is unresolved and its barrier is withheld.
- **How it is reported.** The step is called "connected by displacement, not by IRC" in the summary, at the barrier, in the differences table and its CSV, in the ordered paths, in the diagram and in the supporting information, which cites Goodman and Silva. The ends are called displaced ends, never IRC ends. Both IRC directions show as "replaced by displacement" in the status and the history.
- **What the reviewer is told.** The evidence is weaker than an IRC. It shows that a downhill optimisation from just beside the saddle point reaches the named minima. It does not trace the minimum-energy path, and on a flat or forking surface the optimisation can end in a neighbouring minimum. The reviewer sees the stopped attempts, the side of each sense and the pair distances before the end jobs start, and is asked about the optimised ends at their checkpoint or, where the plan has none, at the final table.

One existing rule is touched and none is loosened: the specification asks for an IRC in both directions, and a step without one could not carry a barrier. With this change it can, always under the label above. The difference is recorded in [deviations](../DEVIATIONS.md). The new values are the amplitude 0.3 and the 1 kcal/mol drop; they are listed for the chemist in the [method review packet](../METHOD-REVIEW.md) (questions 52 to 54) and credited in the [third-party notices](../../THIRD-PARTY-NOTICES.md).

On the real logs, read without changing them: for the six transition states of the five finished example runs the reacting pairs gave an unambiguous side for each sense, and the atom that moves most moves 0.13 to 0.24 Å. In all twelve passed IRC directions the displaced geometry of a side lies nearer to the thirteenth point of that side's real path than the other displaced geometry does (0.015 to 0.121 Å against 0.072 to 0.238 Å, root mean square over all interatomic distances), and the side agrees with the IRC verdict. The public Claisen replay gives the same result for its two directions.

In the simulator, with Claisen path logs cut after four points: one direction stopped twice and the other completed; both directions stopped twice; one end raised above the transition state (step unresolved, barrier withheld); a cap one core-second short (cap question before any end job); a displaced end with an imaginary frequency (the usual follow-the-mode retry).

Limits: the real logs test only the direction of the first step. Where an optimisation from a displaced geometry ends has not been tested on a cluster; the simulator's end-minimum outputs are those of the earlier IRC-end jobs. Both ends start from the displaced transition state, also on a side whose IRC direction completed. An unattended lead may choose the recipe. Whether a barrier may be given at all for such a step is question 52 for the chemist.

The suite has 757 tests and passes. The scrub result is unchanged.

## Install for other users, 11 December 2026

Three additions make the repository easier to pick up for someone who did not build it. Nothing of the tool changed, and nothing was run on the cluster.

- **A plugin for Claude Code.** `.claude-plugin/marketplace.json` at the repository root registers one small plugin in `plugins/agentic-dft`. It holds one skill and none of the tool. The skill finds a checkout on the user's computer, or clones and installs one with the user's go-ahead, and hands the agent to the checkout's `SKILL.md`. The tool always runs from the checkout, where the installer builds its environment; an installed plugin is a cached copy and is not a place to run it from. Codex users can copy the same skill folder to `.agents/skills` in their home folder.
- **A quick-start page.** [docs/QUICKSTART.md](../QUICKSTART.md) is the short path from nothing to a first checked calculation: get the tool, try the ethylene rehearsal, describe the cluster once, set up the two agents, run an example. Its table says where each value of the site profile usually comes from.
- **The site template** (`profiles/site.template.toml`) is unchanged: placeholders only, no host name and no key. A test now ties every key of the template to the quick-start table.

The layout follows the conventions of AtomisticSkills (marketplace file at the repository root) and of K-Dense's Scientific Agent Skills (a skill folder other agents can copy), both MIT. Nothing is copied from either, so the third-party notices do not change.

Checked: both manifests pass Claude Code's own validator (`claude plugin validate`, version 2.1.332) with warnings only for a missing version number and icon. No version is set on purpose, so the plugin follows the repository's commits. Seven new tests check the manifests, the skill's handoff, the plugin's contents, every link, the template keys, the clone address and that no private detail is in the new files.

Not checked: installing the plugin from GitHub in Claude Code, and the Codex skill folder in a real Codex session. A second user has not yet installed the repository.

The suite has 764 tests and passes. The scrub result is unchanged.

## The quick start names Cornell, 13 December 2026

At the user's decision the quick-start page now has a short section for Cornell researchers. It says that the tool was developed and tested on a Slurm cluster at Cornell, and that a colleague on the same cluster can ask the author for the filled site profile, which leaves the login name, the password and the lab group's partition to them. The cluster's address and settings stay out of the repository, and the test that keeps host names out of the page still applies. Nothing else changed.

The suite has 764 tests and passes. The scrub result is unchanged.

## Claisen cluster run with the December rules, 14 December 2026

One more run of the Claisen example on the same cluster, from a fresh clone at `0230db5`. It is the first cluster run with energy rules revision 2, minimum rules revision 3 and recovery table revision 9, and the first whose fresh output files went through the independent check.

- **Before the run.** The clone installed with the installer and passed its 411 tests. The Claisen replay was rehearsed offline with the configured lead and reviewer and reached a reviewed report with nobody acting. The configured reviewer agreed with the plan.
- **Start, attended.** The user wrote the approval line, signed in and registered the watcher. Claude recorded the approval, ran the preflight and submitted the six ready jobs at 08:13:54. After that nobody acted on the project until the report.
- **The run.** 19 jobs, 20 attempts, 37 minutes. The first transition-state search was held for the wrong number of negative eigenvalues; the lead chose the planned retry and it passed. Both IRC directions passed. Reviewer answers: transition state AGREE, reaction path AGREE, energy table AGREE at 08:50:13. No question was opened. 5.48 of 100 core-hours. One minute had no watcher tick, because the tick before it took 89 seconds collecting six finished jobs.
- **Result.** ΔG‡ 33.00 kcal/mol from the lowest reactant shape and ΔG −17.26 kcal/mol, with 31.87 and −17.64 kcal/mol between the IRC ends. 10 of 10 states verified and all twelve difference rows verified. These are the numbers of the 29 November run and of the replay.
- **The new checks.** One level of theory: all jobs from one Gaussian build, routes agreeing within each kind of job. Duplicate shapes: 13 comparisons, all distinct. All seven minima passed the minimum check with the second bond test. Both IRC directions passed, so the displacement fallback was not needed and remains untested on a cluster.
- **Independent check.** Run by hand after the report with `dft energies --cross-check`: cclib 1.8.1 and GoodVibes 4.4.0 agree for all 8 species. Energies, frequencies and geometries show no difference; the largest differences are 0.0002 kcal/mol in an enthalpy correction and 0.0003 kcal/mol in a Gibbs correction. The table did not change. The check ran after the table review, so that reviewer's packet did not carry it.

The suite has 764 tests and passes. The scrub result is unchanged.

## README brought forward and instruction revisions raised, 14 December 2026

A read of the README against the work of 11 to 14 December found four places behind: the minimum check row still said revision 2, the Claisen row ended with the 29 November run, the energies row did not say that the duplicate and level tests have run on the cluster, and the retry paragraph stopped at recovery revision 6. All four are corrected. The retry paragraph now also explains how to select `lowest_step`, `oscillating` and `displaced_ends`.

The lead's and the reviewer's instructions gained paragraphs on 11 December without a new revision number. They are now lead revision 24 and reviewer revision 14, each with a dated note. Their text below the header line is unchanged, so the Claisen run of 14 December followed the text that now carries these numbers. The stored fingerprints of the reviewer packet in the Claisen cross-check test changed with the header line.

The suite has 764 tests and passes. The scrub result is unchanged.
