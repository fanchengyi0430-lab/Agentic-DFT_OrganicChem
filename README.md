# Agentic cluster DFT skill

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

The jobs in the plan name their species, elementary step when applicable, input source, parent and successors. A constrained job sets its planned distances before freezing them. An IRC direction reads a verified copy of the qualified transition state's checkpoint. Endpoint jobs select a qualified side by its reacting-bond changes. An optional `same_as` minimum provides the `same_as_reference` measurement for conditional successors. [Plan schema](schemas/plan.schema.json)

Use `dft next` for ready job IDs and `dft status` for holds, attempts and remaining budget. Each command accepts `--project PROJECT`. Preview the exact input and batch script with `dft job show --job JOB`. Record a due reviewer checkpoint with `dft job review --job JOB --reason-file REASON`. Submit with `dft cluster submit --job JOB`.

A scientific RETRY requires a recorded lead decision. Use `dft decide --project PROJECT --attempt ID --verdict GATE --kind retry --reason-file REASON`. Add `--recovery-file FILE` for a lead-selected recipe, earlier optimization step or changed allocation. With recovery revision 1, a transition-state HOLD for `wrong_eigenvalues` can be answered with `{"recipe":"ts_search","step":3}`, substituting the step you reviewed. The smaller-step route comes first. A second failure needs a new decision for `NoEigenTest`. The controller checks the next input and resources before recording the decision. Each submission needs a full reservation under the existing cap. [Recovery recipes](references/recovery.json)

## Return to an interrupted rehearsal

Run `python dft resume --project "../ethylene rehearsal"` after advancing the simulation clock. It reconciles existing intents, collects finished work, settles available accounting and lists pending events. An event packet carries the event IDs and claim token. Record a durable handoff with `dft watch ack --event ID --token TOKEN --handoff TEXT --project PROJECT`. Repeat the event option for each ID.

`dft watch tick --project PROJECT --wake-argv FILE` performs one observation. FILE is a private JSON array with an absolute executable and one separate `"{packet}"` argument. A failed launch keeps its events queued. Delivery backoff and leases advance with the simulator clock. `dft watch definitions --project PROJECT --output FOLDER --executable ABSOLUTE_DFT --wake-argv FILE` writes Windows and macOS definitions. Template copies are in `bootstrap/watch-templates/`. Registration and real agent wake-ups have not been tested.

## Assemble a pathway

A plan's `energy` section names two CSV files alongside the plan. The states file uses `state,small_job,sp_job,species,origin,fill_from`. The last three columns provide optional species identity, origin and provenance. Supply the species for atom and charge accounting when a state has no jobs. The differences file uses `name,from,to`. Separate summed species with a spaced plus sign and alternative states with a vertical bar. Put the energy-state IDs in each step's `reactant`, `product` and optional `ts` fields. An ordered path lists its states and the intervening step IDs.

`dft energies --project PROJECT` writes the absolute state table, balanced differences and full-precision evidence to `results/`. A qualified single point must trace to the same state's qualified frequency attempt. Missing qualifications leave cells blank. The report includes harmonic and quasi-harmonic Gibbs energies, the highest forward span for each complete path, and the lead's recorded assessment of an unresolved step. Record that assessment with `dft job assess --project PROJECT --step STEP --reason-file REASON`.

A scan job supplies `scan.kind` (`B`, `A` or `D`), ordered one-based atoms, steps and increment. Its gate records coordinates, energies and source lines for each optimized point. After reviewing the profile, the lead can use `dft job select-point --project PROJECT --job TS_JOB --point NUMBER --reason-file REASON` for a successor with the `scan_point` input source.

## Read a free-energy diagram

With Matplotlib available, run the following from the checkout. The synthetic table includes two routes on a shared energy scale. One route has a qualified saddle and the other has an unresolved barrier. A text label identifies the agent-proposed state.

```text
python dft diagram --table tests/fixtures/three-state-table.json --output "../ethylene rehearsal/results/synthetic-diagram.svg"
```

For a project, `python dft diagram --project PROJECT` draws qualified levels and writes `results/profile.svg` and `results/profile.png`. Harmonic levels carry bracketed quasi-harmonic values. For a standalone table, `--table` requires a review decision and matching SHA-256 fingerprint. The fixture carries a synthetic review decision.

## Component status

Offline testing used a folder-backed clock for the rehearsal. For the live paths, a local SSH stand-in launched the real helper with fake Slurm commands, a substitute login-environment probe, the sanitized native minimum log and synthetic single-point and checkpoint outputs. The session tests used a Windows named pipe and real broker processes. A local Bash run exercised success, executable failure and wrong-node placement with substitute Gaussian startup. On one real site the general helper has since run minima, single points that read a parent checkpoint, a frozen-distance guess and one held transition-state search, and both reports were built from real data. An IRC, an endpoint minimum, a recorded retry after a held search, the large-file notice, a session left idle for long, key-based login and macOS have yet to be exercised on a real site.

The release requirements are in [revision 2](docs/SPEC.md). The [scaffold boundaries](docs/DEVIATIONS.md) describe the replay and pending release work.

