# Agentic cluster DFT calculation workflow skill

**Revision 2 · 20 November 2026.** Requirements and release criteria below describe the planned product. See [current scaffold status](../README.md) for tested capabilities.

- A-01–A-04 limit agent and chemistry scope, set a decimal 2 GB notice and adopt MIT.
- A-05–A-11 settle pilot choices, escalation, budget guarantees, wake prerequisites and broker use.
- A-12–A-16 settle the second core test, proposed pilot caps, login alternatives, intake order and public-release criteria.
- A-17 (3 December 2026) makes the repository public as a demonstration before the method review. The review is required before a method entry gets the status `vetted`.

## 1. Status and provenance

Revision 1 recorded the approved requirements. Claude supplied the scientific design and Codex designed the implementation. Amendment 01 records the decisions applied here.

A **gate** checks evidence against a written rule. A **protocol** specifies reviewed computational methods and conventions. Sections 5–14 describe the proposed product. Section 15 records the origin. Sections 16–18 define the tests still needed.

## 2. Plain-language overview

Give your agent the reaction drawings and the question you want answered. A description or literature reference can stand in for a drawing. The agent asks which minima you know and whether you can suggest a transition state. It redraws every structure with its connectivity, charge, spin multiplicity and stereochemistry, and labels its own proposals.

You approve one plan covering the structures, steps, method, expected computing time and maximum spend. The agent then chooses starting geometries, interprets failures and decides what to try next. A fresh instance of your agent checks its work at four scientific checkpoints.

While your computer is awake and you are logged in, a local program calls the agent back when calculations finish. If your computer is off, submitted jobs can finish on the cluster. The agent collects them when you return. You hear from it if continuing would exceed your limit, change your question or require you to restore access.

The report and free-energy diagram identify which states each barrier connects. A gap marks a missing barrier, and the report explains whether further work looks worthwhile. The workflow cannot guarantee that a proposed pathway exists or that a search found the lowest-energy pathway.

## 3. Scope and non-goals

Version one covers closed-shell main-group chemistry initially, using density functional theory (DFT) in Gaussian 16, the Slurm job scheduler and Secure Shell (SSH) for cluster access. The element-agnostic model accommodates future extensions. Transition-metal features are deferred. Each supported class needs its own release test. An **adapter** isolates the interface to a calculation program, scheduler or conformer pre-screen so later releases can add alternatives. [R-16–R-18]

Develop in a new repository and external project directories. The same data exclusions apply to private and public examples. Arbitrary remote commands, silent changes of approved protocol and running AI services on a cluster login node are outside scope. [R-08–R-09, R-18, R-26–R-27, R-30–R-34]

## 4. Approved requirements

| ID | Approved requirement | Implemented by design in § |
|---|---|---|
| R-01 | Serve an organic chemist without computational training who can judge inputs and results but cannot work with the agent during calculation. | 5, 6, 13 |
| R-02 | The user brings an AI agent and cluster. The repository automates ChemDraw input through a report file and energy diagram with ΔG, activation barriers and other key quantities clearly labelled. | 5, 7, 13 |
| R-03 | The AI agent makes most scientific judgements during computation. | 6, 7 |
| R-04 | Prompt for every minimum the user can provide, including reactants, intermediates and products, as drawings, literature references or word descriptions. | 5, 7 |
| R-05 | Transition-state guidance is optional. It may be a structure, description or research background supplied by the user or found by the agent. | 5, 7 |
| R-06 | The agent may propose missing intermediates. Acknowledge everything it proposes to the user and distinguish it from user input in plan and report. | 5–7, 13 |
| R-07 | Redraw the interpretation of every structure in the plan so the user can confirm connectivity, charge, spin multiplicity and stereochemistry. | 5, 7, 14 |
| R-08 | Obtain one plan approval covering species, steps, method, estimated core-hours and a hard core-hour cap. | 5, 6, 11 |
| R-09 | After approval escalate only projected cap overruns, changes to the approved chemistry, or cluster access that needs user action. (amended by A-07) | 5, 6, 11 |
| R-10 | In both modes the local watcher re-invokes the agent at job completion while the computer is awake and the user is logged in. (amended by A-10) | 5, 10, 16–17 |
| R-11 | In both modes, if the PC was off, the agent catches up on everything finished at the next session. | 5, 10, 17 |
| R-12 | Ship deterministic coded gates and use an independent reviewer agent with fresh context at key points. | 6, 7, 10, 17 |
| R-13 | The agent chooses a protocol from the vetted menu shipped with the repository and explains its choice in the plan. | 5, 8 |
| R-14 | If a transition-state search fails, mark the step unresolved and give no barrier number. | 7, 13 |
| R-15 | Assess whether continued pursuit is scientifically reasonable. If leaning yes, propose guidance, fixes and directions. If leaning no, explain why. | 7, 13 |
| R-16 | Release closed-shell main-group core, competing pathways, ion pairs and explicit counterions, then radicals and open-shell chemistry. Defer transition metals to a later version. (amended by A-02) | 8, 9, 16 |
| R-17 | Design an element-agnostic model for the four classes. Each requires its own passing textbook reaction. Reject metal-containing systems before approval. (amended by A-02) | 7–9, 16–17 |
| R-18 | Version one supports only Gaussian 16 on Slurm over SSH. Provide clean boundaries for other codes, schedulers and pre-screening tools such as xTB/CREST later. | 9, 11, 14, 16 |
| R-19 | Always produce the summary report and energy diagram. | 12–13 |
| R-20 | Archive raw outputs by default and explain the consequences of opting out. Notify at 2 GB (2 × 10⁹ bytes) for any file or one collection in total, adjustable per project. (amended by A-03) | 5, 12 |
| R-21 | Produce supporting information (SI) ready for submission, 3D structure images and a plain-language decision log only on request. | 12–13 |
| R-22 | Always keep a decision log written for agent review. | 6, 9, 12 |
| R-23 | Claude Code or Codex can each operate a project alone using plain Markdown and command-line tools. Use a fresh reviewer of the same tool. (amended by A-01) | 5, 6, 9–10, 16 |
| R-24 | The fresh-context reviewer is a sub-agent of the same tool. | 6, 10, 17 |
| R-25 | Use an SSH key, agent or user-opened session through the sign-in broker on both platforms. Store no project secret. (amended by A-11) | 5, 11, 14 |
| R-26 | Explain optional login risks and require explicit acknowledgement. Support only the OS keychain or a site-issued expiring credential. Exclude plaintext password files. (amended by A-14) | 5, 11 |
| R-27 | Keep one job ledger, hashes of every input and output, gate verdicts and the decision log. Use Git history for old tool versions. No release-selection receipts. | 9, 11–12, 15 |
| R-28 | Support Windows and macOS. | 10–11, 14, 16–17 |
| R-29 | Supply the ethylene worked example and develop the Claisen rearrangement as the transition-state pilot. (amended by A-05) | 5, 15–17 |
| R-30 | Exclude all data from the author's unpublished research projects. | 15–17 |
| R-31 | A release is done when a textbook reaction of its class runs on the example site from a fresh clone, from ChemDraw to energy diagram, with no manual help after plan approval. | 16–17 |
| R-32 | Start private under MIT. Go public after release 1 passes from a fresh clone on the example site, the credential and private-data scrub passes, and a computational chemist reviews the menu. (amended by A-04, amended by A-16; under A-17 the repository is public as a demonstration before that review, which is required before an entry is `vetted`) | 8, 16, 18 |
| R-33 | Run ethylene first at each new cluster with a separately approved pilot cap. Stop onboarding if site charges cannot be bounded. (amended by A-08, amended by A-09) | 5, 11, 16 |
| R-34 | Leave this workspace and its running projects untouched. | 15–17 |

