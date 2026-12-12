---
name: agentic-dft
description: Compute reaction energies and barriers for organic reactions with DFT (Gaussian 16 on a Slurm cluster), from a drawn reaction to a checked energy table, a diagram and a report. Use when the user asks for a computed barrier, reaction energy, transition state or reaction pathway, wants to continue such a project, or wants to set this workflow up on their cluster.
---

# Agentic DFT for organic chemistry

This skill is a pointer. The tool and its full instructions live in a checkout of the repository on the user's computer. Work from that checkout. Do not run the tool from the folder this skill was installed in, and do not copy the tool into it.

## 1. Find the checkout

Look for a folder that holds `install.cmd`, `dft.cmd`, `dft` and a `SKILL.md` whose name is `agentic-cluster-dft-skill`. Check the current folder and its parents first. If it is not there, ask the user where their checkout is.

If they have none, ask where to put it and for their go-ahead, then clone it there:

```text
git clone https://github.com/fanchengyi0430-lab/Agentic-DFT_OrganicChem
```

Choose a folder that is not a project folder and not this skill's folder.

## 2. Install once

Tell the user first that the installer downloads a pinned Python runtime and hash-checked packages, then run it from the checkout:

- Windows x64: `.\install.cmd`
- Apple silicon: `sh install.sh` (prepared, not yet run on a Mac)

Check the result with `.\dft.cmd --help` (Windows) or `./dft --help` (macOS). The checkout's `README.md` describes the options and what to do if the installer stops.

## 3. Hand over to the checkout

Read `SKILL.md` at the top of the checkout and follow it from there. It says which file to read for a new cluster, a new project and a project already under way. Run every `dft` command through the checkout's launcher. `docs/QUICKSTART.md` in the checkout is the short path for a new user.

## What holds from the first step

- Cluster details (host, login name, partition, modules) go only into the private settings folder, through `dft site onboard`. They never go into the checkout, a project folder or this skill's folder.
- Never ask for, type or store a password, passphrase or one-time code. The user signs in in their own terminal.
- Nothing is submitted to a cluster before the user has approved a plan and a core-hour cap.
- The method entries and thresholds are drafts that a computational chemist has not yet reviewed. Say so when you report a number.
