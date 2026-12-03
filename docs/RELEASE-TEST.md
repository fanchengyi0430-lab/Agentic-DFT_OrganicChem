# Release test

**Revision 3** (29 November 2026: both reactions of release 1 are named; the rehearsal covers every checkpoint, the plan review included; the pass condition counts the job checkpoints of the plan; an updated clone and a commit that differs between the two reactions are recorded as deviations; 30 November 2026: watcher installation and removal). Written by Claude. Part 1 of release 1 was carried out on 29 November 2026: [record](releases/2026-11-29-release-1.md).

A release is done when the textbook reactions of its class run on the example site from a fresh clone, from a ChemDraw drawing to the report and energy diagram, with no manual help after the plan is approved (specification R-31, §16, §17). For release 1 the reactions are the Claisen rearrangement in [`examples/ts-pilot/`](../examples/ts-pilot/README.md) and, after it has passed, the Diels–Alder reaction of butadiene with ethylene in [`examples/diels-alder/`](../examples/diels-alder/README.md). Each runs by this procedure as its own project with its own approval. This page is the procedure and the pass conditions. Commands are shown for Windows; `dft.cmd` is the launcher in the clone, and `EXAMPLE` stands for the example's folder and `DRAWING` for its drawing.

## What counts as manual help

After the user's approval line is recorded, the run fails the test if anyone edits project data, records a decision or a review answer by hand, approves anything again, signs in again, restarts the watcher, or submits a job from an attended session. What is allowed: the agents and the watcher doing their work, and the user reading files. Starting the first ready jobs in the same attended session that recorded the approval is part of the start, not help; it is listed in the record.

## Before the plan

1. **Fresh clone and install.** Clone the commit under test into a new folder and run `.\install.cmd`, then run the test suite in the clone. Record the commit, the Windows version, the installer's output and the test count. A clone that was updated in place instead is a deviation and goes into the record.
2. **Site.** The site must be onboarded and its ethylene pilot passed (`docs/LIVE-PILOT.md`). On a new cluster the ethylene pilot comes first, with its own approval.
3. **Agents.** Set up the lead and the reviewer (`agents/launchers.md`) and run `dft agent check --role lead --try` and `--role reviewer --try`.
4. **Agent dress rehearsal, at the commit under test.** Every checkpoint the live run will meet is rehearsed offline with the configured agents first, the plan review included.
   - For an example that has a `replay/` folder: a simulated project replayed from it, the plan review by the configured reviewer, then the watcher ticking (by hand or from the scheduler) and the woken lead and the reviewer doing everything after the first submissions, to the report.
   - An example that has never run on a cluster has no replay. Rehearse its plan review on a simulated project made from its own plan, and rehearse the rest with the Claisen replay.

   Do not start the live run until the rehearsal has reached the report and the plan review of the example under test has answered AGREE.

## The plan

5. **Read the drawing.** In a new folder outside the clone, survey and read the drawing (`dft.cmd structures survey --cdxml EXAMPLE\DRAWING`, `dft.cmd structures read --request EXAMPLE\structures.json --output FOLDER`) and compare the read-back with the plan's species. Show the read-back to the user.
6. **Create the project.** `dft.cmd project init --project PROJECT --plan EXAMPLE\plan.json --site SITE`. The command prints the approval line.
7. **Plan review.** `dft.cmd review packet --project PROJECT --plan`, then `dft.cmd review run --project PROJECT --packet PACKET`. A DISAGREE stops the test until the plan is repaired; the repaired plan needs a new project, a new review and a new approval line.
8. **Approval.** The user reads the plan, the read-back and the plan review, writes the approval line into a file themselves, and the lead records it: `dft.cmd plan approve --project PROJECT --user-confirmation-file FILE --cap-core-hours 100`.

## Start

9. **Sign-in.** The user runs `dft.cmd session open --site SITE` in their own terminal and leaves it open. Then `dft.cmd cluster preflight --site SITE`.
10. **Watcher.** Run `dft watch install --project PROJECT --wake --max-running N` with the user's choice of running limit. On Windows use `dft.cmd`, and on Apple silicon use `./dft`. Every minute the watcher records its UTC start time and process ID in `watch/tick-starts.log` before trying the tick lock. A second line for the same start means the lock was held. A completed tick records its result, start time and duration in seconds in `watch/tick.log`. If registration fails, run the exact command printed in the user's terminal. Its Windows form is `schtasks /Create /TN TASK /XML "PROJECT\watch\watch-task.xml"`. On macOS it is `launchctl bootstrap gui/UID "PLIST"`. The tool fills in the project-specific task name, UID and paths.
11. **First jobs.** In the attended session, submit the ready jobs up to the running limit with `dft.cmd cluster submit --project PROJECT --job JOB`. Then close the chat. From here the watcher and the woken lead carry the run.

## While it runs

The user may read both watcher logs, `dft.cmd status --project PROJECT` and the files in `reviews/`. Nobody else acts. If the sign-in drops, the watcher records it once and the run stops there; the test then fails on that point, and the record says so.

## Pass conditions

- All jobs of the plan ended with PASS, or a held branch was closed by the lead within its authority and the report gives a valid unresolved result. Only a connected step counts toward a pass: a transition state with one imaginary mode along the planned bonds, an IRC in both directions, and end minima matching the intended states.
- Every job checkpoint of the plan and the energy table were answered by the configured reviewer through the watcher (provenance "configured reviewer" in the report), and every answer that released jobs was AGREE. In both release-1 plans the job checkpoints are two: the transition state before the reaction path, and the reaction path before the end minima.
- The report and the diagram exist, carry the table review, and give the barrier and the reaction free energy with their state names.
- Spending stayed within the approved cap; `watch/tick.log` shows a tick every minute from registration to the end, apart from gaps the record explains. `watch/tick-starts.log` shows whether a tick started during such a gap.
- Nothing listed under "what counts as manual help" happened.

## The release record

Run the history scrub and record its result with the commit checked. [Scrub procedure](SCRUB.md)

Write `docs/releases/YYYY-MM-DD-release-1.md` in the repository: commit, platform, agent programs and models, reaction, result (barrier, reaction energy, verdicts, spending, elapsed time, number of wake-ups and reviews), every deviation from this procedure, and what failed. Keep it free of logins, host names, partitions, job numbers and project paths; summarise evidence, do not copy the project.

Both reactions of a release should run at one commit. If they ran at different commits, the record says which commit each ran at, and what was checked at the later commit for the reaction that ran at the earlier one (the test suite and its offline rehearsal at least). Tag the later commit (`release-1`) only when the record says both passed.

## Afterwards

The user runs `dft watch uninstall --project PROJECT` and closes the sign-in. If removal fails, use the printed fallback in the user's terminal. Its Windows form is `schtasks /Delete /TN TASK /F`. On macOS the tool prints `launchctl bootout gui/UID/TASK` with the command to remove the copied property list. The project folder is kept as evidence.
