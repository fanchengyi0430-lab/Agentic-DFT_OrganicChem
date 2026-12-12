# Method review packet

This packet is for the computational chemist who reviews the method menu and the scientific thresholds (requirement R-32 in [SPEC.md](SPEC.md), section 8). On 3 December 2026 the user decided to make the repository public as a demonstration before this review. The review decides whether a method entry may be used beyond the repository’s own examples.

Every value below was written by an AI agent (Claude). The protocol was carried over from two earlier in-house projects. The thresholds come from those projects, the examples in this repository and the published AQME defaults identified below. None of them comes from a benchmark study. Each rule file therefore says `"review_status": "awaiting computational-chemist review"`, and all three protocol entries have the status `pilot`, which makes them usable only for the repository's own examples. A user project needs an entry with the status `vetted`. Your review decides whether an entry gets that status.

## What is asked of you

Read the six sections below. Each one says what the tool does, gives the values it uses, and ends with numbered questions. For each question answer **agree**, **change** (with the value or wording you want) or **cannot tell** (with what you would need to see). Add anything the questions miss.

The users are organic chemists without computational training. They draw a reaction, approve a plan and a spending cap, and get back an energy table, a reaction-coordinate diagram and a report. They cannot judge a route line or a convergence setting, so the menu and the checks have to be safe without their help. Please review with that reader in mind.

The rule files are in `references/`. Section headings name the file. Worked examples with the tool's actual outputs are in `examples/ts-pilot/` (a Claisen rearrangement) and `examples/ethylene/`. Question 35 includes path evidence from the second cluster run of `examples/diels-alder/`.

## 1. Protocol

Files: `references/protocols/m062x-631gd-6311pgdp-gas.json` and `m062x-631gd-6311pgdp-gas-tight.json`. These two entries describe the same closed-shell chemistry. The second adds tight convergence and the routes for transition states, reaction paths, scans and stability tests.

| Setting | Value |
|---|---|
| Program | Gaussian 16 |
| Geometry and frequencies | M06-2X/6-31G(d) |
| Single-point energy | M06-2X/6-311+G(d,p) at that geometry |
| Phase | gas, no solvent model |
| Added empirical dispersion | none |
| Integration grid | `Int=UltraFine` in every job |
| SCF | `SCF=(Tight,MaxCycle=256)` |
| Minimum | `Opt=(Tight,CalcFC,MaxCycles=200) Freq=NoRaman` |
| Transition state | `Opt=(TS,Tight,CalcFC,MaxCycles=160) Freq=NoRaman` |
| Frozen-bond start for a transition state | `Opt=(ModRedundant,CalcFC,MaxCycles=100)`, with or without `Freq` |
| Reaction path (IRC) | `IRC=(force constants read or calculated, one direction per job, MaxPoints=80, StepSize=10)` |
| Wavefunction stability | `Stable` at the parent's geometry, guess read from its checkpoint |
| Electronic state | closed-shell singlet for the original entries |
| Doublet pilot | `um062x-631gd-6311pgdp-gas-tight.json` uses unrestricted M06-2X at both levels and tests stability on every energy-bearing geometry. Prepared for the radical ring closure. |
| Valid for | "closed-shell main-group" in the original entries and "open-shell main-group doublet" in the unrestricted entry |
| Citation | Zhao and Truhlar, Theor. Chem. Acc. 120, 215–241 (2008) |
| Limitations stated to the user | no solvent model; the quasi-harmonic value is a comparison only; not validated here for barrier accuracy |

In the two ion-pair runs Gaussian treated `MaxCycles` as an upper bound only. With 200, 160 or 240 requested, the printed allowance was the larger of 100 and six steps per atom. It allowed 100 steps for 5 atoms, 102 for 17, 108 for 18 and 138 for 23. A request of 100 reduced the 23-atom allowance to 100. Read the limit in the optimisation output.

Questions