## 5. User journey

1. **Install.** In a fresh copy of the private release, run the setup command for your computer. Point your AI tool at the quick start. It checks a sample drawing, a fresh reviewer and a return call after a sample completion notice. Choose a project folder outside the downloaded repository. [R-01, R-23–R-24, R-28, R-32, R-34]
2. **Connect the cluster.** Provide the site instructions and available allocation. Use a key or sign in privately to the connection program. Setup describes optional login methods and their risks. Approve the small, separate cost limit for the ethylene pilot, the first job on every new cluster. It checks calculation and retrieval before research spending begins. [R-18, R-25–R-26, R-29, R-33]
3. **Describe the chemistry.** Supply every known reactant, intermediate and product, including separate fragments and counterions. Drawings, references and descriptions all count. Share any transition-state sketch, approach direction or background. The agent labels its own research and suggestions. [R-04, R-05, R-06, R-07]
4. **Approve once.** Check the redrawn structures, steps, reference states and additions. The plan explains the method, searches, estimated cost and hard limit. One core-hour means one processor core allocated for an hour. Set reporting choices and correct any drawing before approving the reviewed plan. [R-06–R-09, R-12–R-13, R-20]
5. **Let it run.** The agent handles failures and resumes from saved evidence. After sleep or shutdown it checks finished jobs before sending more work. A budget or chemistry question stops only the affected work. A login interruption may require you to sign in again. [R-03, R-09–R-12, R-25]
6. **Read the result.** Open the report and diagram. Follow evidence links for individual conclusions. Suggested species retain their origin after verification. Each missing barrier has an assessment. The report gives computing time and file availability. Request supporting information, structure pictures or a readable decision history if needed. [R-02, R-06, R-14–R-15, R-19–R-20, R-21, R-22]

## 6. Roles, authority and escalation rules

The user owns the question and cap. The lead makes every scientific and operational decision between approval and report, including retries, branch closure and interpretation. Only the controller commits cluster actions or cost. Gates, controller, watcher and reporter apply written rules. Record each judgement once with evidence and conditions for reuse in later sessions. [R-03, R-08–R-12, R-22–R-24]

The lead invokes a fresh sub-agent of its own tool to review the plan before the user sees it, each job checkpoint the plan marks, and the final energy table. A plan can mark a transition state (TS) before its intrinsic reaction coordinate (IRC), an IRC before end optimisations, or an optimised end before its single point. The IRC follows a TS downhill towards its endpoints. Give the reviewer the question, drawings, factual plan or results, rules and linked evidence. Start without inherited chat history and mount only the packet and named evidence. Exclude the lead's reasoning and decision log. The reviewer returns `checkpoint_id, evidence_hashes, findings, disposition, reasons` with read-only access and no cluster authority. Materially changed evidence reopens review. If a job checkpoint draws DISAGREE or CANNOT TELL and a permitted attempt cannot address the objection, the lead closes its blocked jobs and assesses the affected steps without asking the user. A rejected candidate cannot advance to IRC. [R-07, R-12, R-23–R-24]

Escalate only when projected spend exceeds the cap, when computing the proposed branch would replace or contradict a user-supplied species or change the approved mechanism, or when the cluster/login needs the user. The user approved access interruptions as the third escalation reason. Record the affected branches, evidence, cost and options including closure. Wait for explicit authorization there. Continue unaffected branches within their authority. A waiver of a failed scientific gate is never an escalation option. Disclose an in-scope proposed intermediate in the plan addendum and report without a new approval prompt. [R-06, R-08–R-11, R-25]

## 7. Scientific workflow

