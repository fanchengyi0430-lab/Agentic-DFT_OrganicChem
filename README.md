# Agentic cluster DFT skill

## Install on Windows x64

From PowerShell in a fresh checkout, run `.\install.cmd`. Use `--dry-run` to preview the paths and checks. For an offline install, pass `--from DIR` with the pinned runtime archive and all the wheels from the Windows lock in that directory. The installer verifies the interpreter under `%USERPROFILE%\.agentdft-runtime` and builds `.venv` in the checkout. Set `AGENTDFT_RUNTIME_DIR` to choose another runtime folder. A matching installation can be reused. If the installer identifies an existing unmarked environment, use a fresh checkout or move that environment yourself.

Use `.\dft.cmd` for the commands below, or call the launcher's full path from another directory. Start with `.\dft.cmd site onboard --help`, then set up each agent with `.\dft.cmd agent configure --role ROLE --argv-file FILE`, using `lead` or `reviewer` for ROLE. Each file contains a JSON argument list with the absolute executable first and one whole `{prompt}` argument. Run `.\dft.cmd agent show` to see the private settings and `.\dft.cmd agent check --role ROLE --try` to test a role in an empty temporary folder. The [agent guide](agents/launchers.md) gives argument files for Codex (tested on Windows) and Claude Code (not yet run). The Windows installer has offline tests and one real run on a fresh clone. A clean-account installation and the macOS locks are pending. The [release test](docs/RELEASE-TEST.md) describes how release 1 is accepted. The [method review packet](docs/METHOD-REVIEW.md) lists the protocol and every scientific threshold for the computational chemist who has to review them before a public release.

## Run the live ethylene pilot

Use the [live pilot runbook](docs/LIVE-PILOT.md) for site onboarding, strict host-key verification, interactive or key login, four-core-hour plan approval and collection. The minimum job has run on one real Slurm site.

## Try the ethylene calculation

This rehearsal lets you see how a Gaussian calculation becomes a checked energy in a report. It runs on your computer. It needs Python 3.11 or newer and the prepared example in this checkout.

From the repository directory, run the following commands in PowerShell or a macOS terminal. Pick a new folder for the project. The simulator supplies the site profile, plan and six-atom starting geometry. `python dft` runs the same command interface as the package's `dft` launcher.

```text
python dft project init --project "../ethylene rehearsal"
python dft next --project "../ethylene rehearsal"
python dft job show --project "../ethylene rehearsal" --job minimum
python dft cluster submit --project "../ethylene rehearsal" --job minimum
python dft sim advance --project "../ethylene rehearsal" --seconds 18
python dft cluster collect --project "../ethylene rehearsal" --attempt MINIMUM_ID
python dft status --project "../ethylene rehearsal"
python dft cluster submit --project "../ethylene rehearsal" --job single_point
python dft sim advance --project "../ethylene rehearsal" --seconds 18
python dft cluster collect --project "../ethylene rehearsal" --attempt SINGLE_POINT_ID
python dft report --project "../ethylene rehearsal"
```

Replace each capitalized ID with the `attempt` value printed by the corresponding submission. A minimum is a structure with no imaginary vibrational frequencies. The second job uses its qualified geometry to evaluate the electronic energy at a larger basis set. A scientific minimum PASS permits the single point. The separate comparison measures reproducibility against revision 1. A HOLD or ERROR points to the evidence in the project's `gates` directory.

Open `results/report.md` in the project folder. The minimum replays observations from the ethylene pilot. The single-point value is synthetic. The energy table is labelled as awaiting independent review. This example has no reaction barrier. The pilot protocol is ineligible for research projects.

Each job reserves four cores for its full 10-minute limit. After accounting arrives the controller charges the simulated elapsed time. Run `python dft budget --project "../ethylene rehearsal"` to see the spent, reserved and available core-seconds. The two initial reservations total 4,800 core-seconds before site margins under the four-core-hour cap. A settled scheduler-only failure in this pilot may be retried under the same approval after a lead decision, up to three attempts per task.

