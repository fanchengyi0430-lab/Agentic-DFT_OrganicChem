# Quick start

This page takes a new user from nothing to a first checked calculation. It is the short path; each step links to the page with the details.

**Where things stand.** The tool has been tested on Windows with one university Slurm cluster. Every method entry has the status `pilot`: the protocol and the thresholds were written by an AI agent and a computational chemist has not yet reviewed them ([method review packet](METHOD-REVIEW.md)). The entries are meant for the examples in this repository. Treat a number computed for any other reaction as unreviewed.

## What you need

- A Windows x64 computer. Apple silicon is prepared and has not been run yet.
- Git, and one AI coding agent: Claude Code or Codex.
- An account on a Slurm cluster where Gaussian 16 is installed and licensed for you.

## 1. Get the tool

**With Claude Code.** Add the plugin, then ask Claude to set up Agentic DFT. The plugin's skill finds or clones the checkout, runs the installer with your go-ahead and continues from the checkout's instructions.

```text
claude plugin marketplace add fanchengyi0430-lab/Agentic-DFT_OrganicChem
claude plugin install agentic-dft@agentic-dft
```

**With Codex, or by hand.** Clone the repository, then run the installer from the checkout in PowerShell:

```text
git clone https://github.com/fanchengyi0430-lab/Agentic-DFT_OrganicChem
cd Agentic-DFT_OrganicChem
.\install.cmd
```

Start your agent in the checkout. `AGENTS.md` and `CLAUDE.md` send it to `SKILL.md`, which says what to read next. To let Codex find the skill from any folder, copy `plugins/agentic-dft/skills/agentic-dft` to `.agents/skills/agentic-dft` in your home folder.

The installer downloads a pinned Python runtime and hash-checked packages and builds `.venv` in the checkout. The [README](../README.md#install-on-windows-x64-or-apple-silicon) has its options, including an offline install.

## 2. Try it without a cluster

The [ethylene rehearsal](../README.md#try-the-ethylene-calculation) runs on your computer in a few minutes with a simulated cluster. It shows how a calculation becomes a checked energy in a report.

## 3. Describe your cluster, once

Copy [`profiles/site.template.toml`](../profiles/site.template.toml) to a place outside the checkout and replace every placeholder. No host name, login name or key belongs in the checkout or in a project. The table says where each value usually comes from. Commands in the table are ones you run yourself after signing in to the cluster.

| Fields | What to enter | Where to find it |
|---|---|---|
| `id` | a short name of your choice for this cluster | yours to pick |
| `host`, `port`, `user` | the login node's address and port, and your login name | the cluster's user guide |
| `host_key`, `fingerprint` | the login node's public host key and its SHA256 fingerprint | the cluster's user guide or its administrators. Confirm the fingerprint through such a trusted channel, not only from your first connection |
| `login_mode` | `session` if you type a password or a one-time code; `direct` if a key or an SSH agent already signs you in | how you sign in today |
| `scheduler` | `slurm` | fixed |
| `partition`, `account`, `constraint`, `nodes` | where your jobs may run; delete the optional ones you do not need | `sinfo -s`, the user guide, your group's allocation |
| `module`, `root_variable`, `root_value`, `profile`, `executable` | the Gaussian module, the variable it sets and its value, the profile script and the program | `module avail`, then `module show` for the Gaussian module |
| `revision` | Gaussian's revision, for example `C.01` | the first lines of any Gaussian output from that cluster |
| `scratch`, `scratch_policy`, `remote_root` | where jobs write temporary files, and a private folder for this tool on persistent storage | the user guide's storage page |
| `cores_max`, `memory_gb_max`, `minutes_max`, `cores_per_unit`, `round_seconds`, `overtime_seconds`, `bounded_charges` | the limits of one job and how the site charges for it | the site's policy; set `bounded_charges = true` only when these values bound every charge |
| `pilot_status` | `"pending"` | fixed until the ethylene pilot has passed |

Then save the profile, sign in and check the site. The [live pilot runbook](LIVE-PILOT.md) explains each field exactly and walks through these commands and the first real job, a two-step ethylene calculation under a cap of four core-hours.

```text
.\dft.cmd site onboard --site SITE --file PROFILE
.\dft.cmd session open --site SITE
.\dft.cmd cluster preflight --site SITE
```

You sign in yourself in your own terminal. The tool never sees a password or a one-time code.

## 4. Set up the two agents

The tool starts a lead agent when jobs end and a reviewer agent at the checkpoints. Set each up once with `.\dft.cmd agent configure`; the [agent guide](../agents/launchers.md) has the argument files for Codex and Claude Code.

## 5. Run an example on your cluster

Start with one of the examples in [`examples/`](../examples), for instance the Claisen rearrangement in `examples/ts-pilot`. Ask your agent to read `SKILL.md` and run that example on your site. You read the plan and the cost estimate, approve them once with a core-hour cap, and sign in. The watcher and the lead then run the jobs, the reviewer checks them at the checkpoints, and you get an energy table, a diagram and a report. You hear from the agent again only if the cap, the chemical question, cluster access or a stopped branch needs you.

The [release test](RELEASE-TEST.md) lists every step of such a run in order.

## For Cornell researchers

This tool was developed and tested on a Slurm cluster at Cornell, with Gaussian 16 as licensed there. The cluster's address and settings are not in this repository. If you have an account on the same cluster and Gaussian 16 is licensed for your group there, ask the author for the filled site profile. It holds the cluster's facts and leaves three things to you: your login name, your password, which you only ever type at sign-in, and your lab group's own partition, with its job limits. Then confirm the host fingerprint with the cluster's administrators, save the profile with `dft site onboard` as in step 3, and run the ethylene pilot first. On another Cornell cluster, fill the site template from that cluster's user guide as in step 3.
