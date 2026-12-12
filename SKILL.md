---
name: agentic-cluster-dft-skill
description: Compute a reaction pathway with Gaussian 16 on a Slurm cluster for a chemist. Plans the calculations from the user's structures, submits and checks each job, and reports free energies and barriers with a diagram. Use when the user wants a computed barrier, transition state, pathway or free-energy diagram and has cluster access. Works with Claude Code or Codex.
---

# Agent entry point

**Draft, revision 1.**

This repository lets one agent, Claude Code or Codex, run a computed reaction pathway for a chemist on their own cluster. The `dft` command does the mechanical work and enforces the rules. You supply the judgement. When a run stops before its report, the watcher wakes the lead and opens a question for the user if the lead acknowledges without acting.

## Which file to read

- A new user who has not installed or set up anything: `docs/QUICKSTART.md`.
- Running a project: `agents/lead.md`.
- Coming back to a project already under way: `agents/resume.md`, then `agents/lead.md`.
- Started as a reviewer by another agent: `agents/reviewer.md` only.
- A new cluster: `docs/LIVE-PILOT.md`. The ethylene pilot is the first run on every cluster.

## What holds everywhere

- The user approves one plan and one core-hour cap. After that you contact them when the cap, chemical question or cluster access needs them, or a stopped branch needs their decision.
- Every job is checked against rule files in `references/gates/`. A check that did not pass has not passed. No limit is loosened to get a result.
- Gaussian settings come from `references/protocols/` and `references/recovery.json`, nowhere else.
- Only the `dft` command touches the cluster, and only through the five operations the cluster-side helper accepts. Never use the user's password, and never look for another way to log in.
- Anything you propose that the user did not supply stays marked as yours, in the plan and in the report.
- A step whose transition state was not found and verified is reported as unresolved, without a barrier number, with your assessment of whether it is worth pursuing.

## What exists today

`README.md` has the status table. The rule files, protocols and these instructions are drafts awaiting review by a computational chemist. One real Slurm site has run the ethylene pilot. CDXML drawings and SMILES can be read, redrawn for the user and turned into force-field starting shapes. The transition-state example in `examples/ts-pilot/` has run to its end on a real cluster: all nineteen jobs passed, the transition state is verified, and the IRC connects it in both directions to the two intended minima. Its logs, with site details removed, let the whole example be rehearsed offline. The Diels–Alder example in `examples/diels-alder/` ran twice on that cluster on 30 November. The first run was unattended to a reviewed report but gave no barrier, because Gaussian's symmetry step failed on the ethylene starting geometry. The second, with exactly symmetric starting geometries, passed the release test: fifteen jobs passed at the first attempt and the reviewed report gives the barrier and the reaction free energy. On 29 November the transition-state example ran unattended on that cluster as the first half of the release test: the watcher woke a Codex lead and started a Codex reviewer, and nobody acted between the user's approval and the report (`docs/releases/2026-11-29-release-1.md`).

The radical ring closure stalled at the forward reaction path in its first run on 30 November. On 1 December it passed the release-test conditions on the same cluster. All 27 jobs passed and the drawing led to a reviewed open-shell barrier and reaction free energy without help after the attended start. [Cluster test record](docs/releases/2026-12-01-after-release-1.md)

For a minimum whose soft imaginary mode survives displacement at unchanged energy, recovery table revision 6 raises the second-derivative grid and then, if another attempt is allowed, the optimisation grid. In the second radical run the lead chose the half-step IRC retry, then the displacement and the first grid retry at the product end. The finer grid reproduced the attended one-state pilot. The second grid retry, withdrawal of an unsubmitted retry, refusal of a repeated failed input, resubmission after a scheduler stop and the watcher's wake after three stopped ticks have only offline tests. In the ion-pair cluster run the watcher replaced a lead that ended without acting. An unattended lead later opened a chemistry question, and the next lead applied the user's answer. The reviewed report gives no barrier because neither placement gave a connected step. Claude Code has run as lead and reviewer in an offline rehearsal only. The Windows installer has run for real on the development computer only.