## Read and prepare structures

Run these offline commands with the structures extra. A request is a JSON object with a `species` array in review order. Each entry has an `id`, a name, an origin, and a source such as `{"cdxml":"drawing.cdxml","fragment":"10"}` or `{"smiles":"C[C@H](O)F"}`. Drawing paths are relative to the request. An optional source `sha256` pins its exact bytes. Optional `atom_map` keys are drawing node IDs or one-based SMILES atom positions. The `hydrogen_labels` object maps heavy-atom map numbers to lists of hydrogen labels. Include `formula`, `charge` or `multiplicity` to check an expectation. Origins are `user-drawn`, `user-described`, `literature` and `agent-proposed`.

```text
python dft structures survey --cdxml drawing.cdxml
python dft structures read --request structures.json --output readback
python dft structures prepare --request structures.json --output prepared
python dft structures screen --seed prepared/model/seed.sdf --fchk job.fchk --output screen.json
```

Review `readback/readback.md` to confirm the redrawn structures and their provenance. Heavy-atom map numbers appear beside the skeletal drawing. Each species lists its forming and breaking pairs followed by the retained bonds that change order in its steps. A step names its `reactants` and `products` by species ID and supplies `changes` with `maps`, `from_order` and `to_order`. Order zero denotes an absent bond. The check accounts for mapped hydrogens on both sides.

Preparation writes every embedded candidate and its review, plus a selected SDF and ten-decimal XYZ when a candidate passes. Each optional `preparation` entry names a `species` and can request a smaller `count`. To save additional starting shapes, add an `export` list such as `"export": [0, 3]` using valid `conf_id` values from the species’ `preparation.json`. Each requested conformer gets `candidate-<id>.xyz` and `candidate-<id>.sdf` alongside the usual seed. The `exports` list records each conformer’s MMFF94 energy, geometry checks and filenames. An invalid ID refuses the whole preparation before it publishes the output directory.

To place a partner, supply its `template` with a species ID, a centre map (`center`), four ordered ligand maps (`ligands`) and `bond_length` in angstroms, plus the organic `donor_hydrogen` map. Optional `search.contacts` and `search.rotations` select contact distances and zero-based rotation indices from the configured grid. Name the template species itself to export its ideal tetrahedron. The first two output directories in the commands must be new. For a screen, `--log` also accepts a Gaussian log, and repeatable `--element-pair C O` requests distance records for specified bonds. [Preparation settings](references/geometry-preparation.json)

## Run jobs from a plan

Use `dft project init --project PROJECT --plan PLAN` to pin a plan, its protocol revision, gate rules, recovery table and XYZ inputs. Put each named XYZ next to PLAN. For a simulation, add `--replay-dir FOLDER` with a native log named `JOB.log` or `JOB.ORDINAL.log` for each job to exercise. The tight gas-phase protocol is a pilot entry awaiting computational-chemist review.

The jobs in the plan name their species, elementary step when applicable, input source, parent and successors. A constrained job sets its planned distances before freezing them. An IRC direction reads a verified copy of the qualified transition state's checkpoint. For an `irc_end` job, the plan's `parent` names either direction and stands for the pair. The reacting-bond changes identify which direction reached the requested `side`. That attempt supplies the geometry and is recorded as the endpoint attempt's parent, with the source frame line in its check file. An optional `same_as` minimum provides the `same_as_reference` measurement for conditional successors. A `stability` job reads a minimum or transition-state checkpoint and uses the protocol’s geometry-level `Stable` route. An instability puts the job on HOLD. A missing stability statement gives ERROR. This job supplies no energy. Stability statements and the per-step open-shell spin check have synthetic tests only. Neither repository protocol admits an open-shell species. [Plan schema](schemas/plan.schema.json)

Use `dft next` for ready job IDs and `dft status` for holds, attempts and remaining budget. Each command accepts `--project PROJECT`. Preview the exact input and batch script with `dft job show --job JOB`. For a manual checkpoint, put the reviewer’s answer on the first line of REASON and run `dft job review --job JOB --reason-file REASON`. Submit with `dft cluster submit --job JOB`.