Scientific tolerances for conformer screens, mode projections, equivalence, spin and pilot comparisons are **set in a Claude-authored reference file** under `references/gates/` or `references/pilots/`. A small imaginary frequency still fails the minimum rule. The lead can investigate and obtain new evidence. [R-03–R-08, R-12–R-18]

| Stage | Required evidence and gate | What it permits |
|---|---|---|
| 1. Intake | Species table with name, role, charge, multiplicity, stereo labels, origin and atom map. For each elementary step declare forming and breaking bonds using stable atom identifiers. Balance elements, isotopes when specified, and charge for every diagram state, including spectators. | Construct a plan with explicit gaps and ambiguities. |
| 2. Read-back and plan | Redraw every supplied or inferred structure, including TS hints, and label uncertain features. Bind these depictions, method, references, budgets, and the independent plan review to the exact plan approved by the user. | Start project calculations under that approval. |
| 3. Prepare 3D | Generate plausible conformers of each minimum, record seed and selection, then perform a bounded DFT re-rank within the plan. Read connectivity and stereochemistry back from the actual 3D coordinates, compare with the intended species and retain the map. | Prepare selected starting geometries with documented coverage. |
| 4. Minima | Require normal termination, converged optimization, complete frequencies, zero imaginary frequencies, unchanged connectivity and stereo, and the planned charge and multiplicity. Check wavefunction stability and spin contamination for supported open-shell cases. | Qualify a minimum and its own thermal evidence for the stated protocol. |
| 5. Search | Follow the fixed ladder below. Every rung has a finite attempt and core-hour allowance. Preserve unsuccessful attempts and the reason for moving on. | Produce candidates for a saddle-point check, or close the step unresolved. |
| 6. TS and connection | Require a converged stationary point with exactly one imaginary frequency. Its displacement must move the declared forming and breaking bonds in the required correlated directions, allowing reversal of the entire mode sign. Run both IRC directions, optimize both endpoints and pass minimum and graph-matching checks. | After the pre-IRC review, run the IRC. After endpoint evidence, establish the specific connected step. |
| 7. Unexpected endpoint | Identify the reached minimum and compare its graph, stereo, charge, multiplicity and conformer to intended states. Record an unexpected connection as a finding. | Adopt an agent-proposed intermediate within scope, or escalate a changed question under §6. |
| 8. Single points | A single point evaluates electronic energy at a fixed geometry. Bind each higher-level value to the exact qualified geometry, method, electronic state and its own lower-level frequency calculation. Check normal termination and electronic convergence. | Assemble same-state composite energies. |
| 9. Energy assembly | Check balanced coefficients, component completeness, reference zero and compatible thermochemical conventions for every row. Check TS-to-endpoint lineage for every barrier. | Generate the energy table defined in §13 for independent review. |
| 10. Report | Verify review of the final table, provenance, state status, all labels, actual spend against the cap, caveats and assessment for each unresolved step. | Publish a complete or partial report and diagram. |

The TS ladder runs in this order. **First**, use the user's hint when available to prepare a guided guess with constrained reactive distances, then release the constraints for TS optimization. If the hint is absent, the lead can document a proposed guess from the plan or mark that rung inapplicable. **Second**, run a relaxed scan along the reactive coordinate and start TS optimization from a supported maximum. An endpoint maximum without evidence of a turning region supplies no saddle. **Third**, use QST2 or QST3, Gaussian's endpoint-guided searches using two optimized endpoints and, for QST3, a third TS guess. Ensure corresponding atom order throughout. **Fourth**, try an alternative approach geometry or conformer. A skipped or failed rung keeps its reason and cost. The lead cannot recycle exhausted allowances by renaming a step.

**PASS** means all required checks passed. **RETRY** identifies an applicable bounded recovery. **HOLD** requests the lead's judgement. **ERROR** identifies evidence the tool cannot process. Record measurements, missing fields and source locations. On HOLD the lead may correct a mapping, choose another allowed candidate or close the branch. Recheck preserved output after a parser repair. A scan maximum, one IRC direction or scheduler success cannot qualify a barrier.

When the ladder is exhausted or further attempts lack scientific justification, mark the step **unresolved**. Explain the decisive evidence and uncertainty. If further pursuit is favoured, propose specific guidance, fixes and directions and say what observation would distinguish them. If disfavoured, explain the chemical mismatch or diminishing value of further searching. Future work needs its own spending authority. [R-09, R-14–R-15]

## 8. Method menu

Store one machine-readable entry per protocol in `references/protocols/<id>.json`. Require `id, revision, status, valid_classes, opt_freq, single_point, solvent, dispersion, grid, thermochemistry, citations, limitations`. Each level gives program, functional, basis or element-specific assignments, electronic-state treatment and convergence settings. Solvent includes phase, model, solvent name and where applied. Dispersion distinguishes an added correction from the functional itself. Thermochemistry defines the model, frequency scaling, low-frequency treatment, symmetry convention, standard-state policy and supported conformer treatment. Citations identify method, basis and conventions by full reference or persistent identifier. Each entry links the relevant gate rules, applicability limits and review in Git. A schema-valid draft is ineligible for selection. [R-08, R-13, R-16–R-18, R-32]

Start with gas-phase M06-2X/6-31G(d) optimization and frequencies and gas-phase M06-2X/6-311+G(d,p) single points. Carry over the documented ultrafine integration grid, native unscaled rigid-rotor/harmonic-oscillator thermochemistry, native symmetry and explicitly recorded pressure. Specify no added empirical dispersion for this entry. **Temperature is a project setting** and must never become an implicit protocol temperature. The plan states temperature, pressure or concentration, reference and conformer convention explicitly. Restrict eligibility to validated classes, elements and conditions. The initial entry has pilot status and is selectable only for the repository’s own pilot examples. Draft entries are ineligible. Only vetted entries are eligible for user projects.