1. Is this protocol acceptable as the first vetted entry for neutral, closed-shell organic reactions without charge separation, such as pericyclic reactions? If yes, which elements and which kinds of species should it be limited to? Anions, zwitterions and elements beyond the second row are our own doubts: the geometry basis set has no diffuse functions.
2. Should the entry add an empirical dispersion correction to M06-2X, or stay as it is?
3. Is a single-point basis set of 6-311+G(d,p) enough, or should the entry use a larger one?
4. Should the menu hold a second entry with a different functional so that an agent can report how much a result depends on the method? If so, which one would you choose?
5. Are tight optimization convergence and the ultrafine grid the right pair for M06-2X frequencies, in particular for low-frequency modes? Would you ask for a finer grid?
6. Is an IRC step of `StepSize=10` with at most 80 points per direction a sensible default?
7. The entry gives one citation. Which further citations should it carry (basis sets, program, thermochemistry conventions)?

## 2. Energies

File: `references/energy.json`.

- **Composite energy.** For each structure the tool adds that structure's own thermal correction to enthalpy or Gibbs energy, from its M06-2X/6-31G(d) frequency job, to its M06-2X/6-311+G(d,p) single-point energy.
- **Thermochemistry.** Gaussian's rigid-rotor and harmonic-oscillator values, with unscaled frequencies. Temperature comes from the project (the Claisen example uses 298.15 K). Pressure is 1 atm.
- **Low frequencies.** The harmonic Gibbs energy is the reported value. Beside it the tool prints a quasi-harmonic value in which each real mode's entropy is interpolated between the harmonic and the free-rotor value, with a reference frequency of 100 cm⁻¹ and an average moment of inertia of 1 × 10⁻⁴⁴ kg m². The enthalpy is not changed. The quasi-harmonic value never replaces the harmonic one.
- **Standard state.** Ideal gas at the plan's pressure for each separate molecule. A concentration correction of RT ln(C°RT/p°) per separate species is added only when the plan names a concentration. At 298.15 K and 1 mol/L that is 1.89 kcal/mol per species.
- **Symmetry.** The tool uses the rotational symmetry number that Gaussian prints. A disagreement with the rotational symmetry of the final geometry gives a warning with RT ln(expected/printed). A difference between the geometry and the plan gives a note. The printed number is used in both cases.
- **Conformers.** A state is represented by its lowest qualified conformer. Each conformer is optimized and gets its own frequencies and single point. A plan may also ask for an "effective barrier", the difference of Boltzmann-weighted free energies of the two sets of conformers.
- **Duplicate shapes (revision 2).** Before shapes of one species are compared or averaged, each pair is tested for being one structure found twice. Two shapes are duplicates when their electronic energy, enthalpy and Gibbs energy from the frequency job each differ by less than 0.0001 hartree (0.06 kcal/mol) and their rotational constants differ by less than 0.1 GHz (root of the summed squares). In a "lowest of" group a duplicate changes no value and is named in the table. In an effective barrier a duplicate leaves the barrier unresolved until the lead removes one member or declares the pair as mirror images of an achiral species, which are both counted. Counting one structure twice would shift a Boltzmann-averaged free energy by up to RT ln 2 (0.41 kcal/mol at 298.15 K). The test and both limits are the defaults of AQME's duplicate filter. See questions 47 and 48.
- **One level of theory per table (revision 2).** All jobs that feed one table must come from the same Gaussian build, and all jobs of one kind (frequency, single point, stability) must have the same method, basis set, integration grid, solvation and dispersion in their routes. A state whose job differs from the most common value is unresolved, and relative energies that use it are withheld. The list of compared items follows AQME's full check. Gaussian writes the route of a frequency step that follows an optimisation itself (`Geom=AllCheck Guess=TCheck SCRF=Check`), so `scrf=check` appears among the compared values of gas-phase jobs. See question 49.
- **Units and rounding.** Absolute energies in hartree, differences in kcal/mol, two decimals in tables and one in diagrams.

Questions

