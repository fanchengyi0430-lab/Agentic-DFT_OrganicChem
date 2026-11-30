# Setting up the lead and reviewer programs

**Draft, revision 1.** Written by Claude. The Codex lists below were tested on one Windows computer; the Claude Code and macOS lists have not been run yet.

The tool starts two kinds of agent by itself: the **lead**, which the watcher wakes when jobs end, and the **reviewer**, which checks the work at the reviewer checkpoints. Each is a program on this computer that the user sets up once:

```text
dft agent configure --role lead --argv-file LEAD.json
dft agent configure --role reviewer --argv-file REVIEWER.json
dft agent show
dft agent check --role lead --try
dft agent check --role reviewer --try
```

The settings are kept in the private settings folder (`%USERPROFILE%\.agentdft` on Windows, `~/Library/Application Support/agentdft` on macOS). `check --try` starts the program once in an empty temporary folder with a one-word question and passes only if it answers READY.

## The argument file

A JSON list: the program as an absolute path, then its arguments, with exactly one argument that is the whole text `{prompt}`. The tool puts its instructions there. Rules the tool enforces:

- The program must run by itself. A Windows `.cmd` or `.bat` wrapper, or a shell or script host (`cmd.exe`, `powershell.exe`, `bash`, `wsl.exe` and the like), is refused, because Windows would pass the prompt through a shell.
- No other argument may contain braces.

The lead runs with the project folder as its working directory, the reviewer with the review packet folder. Neither needs network access to the cluster: a woken lead only records requests, and the watcher, which runs as the user, submits the jobs and starts the reviewer.

## Codex on Windows (tested 23 November 2026)

The `codex` command installed by npm is a `.cmd` wrapper, so the list starts with Node.js and the Codex script. Replace the two paths with the ones on your computer (`where node`; the script is under `%APPDATA%\npm\node_modules\@openai\codex\bin\codex.js`).

Lead:

```json
["C:\\Program Files\\nodejs\\node.exe",
 "C:\\Users\\YOU\\AppData\\Roaming\\npm\\node_modules\\@openai\\codex\\bin\\codex.js",
 "exec", "--sandbox", "workspace-write", "-m", "MODEL",
 "-c", "model_reasoning_effort=\"high\"", "-c", "project_doc_max_bytes=0",
 "--skip-git-repo-check", "{prompt}"]
```

Reviewer: the same with `"read-only"` in place of `"workspace-write"`.

- `workspace-write` lets the lead write in its project folder only; `read-only` keeps the reviewer from changing anything. Codex runs the agent's commands under separate sandbox accounts, so neither can read the private settings, open the cluster sign-in, or reach the internet; the tool is built for that.
- `project_doc_max_bytes=0` stops Codex from loading an `AGENTS.md` file from the folders above the project. Without it, a project inside a folder that holds such a file (a research workspace, for example) would hand the agent instructions written for something else, at a cost in tokens.
- High reasoning effort was used in the tests: a woken lead finished in about two minutes with about 45 000 tokens, and a reviewer in under a minute and a half.

## Codex on macOS (not run yet)

Installed with npm or Homebrew, `codex` is a script that runs by itself, so the list can start with its absolute path (`which codex`), followed by the same arguments as on Windows.

## Claude Code (not run yet)

The native installer puts a real program at `%USERPROFILE%\.local\bin\claude.exe` on Windows and `~/.local/bin/claude` on macOS. Installed with npm on Windows (`npm install -g @anthropic-ai/claude-code`), the program is `%APPDATA%\npm\node_modules\@anthropic-ai\claude-code\bin\claude.exe`; use that path, not the `claude.cmd` wrapper beside `npm`. Sign in once by running `claude` and then `/login` before a headless run can work. Run headless with `-p` and the prompt as an argument. On Windows, Claude Code runs commands without an operating-system sandbox, so its permission flags are what limit it. A starting point, to be tested with `dft agent check --try` and a simulated wake-up before any real project:

Reviewer: `["…/claude.exe", "-p", "{prompt}", "--restricted", "--tools", "Read,Glob,Grep", "--permission-mode", "dontAsk"]`. `--restricted` (Claude Code 2.1.248 or later) removes command-running and web tools and keeps file reading inside the working folder, which is the packet.

Lead: `["…/claude.exe", "-p", "{prompt}", "--permission-mode", "dontAsk", "--allowedTools", "Read", "Glob", "Grep", "Edit", "Bash(DFT_COMMAND *)", "--disallowedTools", "WebFetch", "WebSearch"]`, where `DFT_COMMAND` is the exact text the wake prompt gives for running `dft`. Claude Code matches the rule against the command text it writes, so check in a simulated wake-up that the lead's `dft` commands are allowed and that nothing else is.

## Before a real project depends on it

1. `dft agent check --try` for both roles.
2. A simulated wake-up: a replayed project with queued events, one `dft watch tick --project P --wake`, and a look at what the lead recorded and requested (`dft status`, the `reviews/wake-*.log` file) and whether it acknowledged.
3. If the watcher will run from the operating system's scheduler, register it for the simulated project first and confirm in `watch/tick.log` that it ticks every minute.