Claude authors the rest of the menu and its scientific thresholds. The lead explains why the chosen vetted entry fits this question and discloses limitations in the plan. If no entry fits, intake reports the unsupported case before approval. A computational chemist must review the menu, including the initial entry, before any entry gets the status `vetted`. Under A-17 the repository is public as a demonstration before that review.

## 9. Architecture

The local Python package `agentdft` exposes the `dft` command. Commands accept structured files or argument lists and return versioned JSON, a machine-readable data format. A **job graph** records dependencies. A **ledger** stores job history in one transactional database. A **hash** fingerprints exact bytes using SHA-256. File references pair a project-relative path with its hash. [R-02–R-03, R-07–R-13, R-16–R-18, R-22–R-28]

| Component in `src/agentdft/` | Responsibility and boundary |
|---|---|
| `intake/`, `depict/`, `conformers/` | Decode drawings, preserve atom identities, generate mapped 2D read-backs and 3D candidates. A pre-screen adapter returns geometries, provenance and ranking units. The first implementation is local. |
| `plan/`, `graph/` | Validate the approved species, steps, references and allowances. Compile them to a directed acyclic graph, meaning every dependency points from earlier evidence to later work. Select only eligible work. |
| `codes/gaussian16/` | Render typed calculations, validate inputs, parse native log blocks/checkpoints, return geometry, modes, thermochemistry and locations in raw output. This adapter owns Gaussian syntax. |
| `gates/`, `review/` | Evaluate the rules, construct evidence-only review packets and bind decisions to evidence. One qualification interface serves job preparation and reporting. |
| `controller/`, `schedulers/slurm/`, `transport/` | Controller admits and reconciles attempts. Slurm adapter translates resource requests and reads allocation history. Transport implements the permitted remote operations over authenticated SSH. |
| `ledger/`, `watch/`, `agent/` | Store events and cost, poll open attempts, deliver work to the user-selected AI command, recover missed events and stale claims. |
| `energy/`, `report/` | Compute values from qualified states using recorded conventions. Render all deliverables from one reviewed table. |

**Project data.** Use stable opaque identifiers independent of molecule name, filename, pose or node. A `Species` has ID, name, role, mapped molecular graph, isotope/formal-charge/stereo annotations, total charge, multiplicity, origin, contributor, source reference and limitations. Origin is exactly `user-drawn | user-described | literature | agent-proposed`. Store who supplied a literature reference and whether the agent inferred a new species from it. Version structures explicitly. A `Step` gives reactant/product terms, path IDs, forming/breaking mapped pairs, optional guides and budgeted rungs. A `State` gives signed or positive integer stoichiometric terms as appropriate to a comparison or composition, conformer IDs, spin state, explicit spectator/counterion terms and reference group. A step may be shared between paths. Alternate spin surfaces have distinct identifiers. Intake must flag metal-containing systems as unsupported before approval.

A `Plan` binds these objects, protocol revision, thermochemical settings, estimate, cap, rung and conformer limits, output choices and reviewer decision. Approval records its digest, timestamp and explicit user assent in the decision log. A `Task` declares type, branch, typed parents, resource envelope, eligibility conditions, gate, checkpoint and retry allowance. An `Attempt` records immutable attempt ID, task ID, package and parent hashes, site ID, intent ID, Slurm identity, lifecycle, cost and terminal evidence. A `Verdict` binds rule version, measurements with units and source locations, required checks, reason codes and disposition. A `Decision` records actor/role, question, evidence references, decision, reason, scope, successor condition and superseded decision if any. Keep origin and verification as separate fields.

**Execution.** Compile minimum preparation, opt/freq, TS rungs, bidirectional IRC, endpoint opt/freq, single points, assembly and reporting from templates parameterized by `Step` and `State`. Represent a chemical cycle by ordered occurrences of states along the path. Calculation dependencies must remain acyclic. A RETRY or newly admitted intermediate appends a bounded task revision with explicit parents and a reason. Reuse a state only when the graph, conformer/geometry, charge, spin, environment, method, thermal conventions and required evidence agree. Invalidate dependent qualifications after material changes and re-evaluate before authorizing computation.

Readiness requires all real parents, current qualifications, checkpoint decisions, branch authority, a valid site and available resources. A scheduler dependency can order already admitted work with fully specified inputs. It cannot decide whether a geometry or mode passed. Start with one execution lane. Permit independent lanes only after testing placement, accounting and failure isolation on that site. Persist intent and full reservation before cluster submission. Persist terminal collection before gating. Publish the decision and its successor event together. Transitions use the current revision in the database transaction so a stale process cannot advance an attempt. An interrupted operation can be repeated against its existing identity without spending twice.

**Repository and project separation.** The release layout calls for `README.md` (user quick start), `SKILL.md` (shared entry for Codex and Claude Code), `agents/{lead,reviewer,resume}.md`, `references/{protocols,gates,pilots,classes}/`, `schemas/`, `profiles/site.template.toml`, `src/agentdft/`, `tests/{unit,sim,platform,live}/`, `examples/{ethylene,ts-pilot}/`, `bootstrap/`, platform dependency locks, `install.cmd` and `install.sh`. Vendor-specific discovery files point to the same Markdown.

