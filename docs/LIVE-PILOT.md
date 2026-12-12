# First ethylene pilot on a Slurm site

The [quick start](QUICKSTART.md) gives an overview and a table showing where to find each site profile value.

Run these commands from the checkout with the local Python 3.11+ interpreter. Substitute your own values for SITE, PROFILE, PROJECT, CONFIRMATION and the attempt IDs. Keep the project and the supplied TOML outside the checkout. The launcher emits one JSON result per command. Read its state and gate disposition before advancing.

## 1. User supplies the policy and verifies the host

Obtain the SSH host public key (type and base64) and independently confirm its SHA256 fingerprint through a trusted site channel. The client pins exactly this key. An unknown or changed key stops login. Resolve a mismatch with the site administrator before onboarding again.

Copy `profiles/site.template.toml` to PROFILE outside the checkout. Fill in the site alias, host, port, login name, public host key, fingerprint, Gaussian revision and pilot status (initially `"pending"`). Set `scheduler = "slurm"` and select `login_mode = "session"` for interactive login or `"direct"` for an already usable user-managed key or SSH agent. Direct mode uses the native client's default identities and the agent. The client bypasses SSH configuration files. Supply no private key material or authentication responses.

- Supply the partition. Omit `account` when the site requires none. An optional `constraint` is a feature expression such as a single feature or a conjunction. An optional TOML array `nodes` lists eligible node names in preference order. The one-node pilot requests and verifies the first. Delete unused optional fields.
- Supply the Gaussian module, the site-specified `root_variable`, its absolute `root_value`, the absolute initialization `profile` and absolute `executable`. Supply a dedicated private absolute `remote_root` with an existing parent on persistent storage. The helper creates the final directory if needed. Use physical paths without symlinks for the remote root.
- Choose `scratch_policy = "fixed"` and a writable absolute scratch parent, or `"node_temp"` with a writable absolute fallback in `scratch`. The latter tries the job's Slurm temporary area, then TMPDIR, then the fallback. Each job creates its own directory.
- Obtain the maximum cores, memory in GiB, wall minutes, billable cores per allocation unit, elapsed rounding increment in seconds and allowed overtime in seconds from the site. Use native TOML integers and `bounded_charges = true` only after verifying that these values bound all charges with requeue disabled. Stop if the site cannot give a bound. The two proposed jobs each request one task on one node, four cores, 6 GiB and 10 minutes. Gaussian is limited to 4 GB.
- The default notice threshold is 2,000,000,000 bytes. Optional `large_file_bytes` in PROFILE sets a different default for new projects. The OS SSH client is the default executable.

The owner-only settings folder defaults to `%USERPROFILE%\.agentdft` on Windows and `~/Library/Application Support/agentdft` on macOS. Both terminals must use the same `DFT_SETTINGS_DIR` if you choose an override. When only the old Windows profile is found, the message gives its path. Use that file as PROFILE below.

Save the verified profile and check that the result names your site.

```text
python dft site onboard --site SITE --file PROFILE
```

## 2. Sign in and check the site

In session mode, open a fresh session in your own terminal and leave it open after the password prompt.

```text
python dft session open --site SITE
```

Respond only to the native SSH prompt. Run the remaining commands in another terminal. In direct mode, use your existing key authentication.

Run preflight and expect confirmation that the scheduler, private storage and Gaussian environment are available.

```text
python dft cluster preflight --site SITE
```

If access fails, inspect the reported check and restore access. After changing the connection or allocation profile, end the old session in its terminal and sign in again.

## 3. Review the plan and approve the cap

Create a new revision 1 project and read the confirmation text it prints.

```text
python dft project init --site SITE --project PROJECT
```

Review `PROJECT/plan/plan.json`, the starting geometry, both checks and the four-core-hour cap. Each job requests four cores for ten minutes. The two reservations total 4,800 core-seconds before site rounding and overtime, leaving 9,600 core-seconds of headroom. Initialization checks the combined site-adjusted reservations. Admission checks every retry against the remaining cap.

The default archives the log and checkpoint. Use `--no-archive-raw` at initialization to keep the checkpoint at the site with its fingerprint recorded locally. Use `--large-file-bytes N` to change the notice threshold for this project. At that threshold the controller records the notice and continues collection.

Write the exact `required_confirmation` yourself in a UTF-8 file named CONFIRMATION. It binds the project, cap and plan fingerprint.

Record your approval and expect confirmation of the four-core-hour cap.

```text
python dft plan approve --project PROJECT --user-confirmation-file CONFIRMATION --cap-core-hours 4
```

## 4. Run the minimum and read both verdicts

Check that the minimum is ready and review its input and batch script. Submit it and save its returned attempt ID as MINIMUM_ID.

```text
python dft next --project PROJECT
python dft job show --project PROJECT --job minimum
python dft cluster submit --project PROJECT --job minimum
```

