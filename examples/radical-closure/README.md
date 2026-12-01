# Ring closure of the 5-hexenyl radical

**First cluster run, 30 November 2026: not passed, no barrier yet.** The forward IRC stopped before the required tenth point and the run stalled there. Continued by hand, repeating the same input failed again; restarting from the transition-state checkpoint with `StepSize=5` and `MaxPoints=40` passed the path rule with 29 points, and recovery revision 5 uses that shorter step for the first retry. The open-chain end of the path was verified. The product end, the cyclopentylmethyl radical, was held twice with one imaginary mode of 50.7i cm⁻¹ on the terminal CH₂ group: moving the atoms along the mode and optimising again returned the same structure at the same energy. The report verifies 8 of 10 states and leaves the step unresolved. The five separately located minima, the transition state (622.4i cm⁻¹), their single points, the spin checks and the wavefunction stability jobs passed.

In a separate attended one-state cluster pilot on 30 November, the held product end returned to the same energy and imaginary mode after a 0.25 Å displacement. Recomputing the frequencies there with `CPHF(Grid=UltraFine)` gave two lowest modes of 38.4 and 110.0 cm⁻¹ and the minimum passed. The second grid step and an unattended lead choosing the steps still await a cluster run.

## The question

What are the free-energy barrier and the reaction free energy of the 5-exo ring closure of the 5-hexenyl radical to the cyclopentylmethyl radical through the chair-like transition state, in the gas phase at 298.15 K and 1 atm?

## Atom numbers

| Carbon | Position in the reactant | Attached hydrogen(s) in all three structures |
|---|---|---|
| C1 | Radical CH2 | H7, H8 |
| C2 | Chain CH2 beside C1 | H9, H10 |
| C3 | Middle chain CH2 | H11, H12 |
| C4 | Chain CH2 beside the alkene | H13, H14 |
| C5 | Inner alkene CH | H15 |
| C6 | Terminal alkene CH2 | H16, H17 |

C1 bonds to C5. The C5=C6 double bond becomes single, and the unpaired electron moves from C1 to C6. All 17 atoms keep their numbers through the path.

## The structures and where each came from

| Species | Origin | Contributor | Radical centre |
|---|---|---|---|
| 5-Hexenyl radical | user-drawn, fragment 10 | user | C1 |
| Cyclopentylmethyl radical | user-drawn, fragment 40 | user | C6 |
| Chair-like 5-exo transition state | literature | agent | Shared during bond formation, with no single centre declared |

Both drawings stand in for structures supplied by the chemist. Check the radical dots, numbering and bond changes before approving the plan. [ChemDraw drawing](radical-closure.cdxml) · [Structure read-back](readback/readback.md)

Beckwith's guidelines and Spellmeyer and Houk (*J. Org. Chem.* **1987**, *52*, 959–974) give the chair-like approach. The lead chose the starting coordinates and the 2.25 Å distance. In the plan's source text, FILE refers to `ts_guess.xyz` and FILE.json to `ts_guess.json`. All three species are neutral C6H11 doublets with expected rotational symmetry number 1.

## The steps

1. Optimise three independently prepared shapes of the chain and two of the product ring, with frequencies. Each qualified shape gets its own single point and geometry-level wavefunction stability test.
2. Optimise the chair guess with C1–C5 held at 2.25 Å and compute frequencies. Release the distance for the transition-state optimisation. Its single imaginary mode must move C1 and C5 together. The reacting core comprises C1 and C5, their neighbours C2, C4 and C6, and the attached hydrogens H7–H10 and H13–H17. These neighbouring groups can move with the forming bond. C3 and H11–H12 are farthest from it and form one spectator group, limited to 5 % of the mode. In the lead’s own check of this transition structure, with another program at the same functional and basis set, that group carried 2 % of the mode. All eleven hydrogens are checked for transfer from their own carbons. Two torsions of the six-carbon loop, taken without sign, tell the chair from the boat after optimisation: C3–C4–C5–C6 (about 140° in the chair, about 85° in the boat) and C6–C1–C2–C3 (about 55° against less than 10°), again from the lead’s check of both structures. The guess and the transition state must keep the first between 115° and 165° and the second between 30° and 80°. A search that ends in the boat fails its window and is held.
3. Compute a single point and test stability on the transition-state checkpoint. After review, follow the IRC in both directions. The changes in C1–C5 identify which direction reached each side.
4. After review of the IRC, optimise each end with frequencies and check its graph and radical centre. Test its wavefunction stability and review the end minimum before its single point.
5. For each of the eight energy states, require a qualified optimisation, its single point and a passed stability test on the same optimisation attempt. Check S² for every job. At each minimum also check that the planned centre carries a Mulliken spin density of at least 0.5.
6. Report the barrier and reaction free energy from the lowest located shapes, including the IRC ends among the candidates on each side. Give the connected forward and reverse barriers and reaction energy between the IRC ends, and show how the independently prepared shapes compare with their respective ends. A missing member leaves its “lowest of” comparison unresolved.

## Method

`um062x-631gd-6311pgdp-gas-tight`, revision 1. The protocol uses tight optimisation, an ultrafine grid and harmonic free energies, with quasi-harmonic values alongside for comparison.

The 5-hexenyl radical, the transition state and the cyclopentylmethyl radical are neutral main-group doublets of 17 atoms in the gas phase, which is the class this protocol entry admits. Unrestricted M06-2X with a 6-31G(d) geometry and a 6-311+G(d,p) single point is the open-shell counterpart of the level this tool was built and tested with. The entry is a pilot entry: it has not been validated for radical barriers, spin contamination is checked against a limit and not removed, and every state's wavefunction is tested for stability at the geometry level, with 6-31G(d); the single point starts from that tested wavefunction and is not tested again. Only the chair-like 5-exo path is computed.

