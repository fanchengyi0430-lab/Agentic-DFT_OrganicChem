# Cluster tests after release 1

The 5-hexenyl radical ring closure passed on 1 December 2026. It is the first open-shell pathway to run from a drawing to a reviewed report on the cluster with nobody acting after the attended start. This record draws on the run's report, state and differences tables, and the supervising agent's account of the watcher. [Radical ring-closure example](../../examples/radical-closure/README.md)

The ion-pair and competing endo/exo examples have yet to run on a cluster. The two reactions of release 1 have their own [test record](2026-11-29-release-1.md).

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

The second finer-grid retry (`Int=SuperFine`), withdrawal of an unsubmitted retry and refusal of a retry that repeats a failed input still await a cluster run. The run predates `4ae09d3`. The watcher's check for an ended lead, the `lead` question and the measurement of rotational and translational residuals in real checks also await a cluster run.

#### Scrub

At `4ae09d308254dc3c45e7aa360267a0fa11fc0898` the working-tree and history scrubs found no hits. The history scrub covered 28 reachable commits and 892 distinct file versions.
