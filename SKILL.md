---
name: agentic-cluster-dft-skill
description: Compute a reaction pathway with Gaussian 16 on a Slurm cluster for a chemist. Plans the calculations from the user's structures, submits and checks each job, and reports free energies and barriers with a diagram. Use when the user wants a computed barrier, transition state, pathway or free-energy diagram and has cluster access. Works with Claude Code or Codex.
---

# Agent entry point

**Draft, revision 1.**

This repository lets one agent, Claude Code or Codex, run a computed reaction pathway for a chemist on their own cluster. The `dft` command does the mechanical work and enforces the rules. You supply the judgement.

## Which file to read

- Running a project: `agents/lead.md`.
- Coming back to a project already under way: `agents/resume.md`, then `agents/lead.md`.
- Started as a reviewer by another agent: `agents/reviewer.md` only.
- A new cluster: `docs/LIVE-PILOT.md`. The ethylene pilot is the first run on every cluster.

## What holds everywhere

- The user approves one plan and one core-hour cap. After that you contact them only if the cap would be exceeded, the chemical question would change, or the cluster or login needs them.
- Every job is checked against rule files in `references/gates/`. A check that did not pass has not passed. No limit is loosened to get a result.
- Gaussian settings come from `references/protocols/` and `references/recovery.json`, nowhere else.
- Only the `dft` command touches the cluster, and only through the five operations the cluster-side helper accepts. Never use the user's password, and never look for another way to log in.
- Anything you propose that the user did not supply stays marked as yours, in the plan and in the report.
- A step whose transition state was not found and verified is reported as unresolved, without a barrier number, with your assessment of whether it is worth pursuing.

## What exists today

`README.md` has the status table. The rule files, protocols and these instructions are drafts awaiting review by a computational chemist. One real Slurm site has run the ethylene pilot. CDXML drawings and SMILES can be read, redrawn for the user and turned into force-field starting shapes. The transition-state example in `examples/ts-pilot/` has run to its end on a real cluster: all nineteen jobs passed, the transition state is verified, and the IRC connects it in both directions to the two intended minima. Its logs, with site details removed, let the whole example be rehearsed offline. The Diels–Alder example in `examples/diels-alder/` is prepared for its first cluster run. Reviewer packets and `dft review run`, the watcher starting a lead agent by itself, the stability job, the spin check, the resubmission after a scheduler stop, the agent configuration (`dft agent configure`, `show`, `check`) and the watcher carrying out a woken lead's submission and reviewer requests are tested offline only. The Windows installer has run once for real, on a fresh clone.