## Cost

Each job requests 8 cores, 8 GB for Gaussian and 10 GB from Slurm. First attempts total 570 minutes. The rehearsal site's five-minute margin on each of 27 jobs brings that to 705 minutes on 8 cores, or **94 core-hours**. The hard cap including retries is 150 core-hours, which leaves 56 for repeats. There is no measured runtime for this example.

| Kind | Jobs | Planned minutes per job | Ceiling in minutes |
|---|---:|---:|---:|
| Shape minimum | 5 | 20 | 20 |
| Single point | 8 | 10 | 10 |
| Stability | 8 | 10 | 10 |
| Frozen guess | 1 | 30 | 60 |
| Transition state | 1 | 40 | 80 |
| IRC direction | 2 | 90 | 180 |
| End minimum | 2 | 30 | 60 |

Each search rung allows three attempts. The frozen guess allows 50,400 core-seconds (3 × 8 × 35 × 60). The transition-state search allows 64,800 core-seconds (3 × 8 × 45 × 60). The plan checker gives no warning.

## How the starting structures were made

From the repository root with the structures extra installed, use fresh output folders for the read-back, preparation and guess.

```text
python examples/radical-closure/make_drawing.py
python dft structures read --request examples/radical-closure/structures.json --output NEW_READBACK
python dft structures prepare --request examples/radical-closure/structures.json --output NEW_PREPARED
python examples/radical-closure/build_ts_guess.py NEW_GUESS
```

ETKDGv3 requested 30 embeddings per species with seed 20261113 and 0.2 Å pruning. MMFF94 had parameters for both radicals. Fourteen chain candidates and six ring candidates passed the preparation checks. The lead took the lowest distinct MMFF94 energies, skipping repeated or mirror-related shapes. Each named XYZ is a byte copy of the indicated file under `prepared/`. Torsions in degrees follow the written atom order.

| Starting shape | Prepared XYZ | Candidate | C1–C2–C3–C4 | C2–C3–C4–C5 | C3–C4–C5–C6 |
|---|---|---:|---:|---:|---:|
| hex_c1 | hex/seed.xyz | 12 | −179.6 | −179.4 | −118.2 |
| hex_c2 | hex/candidate-7.xyz | 7 | −176.5 | −66.7 | +120.0 |
| hex_c3 | hex/candidate-5.xyz | 5 | +179.6 | +179.9 | +0.2 |
| cpm_c1 | cpm/seed.xyz | 5 | 0.0 | +24.9 | −162.4 |
| cpm_c2 | cpm/candidate-0.xyz | 0 | 0.0 | +24.0 | +82.2 |

The guess generator reads the prepared product rings, stretches C1–C5 and tries both alternating torsion patterns for each ring. It releases all torsion restraints and relaxes each geometry with only C1–C5 restrained. Seven of twelve starts converged to a chair. It takes the lowest MMFF94 chair, from product candidate 5, and sets the distance exactly. In the written coordinates C1–C5 is 2.250000 Å and the six cyclic torsions starting at C1 are −51.0°, +52.2°, −140.1°, +104.9°, −62.1° and +50.4°. [Guess record](ts_guess.json)

## Files

| Files | Contents |
|---|---|
| `plan.json`, `states.csv`, `changes.csv` | Job plan, state definitions and energy differences |
| `make_drawing.py`, `radical-closure.cdxml`, `structures.json` | Drawing generator, drawing and mapped structure request |
| `readback/`, `prepared/` | Numbered structures, preparation records and screened candidates |
| `hex_c1.xyz` to `hex_c3.xyz`, `cpm_c1.xyz` and `cpm_c2.xyz` | Selected minimum starting geometries |
| `build_ts_guess.py`, `ts_guess.xyz`, `ts_guess.json` | Generator, frozen guess and geometry record |
| `rehearsal-site.toml` | Simulated site for plan checks and input previews |

## Rehearse it offline

From the repository root, use a new project folder outside the checkout.

```text
python dft plan check --file examples/radical-closure/plan.json --site examples/radical-closure/rehearsal-site.toml
python dft project init --project "../radical rehearsal" --plan examples/radical-closure/plan.json --site examples/radical-closure/rehearsal-site.toml
python dft review packet --project "../radical rehearsal" --plan
python dft next --project "../radical rehearsal"
python dft job show --project "../radical rehearsal" --job guess
```

Use the same preview command for `hex_c1`, `hex_c2`, `hex_c3`, `cpm_c1` and `cpm_c2`. These six first jobs are ready for submission on an approved live site. The offline rehearsal ends at the previews because there are no replay logs.

## Limits of this example

The calculation is in the gas phase. The rate was measured in solution. Of three known paths, this plan follows only chair-like 5-exo closure. The boat-like 5-exo path lies slightly higher, and 6-endo closure gives the minor cyclohexyl radical product. A few starting shapes sample a flexible chain, so the barrier is quoted from the lowest shape found. Unrestricted DFT can mix higher spin states into a doublet. The checks measure this contamination and leave the energies uncorrected.

For comparison only, Chatgilialoglu, Ingold and Scaiano (*J. Am. Chem. Soc.* **1981**, *103*, 7739–7742) measured a rate constant of about 2 × 10⁵ s⁻¹ at 25 °C in solution, corresponding to a free-energy barrier of about 10 kcal/mol. That measurement played no part in choosing structures, computational settings or checks.