Check the same attempt until it reaches a terminal scheduler state.

```text
python dft cluster status --project PROJECT --attempt MINIMUM_ID
```

Collect the output and read the scientific minimum verdict and the site comparison.

```text
python dft cluster collect --project PROJECT --attempt MINIMUM_ID
```

Open the two files in `PROJECT/gates` for the checks and their evidence. The scientific gate qualifies the geometry. The comparison checks the energy, all corresponding atom-pair distances and sorted frequencies. The site earns passed status when the minimum passes and the comparison passes or the lead records an explained difference.

Check the charge and the outstanding reservation before considering a retry.

```text
python dft budget --project PROJECT
```

## 5. Record a decision if needed

Inspect the verdict, log or inventory, and scheduler accounting. Have the lead write the reason in a UTF-8 text file REASON. Use the verdict name `minimum`, `single_point` or `comparison`. A scientific RETRY identifies its recovery code. When every reason on a pilot HOLD is a scheduler code, record a retry without a recovery file to resubmit the same input after settlement. Inspect the last 20 to 30 optimization steps where available before spending a retry.

Record the lead's retry decision on the failed minimum and keep the returned decision ID.

```text
python dft decide --project PROJECT --attempt MINIMUM_ID --verdict minimum --kind retry --reason-file REASON
```

For a recipe needing a geometry selection or changed resources, add `--recovery-file FILE` to the decision. FILE is a JSON object with the recipe and its parameters. Preview the next attempt before submitting the same job again. Use its new ID for status and collection.

```text
python dft cluster submit --project PROJECT --job minimum
```

The controller admits up to three attempts per task, including the first, under the original approval and cap. A reservation stays outstanding while accounting is missing.

For a comparison HOLD with an identified cause, record the cause and expect the status “explained difference”.

```text
python dft decide --project PROJECT --attempt MINIMUM_ID --verdict comparison --kind explained-difference --reason-file REASON
```

To end a held branch, record its closure against the affected attempt and verdict.

```text
python dft decide --project PROJECT --attempt ID --verdict VERDICT --kind close --reason-file REASON
```

## 6. Run the single point and read the report

Once the scientific minimum passes, submit the single point and save its attempt ID.

```text
python dft status --project PROJECT
python dft job show --project PROJECT --job single_point
python dft cluster submit --project PROJECT --job single_point
```

Collect the single point using its own ID and repeat until its verdict appears.

```text
python dft cluster collect --project PROJECT --attempt SINGLE_POINT_ID
```

Write the report and open `PROJECT/results/report.md` to see both minimum verdicts and the lead's decisions.

```text
python dft report --project PROJECT
```

A qualified single point supplies a first observation for the energy table. The table awaits independent review.

## Recovery and sign-out

Reconcile an uncertain submission by its original identity and check the returned state before doing anything else.

```text
python dft resume --project PROJECT
```

Keep the original reservation while scheduler evidence is ambiguous. On ACCESS_REQUIRED restore access and resume the same project. A restarted session can continue a partial transfer.

To request cancellation, give the known attempt ID and expect a scheduler update.

```text
python dft cluster cancel --project PROJECT --attempt ID --reason "operator request"
```

Check whether the local sign-in session is connected.

```text
python dft session status --site SITE
```

After collection and settlement, close the session and expect it to show as disconnected.

```text
python dft session close --site SITE
```

## What the first live run established

Working on one real Slurm site: the Windows `ssh` client prompts for the password when started by `dft session open`; the pinned host key is accepted; the login node runs the helper under Python 3.9.21; preflight; submission with recorded identity; the job script's guards on the compute node; Gaussian 16 C.01 start-up; per-job scratch creation and removal; the completion marker; accounting as allocated cores × elapsed seconds (4 cores × 9 s); collection of log, checkpoint and scheduler files; parsing a complete new Gaussian log; the minimum gate; settlement; refusal to advance past a HOLD.

Not yet exercised on a real site: the single-point job, the report from real data, the large-file notice, a session left idle for long, key-based login, macOS.

Job 1 failed in Gaussian's input reader because zero coordinates were written as `0`. Job 2 completed normally and is a valid minimum, held only by the frequency comparison with the revision 0 reference (largest difference 0.83 cm⁻¹ against 0.5 cm⁻¹).

## When a question is open

`dft status --project PROJECT` names the waiting jobs and the question number. Read the findings, affected jobs, costs and choices with `dft escalation show --project PROJECT --id N`. Write the line for your choice in a file and record it with `dft escalation answer --project PROJECT --id N --user-confirmation-file FILE`. A cap raise accepts a whole number at or above the minimum shown. Closing a branch leaves its dependent steps unresolved. For a sign-in interruption, restore access as usual. The watcher detects its return. Other branches of a cap or chemistry question can keep running while you decide.