The user chooses a project directory outside the clone. It contains `inputs/` (originals), `plan/` (species, steps, depictions, revisions and settings), `runs/<attempt>/` (package, collected files and parsed evidence), `gates/`, `reviews/`, `ledger.sqlite`, `results/` and, when enabled, `archive/`. A plan can list up to 64 structure sources in its own folder, each up to 64 MiB. It accepts `.cdxml`, `.gjf`, `.json`, `.log`, `.md`, `.mol`, `.svg` and `.xyz` files, including `.xyz.json` records. The project fingerprints these files under `plan/sources/` and copies them read-only into the plan review packet at the same paths. Gaussian input and output files supply evidence for the reviewer only. The tool does not parse them as structures or read starting coordinates from them. The decision log and file inventory are tables in that one ledger, exportable on demand. Site and wake configuration live in the user's private application settings outside both directories. Machine-local paths resolve through these settings. Moving a project changes its local root, never its attempt identities. SQLite transactions handle crashes and competing writers more reliably than coordinating independent text logs. The generic graph replaces per-reaction scripts, and per-user locked environments replace reliance on the system Python. Keep the watcher local so cluster login nodes need no AI service.

The release design requires the installers to print the absolute launcher path. The commands below specify the intended release interface. See the quick start for the commands available in this scaffold.

```text
dft site onboard --site my-site
dft project init --project "my reaction" --site my-site
dft intake import --file "starting material.cdxml"
dft plan check --file plan/plan.json
dft plan approve --file plan/plan.json --user-confirmation-file plan/approval.txt
dft next --project .
dft gate check --attempt ATTEMPT
dft review packet --checkpoint CHECKPOINT
dft review close --job JOB --reason-file FILE
dft decide --file reviews/decision.json
dft watch install --project .
dft resume --project .
dft report --project .
```

Desktop notices for open questions are on by default. Add `--no-notice` to `dft watch install` for all scheduled ticks or to `dft watch tick` for one invocation. Set `AGENTDFT_NOTICE=off` in the environment that runs a rehearsal.

The approval command consumes the user's actual response and checked digest. An agent-generated assertion of assent is invalid. `next` reports ready work and reasons for blocked work. It delegates execution to the controller's narrow interface in §11.

## 10. Continuity

The local **watcher** polls without a model. Both modes use the same ledger and resume procedure. The planned service requires an awake computer and a logged-in user. Register a per-user Windows Task Scheduler task or macOS LaunchAgent at login and at intervals while the session can run. Display last successful observation, next poll, oldest undelivered event, connection state and actual gaps in coverage. [R-09–R-12, R-22–R-25, R-28]

Every writer takes the project operating-system lock for short updates. Claim each observation or delivery in SQLite using a fresh token and expiry. Release the lock before long transfers or model invocation. Renew claims during staging and use unique partial files. Only the current token can complete its claim. Recheck ownership and intent before committing irreversible actions.

At each tick, reconcile uncertain intents, query all outstanding identities, finish interrupted collections, verify the stable output inventory and apply deterministic gates. Insert one durable completion event per terminal job and group simultaneous events into one wake when possible. The event is deliverable even if collection is pending. Later evidence updates carry a new revision. Invoke a user-configured executable and argument vector directly, with a read-only packet path as a separate argument. No shell interpolation, remote commands, credentials or full logs in that packet. The **headless** command runs the user's agent without opening a chat window. The user configures its permissions and authenticates that tool during onboarding.

The packet contains `schema, project_id, event_ids, sequence, attempt_ids, scheduler_states, collection_state, verdict_refs, checkpoint_due, budget_remaining, resume_command`. Store the absolute launcher and argument list as `wake.argv` in user settings. Substitute `{packet}` only as a whole argument. Send at least once. Require acknowledgement by event ID and claim token after a durable decision or handoff. A launch failure or expired claim leaves the events queued with bounded backoff. Re-delivery of acknowledged work returns its prior result. An already running lead receives the pending events through the same inbox instead of racing a second lead.

**What can advance on PASS?** Collection, parsing, hashing, cost settlement and report rendering from an already reviewed table are mechanical. A previously specified single point on an exactly qualified minimum, or a preauthorized endpoint optimization from an unambiguous collected IRC side, may be submitted by the controller on PASS if all parents, checkpoint rules and full reservations hold. These actions need no additional wake or model decision. Job-end notifications still re-invoke the agent as required by R-10. Conformer selection outside a fixed approved rule, choosing a scan maximum, advancing a TS rung, the first TS of each step before IRC, the first IRC checkpoint, any non-PASS and final table review require agent attention. No terminal scheduler state alone can unlock a scientific successor.

Every new session runs `dft resume` before asking for ready work. It reconstructs state from the ledger, checks scheduler history and remote attempt directories for **all** unsettled attempts, settles costs when evidence permits, drains the event backlog and reloads current decisions. A powered-off host performs no agent work. Queued cluster jobs or already admitted fixed dependencies may continue. Live re-invocation and off-to-on recovery require platform acceptance testing.

## 11. Cluster access and security

**Site onboarding.** A private `site.toml` stores site alias, SSH host/port and user or config alias, expected host-key fingerprint, login mode, scheduler/account/partition, optional node constraints, resource ceilings and accounting units, Gaussian module/profile/executable and revision, scratch and persistent roots, accounting capabilities and pilot status. Use placeholders in the repository template. Probe with fixed read-only queries for identity, queue/account visibility, permitted partitions, allocation granularity, paths, writable project storage and available software. Check the compute environment again inside the pilot allocation. Never infer a Slurm account from a Unix group or a working compute-node path from a login shell alone. Missing site policy is a cluster-access question. [R-08–R-11, R-18, R-25–R-28, R-33]

Write the private profile, show pilot cost and login mode, and run ethylene first under its separate onboarding cap. Bind its result to the site, allocation policy and program revision. Revalidate after material changes. Estimate research cost from allocated cores, expected runtimes and planned conformer/rung counts using available timings. Show the uncertainty and full reservation separately.