| Component | Status |
|---|---|
| Specification, schemas, reference data and examples | implemented, tested offline |
| Transition-state example (Claisen rearrangement) | run once on one real Slurm site. Five minima, five single points and the frozen-distance guess passed. The transition state is not yet verified |
| Agent role instructions (draft revision 1) | written, not yet run anywhere |
| Bootstrap and platform install scripts | written, not yet run anywhere |
| Package installation and platform locks | Windows x64 package versions and wheel hashes recorded from one developer environment. Installers, the interpreter and macOS locks are stubs |
| Ledger | implemented, tested offline |
| Private site profiles and allocation policy | implemented, tested offline |
| Gaussian 16 input maker | seven job kinds tested offline against synthetic inputs and historical submitted decks. Minimum, single-point, frozen-distance and transition-state inputs ran on one real Slurm site |
| Gaussian 16 reader, geometry extraction and mode displacement | ported and tested offline with native logs and synthetic evidence |
| Slurm renderer | job script guards, Gaussian 16 C.01 start-up, scratch creation and removal, and completion marker on one real Slurm site |
| Minimum gate, revision 2 | ported and tested offline against recorded verdicts and the ethylene rehearsal. Passed six real minima on one site |
| Site comparison, lead decisions and bounded retries | implemented, tested offline |
| Single-point gate, revision 1 | ported and tested offline, including rotation and printed-coordinate differences. Passed six real single points on one site, by coordinates and by parent checkpoint |
| Constrained gate, revision 3, and same-minimum gate, revision 1 | ported and tested offline against recorded frozen-distance guesses and endpoint identities. The constrained gate passed one real frozen-distance guess |
| Stereo descriptors, revision 1, geometry windows and log consistency | tested offline with synthetic structures, fitted ring planes and native log evidence |
| Controller and cost accounting | submission with recorded identity, accounting and settlement on one real Slurm site |
| Simulated transport | implemented, tested offline |
| Composite energies, balanced differences and effective barriers | ported and tested against recorded tables from two earlier in-house projects |
| Single-state and pathway reports | tested offline for qualified states, incomplete paths, lead assessments and cost. Each was built once from real data |
| Pilot command-line interface | implemented, tested offline |
| Watcher and event delivery | tested offline for a single point on a qualified minimum and a preauthorized IRC endpoint optimization |
| Resume | implemented, tested offline |
| Scheduler definition generators | implemented, tested offline |
| Free-energy diagram, SVG and PNG | ported and tested offline with project evidence and a reviewed synthetic table |
| SSH transport | pinned host key accepted and log, checkpoint and scheduler files collected on one real Slurm site |
| Remote helper | the general version ran under Python 3.9.21 on one real Slurm site, including the parent checkpoint copy. Its status check while a job is queued was repaired afterwards and that repair is tested offline only |
| Sign-in broker | Windows password prompt exercised on one real Slurm site |
| Opt-in login methods | stub |
| Four-core-hour live pilot approval and reporting | implemented, tested offline |
| Cluster onboarding | implemented, tested offline |
| Live preflight | run on one real Slurm site |
| ChemDraw intake | CDXML surveys, mapped species and step changes ported and tested against frozen drawings |
| 2D read-back | fresh RDKit SVG, facts and mol-block stereo round trip tested offline |
| 3D preparation | conformers, tetrahedral placement and exported coordinates reproduced offline |
| 3D geometry read-back | standalone formatted-checkpoint and Gaussian-log screen tested with recorded and synthetic coordinates |
| Plan and job graph | tested offline for graph dependencies, conditional successors, checkpoints, budget and attempt limits |
| Plan approval | cap and digest bound to the supplied confirmation. Research protocol vetting and independent review remain pending |
| Recovery recipes and transition-state restarts | ported and tested offline with recorded decisions, selected steps and bounded resources. The retry after a held transition-state search (recovery table revision 1) is tested offline only |
| TS gate, revision 1 | ported and tested offline with displacement vectors. It held one real search that Gaussian stopped. No real transition state has passed it yet |
| IRC gate, revision 1 | ported and tested offline with checkpoint and recomputed starts, paired directions and corrector stops |
| Relaxed scan and point selection | ported and tested with a native scan, a synthetic off-target point and a lead-selected successor |
| Spin gate | stub |
| Reviewer packets | stub |
| SI package | stub |
| 3D images | stub |
| Pilot verdict and lead decision history | implemented, tested offline |
| Large-file notices | implemented, tested offline |
| Pilot archive opt-out notice and approval record | implemented, tested offline |
| Same-tool reviewer invocation | stub |

Run the offline suite from the repository root with `python -B -m unittest discover -s tests -t .`. The helper-only suite is `python -B -m unittest tests.live.test_helper` and runs independently on Python 3.9. Python 3.6 runtime compatibility is unverified. Tests use `.test-tmp/`. Diagram rendering uses Matplotlib. Structure tests require RDKit and NumPy. The core command interface and cluster helper use the standard library.

The private regressions replay submitted inputs and recorded verdicts from two earlier in-house projects when their local indexes are available. Each disagreement fails a test. Verdict differences concern a historical ring label. The input regression includes exact route wording, printed coordinate digits and frozen records. [Evidence and review boundaries](docs/DEVIATIONS.md)
