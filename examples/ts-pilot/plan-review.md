# Plan review

**Checkpoint:** the plan, before the user sees it. **Date:** 21 November 2026. **Reviewer:** a fresh sub-agent of the lead's own tool, started with [`agents/reviewer.md`](../../agents/reviewer.md) and given the plan, the structures, the read-back and the rule files. It was not given the lead's notes. The reviewer was started by hand; starting it from the tool is not built yet.

**Answer: AGREE**, with corrections worth making before the user sees the plan.

## What the reviewer found

1. **Structures and balance hold.** The three species share one 14-atom list, each C5H8O, neutral, singlet. The reactant and product bond lists differ by exactly the O3–C4 bond and the C1–C6 bond. Measured from the coordinates, each starting structure has the bonds its species claims and no others. The chair starting structure has C1–C6 2.300 Å and O3–C4 1.900 Å, alternating ring torsions, and C2 and C5 on opposite sides of the plane of the other four ring atoms. All ten rows of `changes.csv` are balanced.
2. **Origin labels are honest.** Two cautions: the SMILES and the atom numbering are the agent's reading of a name, so the read-back is the user's real check; and the literature citations were not in the packet and were not verified.
3. **The job graph is consistent.** Nineteen jobs; the IRC jobs wait for the review of the transition state and the end minima wait for the review of the IRC.
4. **The cost arithmetic holds, with two figures resting on things outside the packet:** the 5-minute site margin, which the simulated site does not have, and the expected use of about 10 core-hours, for which the packet holds no timing evidence. The 60-minute IRC limit was the least certain figure. Three attempts of every job would not fit under the cap, so the cap is what binds.
5. **The protocol fits a neutral closed-shell gas-phase rearrangement, and its reason is stated as provenance, not chemistry.** Three points: the protocol entry says "no quasi-harmonic treatment" while the README promised a quasi-harmonic value; the plan carried a Boltzmann-averaged barrier over three reactant shapes with nothing to stop two shapes optimising to the same structure, which could raise that number by up to RT ln 3 = 0.65 kcal/mol; and no wavefunction stability check is planned.

## What the lead did with it

The plan changed after the review. The reviewed plan file had SHA-256 `aa60848af73d30c8e39c84246ddd58d52403dab7d9269282eed972efb031a2a9`.

- Removed the Boltzmann-averaged barrier from the plan. The rows that take the lowest shape found are not affected by duplicates and stay.
- Raised the IRC time limit from 60 to 90 minutes per direction.
- The plan's estimate is now the sum at the time limits alone, 60 core-hours. The README gives the figure with a site margin separately and says that the cap is what binds.
- The README now says that the expected use is an estimate from a similar-sized molecule and is not measured for this reaction.
- The README now says that the protocol's free energies are harmonic and that the quasi-harmonic value is printed beside them for comparison. The wording of the protocol entry itself is left for its next revision.
- The README's limits now say that no stability check is run and that two starting shapes are exactly planar.
- The README says which citation was checked.

No structure, bond list, atom number, method or check changed after the review.

## Changes after the first live run

- Two comparison rows were added to `changes.csv`: the barrier and the reaction energy measured between the shapes of the shape check alone. In the first run every row referred to an IRC end state, so nothing could be reported when the search stopped before the IRC.
- The method entry is revision 1. Only its wording about the quasi-harmonic value changed.

No species, structure, job, route or check changed. This was not reviewed again.

## Review by the configured reviewer, 29 November 2026

Before the first unattended run the plan packet went to the reviewer program configured on the computer (`dft review packet --plan`, `dft review run`). It answered DISAGREE:

- The product was labelled `user-drawn` in one place and "from the literature" in two others, the drawing was not in the packet, and the plan did not say who made the three-dimensional starting shapes.
- It read the transition state's `reviewer_checkpoint: false` as "the IRC starts without a review". The IRC jobs carry the flag and do wait; the packet did not say what the flag means.
- It noted that the plan gave no reason for the method.

What changed: the stale labels were removed; the plan now lists its structure sources (drawing, atom mapping, read-back, preparation records), which a project carries and the plan packet shows; each species says who made its starting shapes; the plan gives the reason for the protocol; the packet's brief lists which jobs wait for a reviewer. No species, structure, job, route, check or number changed.