A scientific RETRY requires a recorded lead decision. Use `dft decide --project PROJECT --attempt ID --verdict GATE --kind retry --reason-file REASON`. Add `--recovery-file FILE` for a lead-selected recipe, earlier optimization step or changed allocation. With recovery revision 1, a transition-state HOLD for `wrong_eigenvalues` can be answered with `{"recipe":"ts_search","step":3}`, substituting the step you reviewed. The smaller-step route comes first. A second failure needs a new decision for `NoEigenTest`. With recovery revision 2, use `{"recipe":"resubmit"}` after a scheduler-only HOLD when every scientific check passed and the qualified parent still matches. This repeats the submitted input and allocation, with an optional `"resources":{"limit_minutes":N}` increase up to the job ceiling, which is required if the attempt ran to its time limit. The controller checks the next input and resources before recording the decision. Each submission needs a full reservation under the existing cap. [Recovery recipes](references/recovery.json)

## Return to an interrupted rehearsal

Run `python dft resume --project "../ethylene rehearsal"` after advancing the simulation clock. It reconciles existing intents, collects finished work, settles available accounting and lists pending events. An event packet carries the event IDs and claim token. Record a durable handoff with `dft watch ack --event ID --token TOKEN --handoff TEXT --project PROJECT`. Repeat the event option for each ID.

When the watcher wakes a lead, `dft resume` reads the local inbox and reports the last watcher tick. The lead uses `dft cluster submit --job JOB` to request a submission and `dft status` to track it. The watcher rechecks readiness and the full reservation before submitting. A refusal arrives in the event inbox with its reason. The lead can preview jobs and record decisions using the project's read-only copy of the site policy.

Run `dft watch tick --project PROJECT --wake` to observe the cluster and wake the configured lead for queued events. Use `dft watch definitions --project PROJECT --output FOLDER --executable ABSOLUTE_DFT --wake` to write the matching scheduler definitions. For an explicit wake command, both commands also accept `--wake-argv WAKE.json`. A private wake argument file has the following form, with absolute paths on your computer.

```json
["/absolute/path/python", "/absolute/checkout/dft", "agent", "wake", "--project", "/absolute/project", "--agent-argv", "/absolute/private/lead.json", "--packet", "{packet}"]
```

Add `--max-running N` to either watcher command to limit concurrent attempts for this project. Requests wait for a slot and take priority over preauthorized successors. Each tick writes its UTC time, observations, submissions, reviewer launches, wake result and any error to `watch/tick.log`. For a windowless Windows task, pass the full path to `python.exe` as `--executable` and the full path to `dft` as `--prefix`. The generated task uses the adjacent `pythonw.exe` when available and runs on battery power.

The private agent argument file selects a directly executable program and passes the prompt as one argument, for example `["/absolute/path/codex", "exec", "{prompt}"]`. On Windows use a native executable or `node.exe` with the absolute path to its CLI script. The launcher records the process ID and log beside the event packet. A successful launch holds its claim for 3,600 seconds by default. Set `--lease-seconds N` to change it. While the claim is live, ticks collect new events and `dft resume` lists all outstanding events and issues a 120-second inbox claim for those available. A failed launch or expired launch lease leaves work queued with bounded backoff. The simulator uses its own clock for delivery. `dft watch definitions --project PROJECT --output FOLDER --executable ABSOLUTE_DFT --wake-argv WAKE.json` writes Windows and macOS definitions and accepts the same lease option. The wake launcher sets `AGENTDFT_UNATTENDED=1` in the lead’s inherited environment. A real Codex lead acknowledged five events on a simulated project, and OS registration still awaits testing.

## Assemble a pathway

