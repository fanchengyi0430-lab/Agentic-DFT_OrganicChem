# Release test

**Draft, revision 1.** Written by Claude for the first release test. Not yet carried out.

A release is done when a textbook reaction of its class runs on the example site from a fresh clone, from a ChemDraw drawing to the report and energy diagram, with no manual help after the plan is approved (specification R-31, §16, §17). For release 1 the first reaction is the Claisen rearrangement in [`examples/ts-pilot/`](../examples/ts-pilot/README.md). After Claisen passes, run [butadiene + ethylene Diels–Alder](../examples/diels-alder/README.md) to test the separated-reactant reference. This page is the procedure and the pass conditions. Commands are shown for Windows; `dft.cmd` is the launcher in the clone.

## What counts as manual help

After the user's approval line is recorded, the run fails the test if anyone edits project data, records a decision or a review answer by hand, approves anything again, signs in again, restarts the watcher, or submits a job from an attended session. What is allowed: the agents and the watcher doing their work, and the user reading files. Starting the first ready jobs in the same attended session that recorded the approval is part of the start, not help; it is listed in the record.

## Before the plan

1. **Fresh clone and install.** Clone the commit under test into a new folder and run `.\install.cmd`. Record the commit, the Windows version and the installer's output.
2. **Site.** The site must be onboarded and its ethylene pilot passed (`docs/LIVE-PILOT.md`). On a new cluster the ethylene pilot comes first, with its own approval.
3. **Agents.** Set up the lead and the reviewer (`agents/launchers.md`) and run `dft agent check --role lead --try` and `--role reviewer --try`.
4. **Agent dress rehearsal.** Run the whole Claisen example offline with the configured agents: a simulated project replayed from `examples/ts-pilot/replay/`, the watcher ticking (by hand or from the scheduler), the woken lead and the reviewer doing everything after the first submissions. Do not start the live run until this rehearsal reaches the report.

## The plan

5. **Read the drawing.** In a new folder outside the clone, survey and read the drawing (`dft.cmd structures survey --cdxml examples\ts-pilot\claisen.cdxml`, `dft.cmd structures read --request examples\ts-pilot\structures.json --output FOLDER`) and compare the read-back with the plan's species. Show the read-back to the user.
6. **Create the project.** `dft.cmd project init --project PROJECT --plan examples\ts-pilot\plan.json --site SITE`. The command prints the approval line.
7. **Plan review.** `dft.cmd review packet --project PROJECT --plan`, then `dft.cmd review run --project PROJECT --packet PACKET`. A DISAGREE stops the test until the plan is repaired.
8. **Approval.** The user reads the plan, the read-back and the plan review, writes the approval line into a file themselves, and the lead records it: `dft.cmd plan approve --project PROJECT --user-confirmation-file FILE --cap-core-hours 100`.

## Start

9. **Sign-in.** The user runs `dft.cmd session open --site SITE` in their own terminal and leaves it open. Then `dft.cmd cluster preflight --site SITE`.
10. **Watcher.** Generate the definition with the user's choice of running limit:
    `dft.cmd watch definitions --project PROJECT --output FOLDER --executable CLONE\.venv\Scripts\python.exe --prefix=-B --prefix CLONE\dft --wake --max-running N`.
    The user registers it: `schtasks /Create /TN agentdft-watch-NAME /XML FOLDER\watch-task.xml`. It ticks every minute from registration (`PROJECT\watch\tick.log`).
11. **First jobs.** In the attended session, submit the ready jobs up to the running limit with `dft.cmd cluster submit --project PROJECT --job JOB`. Then close the chat. From here the watcher and the woken lead carry the run.

## While it runs

The user may read `watch/tick.log`, `dft.cmd status --project PROJECT` and the files in `reviews/`. Nobody else acts. If the sign-in drops, the watcher records it once and the run stops there; the test then fails on that point, and the record says so.

## Pass conditions

- All jobs of the plan ended with PASS, or a held branch was closed by the lead within its authority and the report gives a valid unresolved result. Only a connected step counts toward a pass: a transition state with one imaginary mode along the planned bonds, an IRC in both directions, and end minima matching the intended states.
- The three job checkpoints and the energy table were answered by the configured reviewer through the watcher (provenance "configured reviewer" in the report), and every answer that released jobs was AGREE.
- The report and the diagram exist, carry the table review, and give the barrier and the reaction free energy with their state names.
- Spending stayed within the approved cap; `watch/tick.log` shows a tick every minute from registration to the end, apart from gaps the record explains.
- Nothing listed under "what counts as manual help" happened.

## The release record

Write `docs/releases/YYYY-MM-DD-release-1.md` in the repository: commit, platform, agent programs and models, reaction, result (barrier, reaction energy, verdicts, spending, elapsed time, number of wake-ups and reviews), every deviation from this procedure, and what failed. Keep it free of logins, host names, partitions, job numbers and project paths; summarise evidence, do not copy the project. Tag the tested commit (`release-1`) only when the record says it passed.

## Afterwards

The user removes the scheduled task (`schtasks /Delete /TN agentdft-watch-NAME /F`) and closes the sign-in. The project folder is kept as evidence.