**Authentication.** Prefer an unlocked SSH agent or user-managed key through the native SSH client with strict host-key checking. An SSH agent is the user's local key-signing service. For password or keyboard-interactive two-factor authentication, ship a separate, user-launched `dft session open --site my-site` broker on both platforms. A broker is a small program that holds one authenticated SSH connection and handles requests over it. The user signs in directly through its private terminal or native prompt, outside the AI tool. Use AsyncSSH for keyboard-interactive challenge/response and multiple channels on the authenticated connection. Keep the socket alive for subsequent jobs. Closing the broker, expiry or a reboot can require the user to open a new session.

Expose the five operations through an owner-only Windows named pipe or Unix-domain socket. These are local connections. Verify caller identity and project binding. Keep authentication responses in the broker. Disable prompt logging, echo, forwarded agents and debug dumps. The agent receives only status and handles. Confirm a new host fingerprint against trusted site instructions. A changed fingerprint blocks login.

**Platform design.** Use the broker on both platforms. Native connection multiplexing is outside the design dependency chain.

**Optional methods.** Onboarding says, “Other login methods are available. Each has a different risk. Choose one explicitly to see the risk before enabling it.” Offer a broker-only password stored in Windows Credential Manager or macOS Keychain where the site permits it. Explain that retention beyond the session and access by an authorized local process increase exposure. A site-issued expiring credential is another choice, subject to site policy, expiry and revocation. Explain the risk of use until expiry. Show the selected method, scope, storage, lifetime and revocation procedure before enabling it. Record `site_id, method, risk_text_version, acknowledged_by_user, time, scope, expiry` in private settings and reference the choice in the decision log. Store only an opaque store reference there. Never persist a password, private key, one-time code or token in either project or repository, command arguments, environment dumps or packets. Revocation disables the method and removes the broker's stored reference and stored secret where applicable. No plaintext-file fallback.

| Remote operation | Contract |
|---|---|
| `dft cluster preflight --site SITE` | Fixed discovery queries and a bounded site-scoped storage check. Cannot launch Gaussian. |
| `dft cluster submit --attempt ID` | Validate plan, parents, package bytes and full reservation. Stage only the validated inventory under the project root, verify remote hashes and issue exactly one scheduler invocation for that intent. |
| `dft cluster status --attempt ID` | Observe scheduler, accounting and bounded diagnostics. Reconciliation uses this operation and the existing intent, including before the scheduler ID is known. |
| `dft cluster collect --attempt ID` | List and hash the terminal inventory. Retrieve regular files by relative path and verify stable size and digest before publishing them locally. Support resuming an interrupted transfer. |
| `dft cluster cancel --attempt ID --reason TEXT` | Accept only an active job whose site, project, account, attempt, work directory and scheduler identity match. Record reason and settle its actual cost. No cancellation by free-form job ID, user or queue. |

During preflight the transport installs the bundled helper in a private site directory and checks its hash. Both login modes invoke that fixed helper over SSH. It accepts only the five typed requests and validated file streams. Reject escaping paths or links, unexpected package members, arbitrary scripts and inherited scheduler overrides. Reviewed renderers generate Gaussian and Slurm inputs. Stronger account isolation requires site enforcement.

**Identity and budget.** Generate project, attempt and intent identifiers locally. Commit the plan hash, package digest, parent hashes, maximum core-seconds and intent in one transaction before `sbatch`. An exclusive remote intent in the unique attempt directory guards the actual scheduler call and preserves its reply. Correlate the scheduler's job ID, owner, working directory, name, submission interval and manifest marker. If a site omits the marker in history, require independently bound live identity and remote evidence. Empty output, a transport timeout or a reused job ID cannot authorize resubmission. With ambiguous or conflicting evidence, retain the reservation and hold that attempt. A new attempt needs conclusive disposition of the old one.

Use integer allocated core-seconds internally. Reserve billable allocated cores × maximum billable elapsed seconds, including any site rounding, whole-node allocation or allowed overtime. Disable automatic requeue or reserve its bounded maximum. Admit only if settled spend plus **all** outstanding reservations plus this full reservation fits the cap. Check projected remaining work as well and escalate before committing to a plan that will exceed it. On terminal accounting replace the reservation atomically with allocated cores × elapsed seconds using the site convention, including failed or cancelled work. Ignore duplicate step rows. Missing accounting retains the full reservation. Only an explicit user amendment increases the cap. If a site cannot bound charged core-hours, the controller cannot promise a hard cap and must stop at onboarding.

## 12. Records and outputs

Within `ledger.sqlite`, use `tasks, attempts, artifacts, verdict_refs, decisions, events` as related tables. Store one row per artifact version with role, producing attempt, logical path, byte length, SHA-256, retention and location. Fingerprint every input and output, including originals, rendered scripts, failed outputs, packet evidence and final publications. Hash file bytes before parsing or conversion. Gate files hold the verdict and trace each measurement to its source. A clean Git commit and environment lock digest identify the tools. Retrieve old code from Git history. Schema migrations preserve old attempts and their meanings. [R-19–R-22, R-27]

Always write `results/report.md` and `results/energy-diagram.svg`. Defaults are `archive_raw=true`, `si=false`, `structure_images=false`, `plain_decisions=false`. Keep the agent decision log in all configurations. Requested extras are `results/si/` with methods, energies, frequencies, coordinates and evidence index, `results/structures/` with labelled 3D views, and `results/decisions.md`. An agent log entry records actionable reasons and evidence, without requiring private model deliberations.

Archive raw inputs, logs, checkpoints and failed outputs with a verified inventory. With archiving off, retain working evidence through dependencies and final review. Preserve fingerprints of unavailable files. Changing the setting does not delete existing files. Record opt-out only after showing this notice.