8. Should frequencies stay unscaled?
9. Which value should be the headline free energy: harmonic, as now, or quasi-harmonic? Are the reference frequency and the moment of inertia the ones you would use? Should the enthalpy get a low-frequency treatment too?
10. For a step with two separate reactants, should the tool keep the 1 atm ideal-gas convention by default and say so, or should a solution question default to 1 mol/L?
11. Is it right to take Gaussian's printed symmetry number and only warn on a mismatch? A structure that is slightly off its true symmetry is given a symmetry number of 1. This happened in the first Diels–Alder run: cyclohexene was given 1 where its half-chair has 2 (question 34).
12. Is "lowest conformer per state" acceptable as the default? When should Boltzmann weighting be required?
13. Two decimals in kcal/mol suggest more precision than the method has. Would you change the rounding or add a standing sentence about accuracy to every report? If so, what should it say?

Questions on revision 2

47. Are 0.0001 hartree and 0.1 GHz the right limits for calling two shapes one structure? The rotational limit is absolute, so for a large molecule the energy limit carries the test.
48. Mirror-image shapes pass as duplicates. Is it right to leave the decision to count both to the lead, recorded in the plan?
49. Should a different Gaussian build alone (same route) withhold relative energies, as now, or only give a warning?

## 3. Checks on each calculation

Files: `references/gates/*.json`. A check gives PASS, RETRY (a listed repair is tried), HOLD (an agent has to decide) or ERROR.

**Minimum** (`minimum.json`)

| Check | Value |
|---|---|
| Gaussian ends normally in the optimization and the frequency step | both |
| Convergence at the frequency geometry | all four criteria met; or forces met, displacements missed and predicted energy change at most 1 × 10⁻⁹ hartree |
| Number of modes | 3N−6, or 3N−5 for a linear species |
| Imaginary modes | none |
| One imaginary mode smaller than 50i cm⁻¹ | RETRY from a geometry displaced 0.1 Å along the mode |
| Any other imaginary mode | HOLD |
| Radical location (`spin.json`, revision 2) | For minima with declared centres the sum of their final frequency-step Mulliken spin densities must reach 0.5 per unpaired electron. A lower sum gives HOLD; densities missing from a completed frequency step give ERROR. A job that stopped before that step is judged by its other checks. |
| Planned bonds | between 0.65 and 1.3 times the sum of the covalent radii |
| Atoms not bonded in the plan | farther apart than 1.15 times the sum of the covalent radii |
| Planned bonds, second test (revision 3) | must count as bonded: closer than the larger of 0.50 times the sum of the van der Waals radii and 1.10 times the sum of the covalent radii in `bonded_radii.json`. For carbon–carbon that is 1.70 Å, where the first test allows 1.98 Å |
| Atoms not bonded in the plan, second test (revision 3) | must not count as bonded by the same definition. For carbon–hydrogen that is 1.40 Å, where the first test allows 1.23 Å; for hydrogen–hydrogen 1.09 Å, where the first test allows 0.71 Å |
| Stereochemistry | every planned descriptor is read back from the final geometry |

The second test is the bonded definition of AQME's isomerisation filter with AQME's own radius tables. It is applied to minima only, in addition to the first test. In the 34 passing minima of the five finished projects checked here the longest planned bond was at 94 % of the new limit and the closest unplanned contact at 132 %, so all 34 still pass.

**Transition state** (`transition_state.json`)

| Check | Value |
|---|---|
| Imaginary modes | exactly one, of at least 100i cm⁻¹ |
| Motion along each forming or breaking pair | projection of the mode on the pair's axis at least 0.1 of the whole mode |
| Direction | forming pairs change together, breaking pairs change together, and the two groups change in opposite senses |
| Share of the mode on the reacting atoms | at least 0.3 |
| Share of the mode on a group named as a spectator | at most 0.05 |
| An atom named as not transferring | stretch at most 0.05 and share at most 0.15 |
| Planned distance, angle and dihedral windows | all met |

A frozen-bond starting structure (`constrained.json`) gets the same mode check with a smaller minimum size of 50i cm⁻¹, and its frozen distance must end within 0.002 Å of the target.

**Reaction path** (`irc.json`)

| Check | Value |
|---|---|
| First point | same geometry as the transition state within 0.002 Å over all distances, same energy within 2 × 10⁻⁶ hartree |
| Length | at least 10 completed points |
| Energy drop from the transition state | at least 1 kcal/mol |
| Change of the main reacting distance | at least 0.2 Å |
| Two directions | opposite changes of the main pair, in the planned sense |
| End of the path | each end is then optimized to a minimum and compared with the intended reactant or product |