A plan's `energy` section names two CSV files alongside the plan. The states file uses `state,small_job,sp_job,species,origin,fill_from`. The last three columns provide optional species identity, origin and provenance. Supply the species for atom and charge accounting when a state has no jobs. The differences file uses `name,from,to`. Separate summed species with a spaced plus sign and alternative states with a vertical bar. Put the energy-state IDs in each step's `reactant`, `product` and optional `ts` fields. An ordered path lists its states and the intervening step IDs.

`dft energies --project PROJECT` writes the absolute state table, balanced differences and full-precision evidence to `results/`. A qualified single point must trace to the same state's qualified frequency attempt. Missing qualifications leave cells blank. The report includes harmonic and quasi-harmonic Gibbs energies and the highest forward span for each complete path. Use `dft job assess --project PROJECT --step STEP --reason-file REASON` to record an assessment under an unresolved step or a lead note under a resolved step.

Build a fresh reviewer’s packet with `dft review packet --project PROJECT` and one of `--plan`, `--table` or repeatable `--job JOB`. The command prints the read-only evidence folder and its SHA-256 manifest fingerprint. The plan packet includes the structure sources pinned under `plan/sources/`. For a job, name the successors the review would release. The packet includes the parent chain, every attempt, and both directions of an IRC in that chain. In an attended session, `dft review run --project PROJECT --packet DIR` starts the configured reviewer and waits for its answer. The optional `--agent-argv FILE` selects another reviewer for that command. For a woken lead, the same packet command builds the evidence, and `review run` queues a request. The watcher starts the configured reviewer and delivers the answer and its file path as a new event. Each captured answer records the selected executable, how it was selected, and the SHA-256 of its argument list. The default timeout is 1,800 seconds. To record an answer obtained from a fresh sub-agent in an attended session, use `dft review record --project PROJECT --packet DIR --answer-file FILE`.

The first non-empty line gives the answer, `AGREE`, `DISAGREE` or `CANNOT TELL`. Only the latest agreement releases a job checkpoint, including a legacy `proceed`. A later disagreement or inconclusive answer blocks release. The pathway and single-state reports print each answer and its full text, identifying lead-supplied answers and naming the executable for answers captured by `dft review run`. The manual commands `dft review record`, `dft job review` and `dft review-table` require an attended session, so an unattended lead must use `dft review run` or leave the checkpoint pending. A plan review is advisory. Table reviews bind to the scientific table fingerprint, which the report and diagram check. The manual table command remains `dft review-table --project PROJECT --answer agree --reason-file REASON`, with `disagree` and `cannot-tell` also accepted.

A scan job supplies `scan.kind` (`B`, `A` or `D`), ordered one-based atoms, steps and increment. Its gate records coordinates, energies and source lines for each optimized point. After reviewing the profile, the lead can use `dft job select-point --project PROJECT --job TS_JOB --point NUMBER --reason-file REASON` for a successor with the `scan_point` input source.

## Read a free-energy diagram

With Matplotlib available, run the following from the checkout. The synthetic table includes two routes on a shared energy scale. One route has a qualified saddle and the other has an unresolved barrier. A text label identifies the agent-proposed state.

```text
python dft diagram --table tests/fixtures/three-state-table.json --output "../ethylene rehearsal/results/synthetic-diagram.svg"
```

For a project, `python dft diagram --project PROJECT` draws qualified levels and writes `results/profile.svg` and `results/profile.png`. Harmonic levels carry bracketed quasi-harmonic values. For a standalone table, `--table` requires a review decision and matching SHA-256 fingerprint. The fixture carries a synthetic review decision.

## Component status