> Turning off the raw-output archive means you may lose the files needed to recheck an energy, investigate a failed search or restart a calculation after cluster storage expires. The report, diagram, file fingerprints, gate verdicts and decision record will be kept.

Notify before transfer if the size is known. Compare individual and total bytes with the user's threshold. Default to 2,000,000,000 bytes, inclusive, for either a single file or one collection total. Allow per-project overrides. Record actual bytes and destination at collection. Delivery requires no reply.

> Large calculation files ({names or count}) will use {size} at {location}. Raw archiving is {on/off}. Available space is {free space or unknown}.

## 13. Report and energy diagram

Open with the user's question, answer and strongest limitation. Include the approved read-backs, distinguish all user inputs from agent proposals, and give the status of every state and step. Show a verification label (`verified` or `unresolved`) and an additional `agent-proposed` label wherever applicable. Give methods and conventions, branch outcomes, costs used/reserved versus cap, archive location, limitations and the §7 assessment for every missing barrier. A partial report and diagram are mandatory even if no state qualifies. [R-01–R-03, R-06, R-14–R-15, R-19–R-22]

For each qualified state, combine its single point with thermal corrections from its own opt/freq geometry. Use `Eᵢ = E_SP,i`, `Hᵢ = Eᵢ + Hcorrᵢ` and `Gᵢ = Eᵢ + Gcorrᵢ`. Gaussian prints both corrections and corrected totals. Keep the electronic and correction terms separately inspectable. Record temperature, pressure or concentration standard state, low-frequency treatment, symmetry number, conformer and electronic-state conventions, units and reference zero. Where specified, add `RT ln(C°RT/p°)` per molecular entity to G, once, for ideal-gas p° to concentration C° in consistent units. Report ensemble weights and degeneracies and use a consistent reference.

Use signed stoichiometric sums for ΔE, ΔH and ΔG. Report each local forward barrier relative to its connected reactant state, identifying associated versus separated species. Label reverse barriers when given. Define the overall highest forward span for an ordered path as the largest rise from a preceding minimum to a later TS on that path. Identify both states. In catalytic cycles name the cycle convention, turnover free energy and wraparound rule before quoting a cycle span. An incomplete path has no overall value. Calculate before rounding. The reviewed table includes ordered state IDs, coefficients, absolute components, differences, units, qualifiers and links to exact run, gate and decision evidence.

The diagram uses horizontal state levels against a labelled reaction coordinate and a vertical ΔG axis with units, zero and temperature. Label step ΔG, elementary ΔG‡ and highest supported span with their references. Separate competing paths with labels and line styles, keep shared zeros explicit and make proposal status visible without colour. Break the line at an unresolved step and label it “barrier unresolved.” With no qualified values, render the labelled states and gaps without quantitative ordinates. Derive every plotted number from the reviewed table and verify agreement before publishing both files as one generation.

## 14. Windows and macOS

From a clone, run `.\install.cmd` on Windows or `sh ./install.sh` on macOS. The launchers select the native architecture, fetch a checksum-pinned environment installer and install a platform-locked Python distribution in user application storage. Proposed resolver is micromamba with explicit package URLs/hashes for Windows x64 and macOS Apple silicon and Intel. Lock Python, NumPy, RDKit, Matplotlib, the SSH library, schema validator and OS integration dependencies. Use no system Python, administrator privileges, global PATH changes or commercial ChemDraw automation. Test an interrupted bootstrap and reuse only a complete matching installation.  [R-02, R-07, R-10, R-18, R-25, R-28]

Deliver CDXML first and ask binary CDX users to Save As → CDXML until equivalent fixture pairs pass. Check the pinned RDKit release for binary CDX support before implementing a bounded reader for documented object, property, length and identifier encodings that preserves page/fragment membership, bonds, stereo, charges and source IDs in the same intermediate model. Separate reaction arrows, labels and TS annotations from molecular graphs. Detect unsupported chemistry-bearing objects, abbreviations and ambiguous stereo and resolve them in intake with visible source/read-back comparisons. Require equivalent CDX/CDXML fixture pairs before shipping binary support. Use RDKit for mapped depictions, distance-geometry embedding (ETKDG), clustering and force-field screening where parameterized. The bounded DFT re-rank remains distinct. Matplotlib's noninteractive renderer writes the energy diagram.

Use path objects and argument arrays, relative paths in records, POSIX paths on the cluster, UTF-8 and explicit Unix line endings (LF) without a byte-order mark for Slurm scripts. Verify transferred script bytes. Use a byte-range lock on Windows and an advisory exclusive file lock on macOS, backed by SQLite transactions on a local filesystem. Close handles before atomic replacement. Test spaces, non-ASCII names, case-insensitive collisions, concurrent writers, sleep and application restart. Register the per-user watcher described in §10.

## 15. Origin

An earlier in-house project informed the separation of scientific review, job control and cost accounting. The scaffold carries forward these design principles.

## 16. Staged release plan and worked examples

For every class release, use the example site. Start from a fresh clone and a new external project, read ChemDraw input and complete the class's textbook reaction through a verified report and diagram **without manual help after plan approval**. A valid unresolved report passes a failure-path test but cannot qualify a class. Keep a finite pilot budget separate from product defaults. On each new cluster the ethylene pilot precedes any reaction. Existing workspace directories are excluded from all tests. [R-10–R-18, R-23–R-24, R-28–R-34]