**Same structure** (`same_minimum.json`): same atom order and bonds, root-mean-square distance difference at most 0.05 Å, largest difference at most 0.2 Å, energy difference at most 0.1 kcal/mol, and the same stereo descriptors. A distance comparison alone cannot tell mirror images apart.

**Single point** (`single_point.json`): geometry identical to the parent within 0.0001 Å, SCF converged, the protocol's route. Revision 2 applies to plans with a one-atom species, a comparison of counterion placements or an open-shell species; other plans keep revision 1. It also requires the route in the log to be the route of the input the tool generated, which for a single point from a checkpoint ends in `Geom=AllCheck Guess=Read`; it applies the planned placement windows; and for a species of one atom it checks element, charge and multiplicity in place of the comparison with a parent.

**Open shells** (`spin.json`, `stability.json`): ⟨S²⟩ before annihilation within 10 % of S(S+1), otherwise HOLD. A reported wavefunction instability gives HOLD. Neither check changes the method by itself. Both checks ran in the radical example.

AQME tests ⟨S²⟩ after annihilation against the same 10 %; this tool tests the value before annihilation, which is the stricter of the two (in the radical example the values before annihilation reach 0.808 and those after stay at 0.750 to 0.751), so nothing was changed.

**Internal consistency of an output file** (`log_consistency.json`): temperature, pressure, the sum of electronic energy and thermal correction, and the final geometry must agree between the places where Gaussian prints them.

Questions

14. Is 50i cm⁻¹ the right limit below which an imaginary mode of a minimum is treated as numerical noise and repaired by displacement? Is a displacement of 0.1 Å sensible?
15. Is the convergence exception (forces met, displacements missed, predicted change at most 1 × 10⁻⁹ hartree) acceptable for floppy molecules?
16. A transition state needs an imaginary mode of at least 100i cm⁻¹. This rejects flat transition states, for example some rotations and loose ion-pair steps. Should the limit be lower, or depend on the kind of reaction?
17. Are the mode-pattern limits (0.1 projection, 0.3 share on the reacting atoms) reasonable? They were carried over from earlier in-house work and have been applied in this repository to one [3,3]-sigmatropic shift.
18. For the reaction path, are 10 points, a 1 kcal/mol drop and a 0.2 Å change enough to say which way a path leads, given that each end is then optimized and compared with the intended structure?
19. Is "same structure" well defined by 0.05 Å, 0.2 Å and 0.1 kcal/mol?
20. Is 10 % the right tolerance for spin contamination before annihilation? Should it differ between minima and transition states?
21. Should a stability test be required for every transition state of a closed-shell reaction, or only when an agent suspects diradical character? Today it runs only when a plan asks for it.

Questions on revision 3

50. Is AQME's bonded definition a sound second test for minima? Are there ordinary organic minima it would stop, for example a short strong hydrogen bond with an O···H distance below 1.31 Å?
51. The van der Waals table is copied from AQME, which calls it Bondi's; its hydrogen radius is 1.09 Å, not Bondi's 1.20 Å. Should the values be replaced by a set you prefer?

## 4. Automatic repairs

Recovery table revision 9 is in `references/recovery.json`. A job gets at most three attempts unless the plan says otherwise. At a step-limit stop the lead reads the last 30 optimisation steps and verifies the intended state at the lowest-energy step, including geometry windows and counterion placement. A third stop, a lost structure or placement, or a stop of a transition-state or frozen-distance job closes the branch.