Offline testing used a folder-backed clock for the rehearsal. For the live paths, a local SSH stand-in launched the real helper with fake Slurm commands, a substitute login-environment probe, the sanitized native minimum log and synthetic single-point and checkpoint outputs. The session tests used a Windows named pipe and real broker processes. A local Bash run exercised success, executable failure and wrong-node placement with substitute Gaussian startup. On one real site the general helper has since run the whole transition-state example: minima, single points that read a parent checkpoint, a frozen-distance guess, a transition-state search that was held and then retried by a recorded decision, both IRC directions and the two end minima. Both reports and the diagram were built from real data. That run exposed six bookkeeping and presentation faults, listed in the [example](examples/ts-pilot/README.md#what-the-second-run-showed); their repairs are tested offline only. The twenty logs of that run, with site details removed, are part of the example, so the whole run can be rehearsed offline; a public test does so on every run of the suite. Added since and tested offline only: a resubmission after a stop by the scheduler alone, readable names for "lowest of" states, reviewer packets with an automatic reviewer run, a watcher that starts a lead agent by itself, a stability job and a spin check for open-shell species, a Windows installer, agent programs set up once per computer with a check that starts each one, a watcher check that stops at a lost sign-in and records it once, and a ChemDraw drawing as the example's starting point. On the development computer a Codex lead started inside Codex's own sandbox could not read the private sign-in folder, reach the internet or start another agent (probe of 23 November), so it could not submit jobs or start a reviewer. Since then a woken lead only records requests, and the watcher, which runs as the user, submits the jobs, starts the configured reviewer and returns the outcomes as events; a replay with fake agents ran this through a held transition state, its retry, a review and the IRC submissions. The installer ran for real once, on a fresh clone on the development computer, and the watcher has run from Windows Task Scheduler for a simulated project. On 24 November an offline dress rehearsal ran the whole Claisen example with real Codex agents and nobody acting: from the first four submissions, the watcher and the woken lead took it through the held transition-state search, its retry, three reviews by a Codex reviewer the watcher started (AGREE at the transition state, the IRC and the energy table) and the report, in 20 minutes. Two earlier rehearsals found and led to fixes for folder permissions that hid a sandboxed lead's files from the user and for unlabelled barrier references. A job waiting in the queue, the large-file notice, a session left idle for long, key-based login and macOS have yet to be exercised on a real site.

The release requirements are in [revision 2](docs/SPEC.md). The [scaffold boundaries](docs/DEVIATIONS.md) describe the replay and pending release work.

| Component | Status |
|---|---|
| Specification, schemas, reference data and examples | implemented, tested offline |
| Transition-state example (Claisen rearrangement) | run to its end on one real Slurm site. All nineteen jobs passed: the transition state is verified and the IRC connects it in both directions to the two intended minima. Its twenty logs, with site details removed, replay offline in a public test with the same verdicts and energy table. The plan was changed afterwards (atom roles for the mode check, the diagram's zero at the lowest shape, method revision 2, and its two molecules now read from a ChemDraw drawing with byte-identical inputs), so a new live run needs a new approval |
| [Diels–Alder example](examples/diels-alder/README.md) | Prepared from a drawing of 1,3-butadiene, ethylene and cyclohexene. The first jobs can be rehearsed offline. No cluster run or results yet. |
| Agent role instructions (draft revision 1) | the lead and reviewer instructions were followed through one real run of the transition-state example, with the reviewer started by hand. Offline, `dft review run` started a real Codex reviewer on a replayed transition state, and the watcher woke a real Codex lead on a simulated project. Awaiting review by a computational chemist |
| Bootstrap and platform install scripts | Windows: `install.cmd` fetches the pinned Python, checks its fingerprint, and builds the environment from the lock. Tested offline with a stand-in archive: preview, checksum failure, interrupted work and reuse. Run for real on fresh clones on the development computer only. macOS: `install.sh` refuses until its locks exist |
| Package installation and platform locks | Windows x64: the Python 3.12.16 archive and every wheel pinned by SHA-256; the offline suite passes on an environment built from them. macOS runtime tables and locks do not exist |
| Ledger | implemented, tested offline. Schema 5 adds the lead's requests; older ledgers are migrated in place |
| Private site profiles and allocation policy | implemented, tested offline. A woken lead reads a project copy of the pinned policy, never the private site folder |
| Gaussian 16 input maker | eight job kinds tested offline (the stability job only offline) against synthetic inputs and historical submitted decks. Minimum, single-point, frozen-distance, transition-state, restarted transition-state, IRC and IRC-end inputs ran on one real Slurm site |
| Gaussian 16 reader, geometry extraction and mode displacement | ported and tested offline with native logs and synthetic evidence |
| Slurm renderer | job script guards, Gaussian 16 C.01 start-up, scratch creation and removal, and completion marker on one real Slurm site |
| Minimum gate, revision 2 | ported and tested offline against recorded verdicts and the ethylene rehearsal. Passed thirteen real minima on one site, two of them optimised from IRC ends |
| Site comparison, lead decisions and bounded retries | implemented, tested offline |
| Single-point gate, revision 1 | ported and tested offline, including rotation and printed-coordinate differences. Passed fourteen real single points on one site, by coordinates and by parent checkpoint |
| Constrained gate, revision 3, and same-minimum gate, revision 1 | ported and tested offline against recorded frozen-distance guesses and endpoint identities. The constrained gate passed the same real frozen-distance guess in two runs |
| Stereo descriptors, revision 1, geometry windows and log consistency | tested offline with synthetic structures, fitted ring planes and native log evidence |
| Controller and cost accounting | submission with recorded identity, accounting and settlement on one real Slurm site |
| Simulated transport | implemented, tested offline |
| Composite energies, balanced differences and effective barriers | ported and tested against recorded tables from two earlier in-house projects |
| Single-state and pathway reports | tested offline for qualified states, incomplete paths, lead notes and assessments, cost and fingerprinted table reviews. The pathway report also lists reviewer checkpoints. Both reports have been built from real data, the pathway report once with a verified step. Table reviews, lead notes, the reviewer list and readable names for "lowest of" states are tested offline only |
| Pilot command-line interface | implemented, tested offline |
| Watcher and event delivery | tested offline for a single point on a qualified minimum and a preauthorized IRC endpoint optimization. `dft agent wake` starts a lead agent detached and holds its events under a lease until it acknowledges; a woken lead cannot record a reviewer's answer itself. Offline, on simulated projects, one manual tick woke a real Codex lead twice: each time it worked through the events and acknowledged them with a handoff within three minutes. The first run exposed a self-written review, now refused. `dft watch tick --wake` wakes the lead configured on this computer. With the sign-in lost, a tick stops at the first failure and records one escalation for the outage, and status and resume show since when (tested offline). The watcher carries out the lead's submission and reviewer requests, can hold submissions to a running limit (`--max-running`), delivers refusals and reviewer answers as events, and writes one line per tick to `watch/tick.log` (tested offline). On 23 November the user registered the generated definition with Windows Task Scheduler for a simulated project: it ran every minute from registration without a window, the first tick with queued events woke a real Codex lead inside Codex's sandbox, which read the results, left the IRC checkpoint for a reviewer, recorded six submission requests and acknowledged in under two minutes, and the next tick submitted the six jobs to the simulator. Not yet woken by a real cluster job |
| Resume | implemented, tested offline. For a woken lead it reads only the project folder and reports the watcher's last tick |
| Scheduler definition generators | implemented, tested offline, including definitions that wake the configured lead. Windows refused the first generated file at registration (`unable to switch the encoding`); the file is now UTF-16 as Task Scheduler itself writes it, names the user, runs on battery and starts the windowless `pythonw.exe`. The corrected Windows file was registered with `schtasks /Create` and ran every minute from registration. Nothing has been registered on macOS |
| Free-energy diagram, SVG and PNG | ported and tested offline with project evidence and a reviewed synthetic table. Drawn once from a real project. The review status line, the one-statement-per-line notes, readable "lowest of" names and labels below the minima are tested offline only |
| SSH transport | pinned host key accepted and log, checkpoint and scheduler files collected on one real Slurm site |
| Remote helper | the general version ran under Python 3.9.21 on one real Slurm site, including the parent checkpoint copy. The repaired status check answered correctly while twenty real jobs ran. A job waiting in the queue has not been seen on a real site |
| Sign-in broker | Windows password prompt exercised on one real Slurm site |
| Opt-in login methods | stub |
| Four-core-hour live pilot approval and reporting | implemented, tested offline |
| Cluster onboarding | implemented, tested offline |
| Live preflight | run on one real Slurm site |
| ChemDraw intake | CDXML surveys, mapped species and step changes ported and tested against frozen drawings. The Claisen example reads its two molecules from a drawing written by a script, not saved by ChemDraw itself |
| 2D read-back | fresh RDKit SVG, facts and mol-block stereo round trip tested offline |
| 3D preparation | conformers, tetrahedral placement and exported coordinates reproduced offline |
| 3D geometry read-back | standalone formatted-checkpoint and Gaussian-log screen tested with recorded and synthetic coordinates |
| Plan and job graph | tested offline for graph dependencies, conditional successors, checkpoints, budget and attempt limits |
| Plan approval | cap and digest bound to the supplied confirmation. Research protocol vetting and independent review remain pending |
| Recovery recipes and transition-state restarts | ported and tested offline with recorded decisions, selected steps and bounded resources. The retry after a held transition-state search (recovery table revision 1) worked once on a real site, with the smaller-step route from a chosen step. The resubmission after a stop by the scheduler alone (revision 2) is tested offline only |
| TS gate, revision 1 | ported and tested offline with displacement vectors. On one real site it held a search that Gaussian stopped and passed the restarted search |
| IRC gate, revision 1 | ported and tested offline with checkpoint and recomputed starts, paired directions and corrector stops. Passed one real pair in which both directions ended at the corrector limit. Recording the pair verdict for both directions at once, and the supplying direction as an end minimum's parent, is tested offline only |
| Relaxed scan and point selection | ported and tested with a native scan, a synthetic off-target point and a lead-selected successor |
| Spin check, revision 1 | open-shell jobs compare the spin expectation value with S(S+1). Tested with synthetic logs only; no method entry admits open-shell species yet |
| Stability job, revision 1 | Gaussian's `Stable` from a minimum or transition-state checkpoint; an instability is a HOLD. Tested with synthetic logs only; not yet run on a real calculation |
| Reviewer packets | read-only copies with a fingerprinted manifest for the plan, a job checkpoint or the energy table. Built from replayed projects, tested offline |
| SI package | stub |
| 3D images | stub |
| Pilot verdict and lead decision history | implemented, tested offline |
| Large-file notices | implemented, tested offline |
| Pilot archive opt-out notice and approval record | implemented, tested offline |
| Reviewer run and answers | `dft review run` starts a configured program and records its AGREE, DISAGREE or CANNOT TELL against the packet; only AGREE releases a job. Tested offline with fake programs and once with a real Codex reviewer on a replayed transition state (AGREE in 79 seconds). Without `--agent-argv` it starts the reviewer configured on this computer; a woken lead may only request that one, and the watcher starts it; each answer records which program gave it and the fingerprint of its argument list (tested offline). Not yet used in a live run |
| Agent configuration | `dft agent configure`, `show` and `check`: the lead and reviewer programs are set once per computer in private settings, and `check --try` starts a program with a one-word test question. Tested offline with fake programs. Codex runs its own commands under separate sandbox accounts on Windows, so a woken Codex lead with its default sandbox cannot reach the cluster sign-in or start a reviewer itself; the watcher does both for it. Claude Code has not been tried |

Run the offline suite from the repository root with `python -B -m unittest discover -s tests -t .`. The helper-only suite is `python -B -m unittest tests.live.test_helper` and runs independently on Python 3.9. Python 3.6 runtime compatibility is unverified. Tests use `.test-tmp/`. Diagram rendering uses Matplotlib. Structure tests require RDKit and NumPy. The core command interface and cluster helper use the standard library.

The private regressions replay submitted inputs and recorded verdicts from two earlier in-house projects when their local indexes are available. Each disagreement fails a test. Verdict differences concern a historical ring label. The input regression includes exact route wording, printed coordinate digits and frozen records. [Evidence and review boundaries](docs/DEVIATIONS.md)