| Order | Worked example or approved textbook test | Additional acceptance evidence |
|---|---|---|
| Private foundation | Recreate the ethylene worked example from a redistributable ChemDraw drawing. Use the historical plan's explicit 298 K pilot setting. | Prove preflight, opt/freq minimum, identity, accounting, collection and comparison against reviewed pilot criteria. |
| 1 · Closed-shell main group | Use the Claisen rearrangement of allyl vinyl ether, a small, unimolecular, concerted TS pilot with a well-characterized barrier. After Claisen passes, run butadiene + ethylene Diels–Alder. | Verify one connected saddle, two optimized endpoints and the barrier. The second case tests bimolecular standard states and separated reactants. |
| 2 · Competing pathways | Use endo/exo cyclopentadiene–maleic anhydride addition. | Two mapped competitors, both connections verified, same reference and valid relative barriers. |
| 3 · Ion pairs | Use tetraalkylammonium halide ion-pair substitution on a methyl halide. | Discriminate associated and separated references, retain the explicit counterion and test the effect of its placement. |
| 4 · Radicals/open shell | Use 5-hexenyl radical ring closure. | Follow a declared doublet surface and pass stability, contamination, mode and endpoint checks. |
| Later version · Transition metals | Deferred. | No metal-specific gates, protocols, tests or onboarding in this version. |

The four class tests are approved. Fix exact species in each pilot plan. Proposed caps are 4 core-hours for ethylene, 100 for Claisen and 100 for Diels–Alder. Confirm each at plan approval. Build and publish the two worked examples without private project data. Test the initial release from each desktop OS and with the supported agent launchers. Repeat platform and onboarding regressions for each class. Public release requires release 1 passing from a fresh clone on the example site and a clean credentials and private-data scrub. Under A-17 the computational chemist’s review of the method menu is required before an entry gets the status `vetted`, and no longer before the repository is public. Use MIT. Git tags identify tested source versions.

## 17. Testing strategy

| Layer | Test and pass condition |
|---|---|
| Unit · synthetic fixtures | Pair CDX/CDXML depictions for fragments, charges, radicals, wedges and E/Z. Reject lost stereo and unmapped bonds. Build synthetic log blocks with truncated tails, wrong routes, multiple spectra, unrelated modes, reversed IRC sides and mismatched corrections. Require exact verdicts, correct evidence pointers and no numerical barrier for failed cases. |
| Energy and report | Hand-calculate balanced synthetic mono- and bimolecular rows, forward/reverse barriers and a multi-step highest span. Check units, sign, rounding, pressure/concentration correction, status/provenance labels, a completely unresolved diagram and opt-in output defaults. |
| Offline scheduler | Use a simulated Slurm/SSH service with a controllable clock. Inject lost submission replies, duplicate IDs/events, missing accounting fields, delayed records, partial transfers, failed parents, two racing workers and crashes around every commitment. Assert one intent, no duplicate spend, exact cap enforcement and independent branch progress. |
| Desktop and agents | Fresh unprivileged installs on both OS families. Demonstrate key login and a privately opened two-factor session, child-agent context isolation, the named wake command, login scheduling, wake failure, process death, sleep and catch-up. Finish multiple simulated jobs during host downtime. Recover each once logically at the next session. |
| Live | Run the §16 pilots in new directories on the example site. Prove job-end re-invocation with chat closed on an awake host, and later catch-up across actual host downtime. Compare real identities, checks, costs, report and diagram to the plan. No manual data repair, approvals or credential renewal after plan approval in an acceptance run. |

Tests use invented chemistry data or distributable textbook examples only. The release record in Git gives the commit, platform, test reaction and result, with sanitized evidence and no user login or project payload. It is a product acceptance test, with no per-project release-selection receipt. [R-02, R-06–R-12, R-14–R-20, R-23–R-34]

## 18. Risks, unproven items and open questions

TS search dominates scientific risk. An earlier in-house project needed several scans and attempts with the user in the loop. Without xTB/CREST, conformer coverage is limited for flexible molecules. A reviewer from the same vendor shares the lead's potential blind spots, so coded gates carry most of the weight. [R-03, R-12, R-14–R-18, R-24, R-31]

Pilot spending requires confirmation at plan approval. Engineering must verify portable CDX fidelity, dependency availability on each architecture, site enforcement of resource bounds, interactive password/MFA compatibility, each agent's headless and isolated-review modes, and end-to-end continuity. Settle those by the §17 tests before advertising support. Native Windows multiplexing remains unverified and outside the dependency chain. [R-08, R-10–R-12, R-17, R-20, R-23–R-33]

## 19. Executor's concerns

R-23 and R-24 require isolated sub-agents in Codex and Claude Code. R-10 also requires a headless launcher, awake computer and available user session. Test Claude Code and Codex and report missing capabilities at onboarding. R-08 requires a site-enforced upper bound on allocated core-hours. R-31 remains pending for a class until its connected pilot passes, even when a partial report is scientifically sound. [R-08, R-10–R-12, R-14–R-15, R-23–R-25, R-31]

## 20. Glossary

| Term | Meaning in this specification |
|---|---|
| Attempt / intent | One execution of a task / its durable identity committed before submission. |
| Cap / reservation | Approved maximum allocated core-hours / amount held for an unsettled job. |
| Conformer | A spatial arrangement of a species with the same molecular connectivity. |
| DFT / single point | Density functional theory / an energy calculation at a fixed geometry. |
| Gate / checkpoint | A coded evidence test / a point where the fresh reviewer must examine evidence. |
| Hash / ledger | Fingerprint of exact bytes / the project's authoritative job and decision database. |
| Minimum / TS / IRC | Stable stationary point / first-order saddle point / downhill path followed from the saddle. |
| Protocol / site profile | Reviewed scientific settings / validated connection, software and allocation settings. |
| Slurm / SSH | Cluster job scheduler / authenticated connection used for cluster operations. |
| ΔG / ΔG‡ | Free-energy change between stated references / activation free energy relative to the stated starting state. |

Terminology supports R-01–R-34.