| Failure | Repair |
|---|---|
| Minimum still falling in energy with shrinking forces at the step limit | restart from the last geometry |
| Error in internal coordinates | restart from the last geometry, then in Cartesian coordinates |
| SCF did not converge | `SCF=(Tight,XQC,MaxCycle=512)` |
| Convergence lost at the frequency geometry | restart from the last geometry |
| Small imaginary mode | displace 0.1 Å along the mode |
| A minimum that ends at a saddle point (imaginary mode of 50 cm⁻¹ or more, bonds as intended; a missed convergence recheck at that point is tolerated) | after a look by the lead agent: move the atoms 0.25 Å along the mode and optimise again; a soft mode that survives the push can reach the two grid rungs below |
| A soft imaginary mode survives the displacement at unchanged energy | use `CPHF(Grid=UltraFine)` at the last geometry, then displace on `Int=SuperFine` with the same second-derivative grid if needed. The first step settled the mode in an attended one-state cluster pilot. On 1 December an unattended lead chose the displacement and first grid step with the same result. The second grid step awaits a cluster run |
| Minimum at its step limit without steady progress, with the intended structure at its lowest point | restart from that step on the same route (`lowest_step`). If the restart also reaches the limit, check its lowest step and restart there with `RecalcFC=20` (`oscillating`). Each recipe is available once. On 2 December an unattended lead chose `lowest_step` for an end minimum that had reached 138 steps, and the restart passed. `oscillating` awaits a cluster run |
| Transition-state search stopped for the wrong number of negative eigenvalues | restart from a step the agent names with `MaxStep=10`, then with `NoEigenTest` and `MaxStep=10` |
| Reaction path stopped early | one retry in the same direction from the transition-state checkpoint, with `StepSize=5` and `MaxPoints=40` (recovery revision 5) |
| Reaction path stopped early again after its retry | after a look by the lead agent: move the transition state along its imaginary mode in both senses (0.3 times the unit-norm mode, about 0.13 to 0.24 Å for the atom that moves most in this project's transition states) and optimise each end with the plan's end-minimum job (`displaced_ends`, recovery revision 9). The side of each sense is read from the reacting pairs; the recipe is refused if they disagree. Each end must pass the minimum check for its state and lie at least 1 kcal/mol below the transition state. The step is reported as "connected by displacement, not by IRC". Method: quick reaction coordinate (Goodman and Silva 2003), amplitude from pyQRC. No cluster run has used it |
| Out of memory or disk | new resources from the plan, not a retry of the same job |

On the six transition states of the five finished example runs, the side read from the reacting pairs agreed with the side the real IRC reached in all twelve directions, and each displaced geometry lay closer to the IRC path of its own side than to the other (compared over all interatomic distances). This tests the direction of the first step only. It does not test where an optimisation ends, which needs a cluster run.

Questions

22. Is any repair unsafe to run without a person looking, in particular `NoEigenTest`, or following an imaginary mode of 50 cm⁻¹ or more down to a minimum?
23. Which common failure has no repair here and should have one?

52. May a step whose path is "connected by displacement, not by IRC" carry a barrier in the table at all, or should the number be withheld until an IRC completes?

53. Is 0.3 times the unit-norm mode the amplitude you would use? pyQRC reports 98.9 % agreement with IRC ends at 0.3 on 544 transition states, 97.8 to 98.2 % at 0.1 and 98.2 to 98.7 % at 0.5.

54. Should an unattended lead be allowed to choose this fallback, as now, or only an attended session?

## 5. Preparing 3D structures

File: `references/geometry-preparation.json`.

Conformers of a minimum are generated with RDKit's ETKDG embedding and MMFF94: at most 30 per structure, a fixed random seed, pruned at 0.2 Å, and then ranked again with the protocol's own optimization. Connectivity and stereochemistry are read back from the 3D coordinates and compared with the drawing. A transition-state start is built by an agent from a qualified minimum, with the forming bond frozen at a chosen distance, and has to pass the frozen-bond check in section 3.

Questions

24. Is a force-field search with at most 30 conformers enough before the DFT ranking, for molecules of up to about 50 atoms? Would you require a semiempirical step in between?
25. How many of the lowest conformers should go to DFT, and within what energy window? Today the plan's author chooses.

## 6. Classes planned after the first release

The first release covers closed-shell main-group reactions and is tested on a Claisen rearrangement and on butadiene plus ethylene. Three more classes are planned, each with its own test reaction. Transition metals are deferred.

| Class | Test reaction | What the menu lacks today |
|---|---|---|
| Competing pathways | endo and exo addition of cyclopentadiene to maleic anhydride | nothing known; the result depends on a small energy difference, which the report now states with its sensitivity (the example ran on the cluster in December 2026: both pathways connected, the endo transition state 2.00 kcal/mol below the exo one) |
| Ion pairs and explicit counterions | halide substitution on a methyl halide with a tetraalkylammonium counterion | a solvent model, diffuse functions in the geometry step |
| Radicals and open shells | ring closure of the 5-hexenyl radical | a first cluster run with the prepared unrestricted doublet pilot |

Questions

26. For competing pathways, differences of a few tenths of a kcal/mol decide the answer. What should the report say about how far such a difference can be trusted with this protocol?
27. For ion pairs, which solvent model, which basis set and which standard state would you put in the entry? Should geometries be optimized in the solvent model?
28. For radicals, is unrestricted M06-2X with the two checks in section 3 enough, or would you require something more?
29. Is there a class of everyday organic reactions that this plan leaves out and that you would add before transition metals?
30. Is unrestricted M06-2X with these two basis sets acceptable as a pilot level for additions of carbon-centred radicals, and is a limit of 10 % above S(S+1) for S² before annihilation the right one?
31. Is a summed Mulliken spin density of at least 0.5 on the planned centre a sensible test that a minimum is the planned radical?
32. **Ion pairs without a solvent.** The ion-pair example runs in the gas phase because the menu has no solvent entry. (a) Which solvent entry should be added first for ion-pair chemistry, and with what rule for the low-frequency motions of a loosely held counterion? (b) Is the 6-31G(d) geometry level acceptable for halide ion pairs and their substitution transition states, or should such plans require diffuse functions in the geometry level (a new entry and a new level in the cluster program's allow-list)? (c) Free monatomic ions get ideal-gas translational terms computed by the tool, checked against the numbers a Gaussian frequency job prints for one atom. Is that acceptable in place of a frequency job?
33. Under the doublet entry the wavefunction stability is tested at the geometry level only, with 6-31G(d). The 6-311+G(d,p) single point starts from that tested wavefunction (`Guess=Read` from the same checkpoint, which the single-point check now requires in the log) and is not tested again. Should the single-point wavefunction get its own stability test?
34. **Starting geometries with symmetry.** Structure preparation makes a force-field starting geometry exactly symmetric when it is symmetric to within 0.005 Å and the symmetry includes a rotation axis. Two results of the first Diels–Alder run on the cluster are the reason. Gaussian's symmetry step stopped with "Logic error in ASyTop" on an ethylene geometry that was symmetric to 2 × 10⁻⁶ Å. And cyclohexene, started with its twofold axis off by 2 × 10⁻⁶ Å, was treated as C1 and given symmetry number 1, which lowers its free energy by RT ln 2 = 0.41 kcal/mol (question 11). Geometries whose only symmetry is one mirror plane or the inversion are left as the force field gives them: their symmetry number is 1 either way, and five of them have run without a failure. (a) Should those be made exact as well? (b) Is an exactly symmetric start acceptable as the default for a minimum search? It keeps the search in that symmetry and can end at a symmetric saddle point, which the frequency check then holds. (c) Would you rather change the route (Symmetry=Loose, or NoSymm with the symmetry number supplied by the plan) than the coordinates?

35. **Reaction path stopped by the corrector.** In the forward ring-closure path, Gaussian completed nine points. The C1–C5 distance increased from 2.236 Å at the transition-state checkpoint to 2.779 Å at the ninth point. At the next point the correction fell steadily from 0.0456 to 0.0179 over 20 iterations against a limit of 0.0100. When the run was continued by hand, repeating the forward input reproduced the failure. The retry from the transition-state checkpoint at half the step size (`StepSize=5`, `MaxPoints=40`) passed the path rule. In the second Diels–Alder run both directions reached the corrector limit, after 16 and 21 completed points, and both passed the existing rule. When the corrector stops before enough points have been completed, is one retry at half the step size appropriate? Should raising the corrector's iteration limit be an alternative or a second rung?

36. A terminal CH₂ group gave one imaginary mode of 50.7i cm⁻¹ at a stationary point. After displacement by 0.25 Å the optimisation started 853 microhartree higher, never went below the end-point energy, and returned to the same energy to nine decimal places with a mode of 50.7005i cm⁻¹. In the attended one-state pilot, both the product and its 0.25 Å repeat were held at −235.072035019 hartree, with lowest mode pairs of −50.6833 and 51.8520, then −50.7371 and 51.8411 cm⁻¹ (before projection the soft mode stood at −63.6008 and −63.6371 cm⁻¹). At the repeat geometry, `CPHF(Grid=UltraFine)` gave the same energy, modes of 38.3846 and 109.9733 cm⁻¹ (38.7613 and 110.0296 before projection), and a PASS. The pilot did not exercise the second grid step, unattended choice of the steps, withdrawal of a retry or refusal of an input that had already failed. On 1 December the unattended lead reproduced the pilot by choosing the displacement and then the first grid retry, which gave modes of 38.39 and 109.96 cm⁻¹ at the same energy. Is recomputing the frequencies with `CPHF(Grid=UltraFine)` at the same geometry, then `Int=SuperFine` after a displacement, the right response to a soft imaginary mode that survives a displacement at unchanged energy? Are 100 cm⁻¹ and an energy difference of 10⁻⁶ hartree the right limits for "came back to the same point"? Is mixing one state's SuperFine thermal correction with UltraFine corrections for the others acceptable, given that every state's electronic energy comes from a single point at the protocol's grid? (Gaussian's own advice is to use the same grid for all energies that are compared.)
37. The protocols use SG1 for second derivatives by default. In the pilot the finer grid moved an already real mode by 58 cm⁻¹ and lowered this state's free energy by 0.53 kcal/mol with harmonic corrections and 0.37 kcal/mol with quasi-harmonic corrections. The frequency step took 4.7 minutes instead of 1.5 on eight cores. A state with a soft mode can pass on SG1 with a shift of this size going unflagged, and a table can mix its correction with one computed on a finer grid after a hold. The 1 December report marks the cyclopentylmethyl end of the path, its product reference, as the only state with UltraFine frequencies in a table whose other states used SG1. Should every state's frequency route use `CPHF(Grid=UltraFine)` at about three times the cost, or when is it sound to mix the grids?
38. Gaussian printed 1 for a boat-like structure with a mirror plane and 2 for a half-chair of the same species with a twofold axis. The comparison uses a maximum same-element displacement of 0.005 Å after a proper rotation. The expected symmetry number is now taken from each state's own geometry. Is the tolerance right for optimised structures, and should the plan's per-species number be dropped?

39. Since pass 19 a difference row for an unresolved or closed step keeps the numerical difference when its states are verified and labels the row `unresolved`. Step barriers, effective barriers and rankings are still withheld. Should readers see those numbers, or should those rows be blank?
40. The check records the lowest frequencies Gaussian prints before it projects out translations and rotations, and tells the rotations and translations from the lowest vibrations by nearest match, in order, to the projected frequencies. A pure translation or rotation should have zero frequency. In the two held pilot attempts the largest such residual was +29.2 cm⁻¹ beside a lowest real mode of 51.9 cm⁻¹, and the soft mode itself stood at −63.6 cm⁻¹ before projection against −50.7 cm⁻¹ after it. On the finer grid the largest residual was +12.5 cm⁻¹ beside a lowest mode of 38.4 cm⁻¹. In the Claisen example the seven minima have largest residuals of 8 to 19 cm⁻¹ beside lowest modes of 44 to 93 cm⁻¹, the saddle has −12.9 cm⁻¹ (its first value before projection, −575.7170 cm⁻¹, is the reaction mode), and the frozen-distance guess, which is not a stationary point, has +51.4 cm⁻¹. Is the nearest-match separation sound when a soft mode and a residual are of similar size? Should a minimum or transition-state check warn or hold when the largest residual is comparable to the lowest real vibrational frequency, or above a fixed size? What ratio or cutoff in cm⁻¹, and which action?

41. **Restarting a minimum at the step limit.** In two ion-pair runs from the same inputs the bridging reactant and product ends each converged once and stopped once. The product's last 30 steps reached 0.79 kcal/mol above its lowest point, with a monitored distance spanning 0.030 Å. Restarting from the low point on the original route found the product minimum. A repeat after the frequency-geometry recheck verified it. Should the lead use the lowest-energy step whenever the intended bonds and placement survive but progress has stalled, without a cutoff on the last 30 energies or distances? If that restart also runs out of steps, is `RecalcFC=20` the right second and final restart? That route still awaits a cluster run.

42. **Does the chloride-end placement warrant a second search?** With both reacting carbon–halogen distances frozen, N···Br fell from 6.51 to 3.82 Å in 100 steps and N···Cl reached 4.70 Å. The chloride-end windows were 6.0–8.0 Å for N···Br and 3.0–4.4 Å for N···Cl. The separate bridging guess gave a verified saddle with N···Br at 3.979 Å and N···Cl at 4.256 Å. Is a chloride-end stationary arrangement plausible at this level? Should the guess also hold the cation before releasing all constraints for the saddle search, or should the chloride-end placement be dropped from the example? On 2 December the user chose to keep it with a guess that also freezes N···Br at 6.51 Å. In a workstation check at M06-2X/def2-SVP that guess converged with one imaginary mode, and the search released from it moved the cation to the bridging position (N···Br 4.45 Å) and converged there, with the substitution mode at 444i cm⁻¹ and a second imaginary mode at 37i cm⁻¹. Is that enough to report the chloride-end placement as not a separate transition state, or would you look further, for example at other orientations of the cation? [Ion-pair cluster record](releases/2026-12-01-after-release-1.md#ion-pair-substitution)

43. **End minima of loose ion-pair complexes.** Given that each end converged in only one of the two full runs, should these end minima be optimised to tight criteria at all? Should force constants be recalculated along the optimisation from the outset?

44. **Which geometry of a path's last point starts the end optimisation?** For each point of a reaction path Gaussian computes an energy at one or more geometries and then prints a corrected structure, at which it computes no energy. The tool starts the end optimisation from the last computed geometry of the last completed point. In the second endo/exo run the two differed by 0.0002 Å in one coordinate, and a reviewer disagreed at that checkpoint. Is the computed geometry an acceptable start, or should the corrected structure be used? At the same checkpoint the lowest vibration of the optimised complex was 18.5 cm⁻¹ beside a largest residual of 10.1 cm⁻¹ (question 40). The reviewer's instructions now say that such a soft mode is stated and weighed with the energy table and does not by itself hold the single point at that geometry. In the third run the reviewer named both facts and agreed. Is that the right place for it? [Endo/exo cluster record](releases/2026-12-01-after-release-1.md#competing-endo-and-exo-pathways)

45. **Closing a pathway after a checkpoint objection.** Should the unattended lead close the pathway on one reviewer’s objection when no permitted repair remains, without asking the user, given that the same end-minimum evidence drew AGREE in one run, DISAGREE in the next and AGREE in a third? [Endo/exo cluster record](releases/2026-12-01-after-release-1.md#competing-endo-and-exo-pathways)

46. **Closing a branch after a reading error.** Should an unattended lead close the branch without asking the user when a job ended normally and the tool cannot read its output? In the first endo/exo run the lead asked the user, whose only workable choice was to close the branch. [Endo/exo cluster record](releases/2026-12-01-after-release-1.md#competing-endo-and-exo-pathways)

## How your answers are recorded

Send back this file with your answers written under the questions, or a separate note that uses the question numbers. Say whether you agree to be named in the repository.

For every accepted or changed value the corresponding rule file gets a new revision, and its `review_status` becomes "reviewed by a computational chemist" with the date. A protocol entry you accept gets the status `vetted` and the limits you set. A value you answer with "cannot tell" keeps its present status, and the entry it belongs to stays `pilot`. A copy of your answers is kept under `docs/method-reviews/`.

Two further files hold wording, not thresholds: references/si.json (the methods paragraph and its citations) and references/plain-language.json. Corrections to either are welcome.
