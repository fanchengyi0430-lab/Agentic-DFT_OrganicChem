# Setting up the lead and reviewer programs

**Draft, revision 2** (30 November 2026: Claude Code on Windows tested offline). Written by Claude. The Codex lists below were tested on one Windows computer, in real runs. The Claude Code lists were tested on the same computer in an offline rehearsal only. The macOS lists have not been run yet.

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

## Claude Code on Windows (tested offline 30 November 2026)

The native installer puts a real program at `%USERPROFILE%\.local\bin\claude.exe`. Installed with npm (`npm install -g @anthropic-ai/claude-code`), the program is `%APPDATA%\npm\node_modules\@anthropic-ai\claude-code\bin\claude.exe`; use that path, not the `claude.cmd` wrapper beside `npm`. Sign in once in your own terminal with `claude auth login`; `claude auth status` shows whether a headless run can work. Run headless with `-p` and the prompt as an argument. The lists below were tested with Claude Code 2.1.332; `--restricted` needs 2.1.248 or later.

Reviewer:

```json
["C:\\Users\\YOU\\AppData\\Roaming\\npm\\node_modules\\@anthropic-ai\\claude-code\\bin\\claude.exe",
 "-p", "{prompt}", "--model", "MODEL",
 "--restricted", "--strict-mcp-config", "--tools", "Read,Glob,Grep",
 "--permission-mode", "dontAsk"]
```

Lead:

```json
["C:\\Users\\YOU\\AppData\\Roaming\\npm\\node_modules\\@anthropic-ai\\claude-code\\bin\\claude.exe",
 "-p", "{prompt}", "--model", "MODEL",
 "--setting-sources", "", "--strict-mcp-config",
 "--tools", "Read,Glob,Grep,Edit,Write,Bash",
 "--permission-mode", "dontAsk",
 "--allowedTools", "Read", "Glob", "Grep", "Edit", "Write", "Bash(DFT_COMMAND *)",
 "--disallowedTools", "WebFetch", "WebSearch",
 "--output-format", "text"]
```

`DFT_COMMAND` is the exact text the wake prompt gives for running `dft`: the quoted path of the checkout's Python, a space, and the quoted path of its `dft` file. Claude Code compares the rule with the command text the agent writes, so a wrong character here refuses every command.

- `--restricted` removes command-running and web tools from the reviewer and keeps its file reading inside the working folder, which is the packet.
- `--setting-sources ""` and `--strict-mcp-config` keep the lead from loading the user's own Claude Code settings, project instructions and connected tools, so a project inside a research workspace is not handed instructions written for something else.
- `--permission-mode dontAsk` refuses whatever the lists do not allow, without waiting for an answer nobody is there to give.
- Keep the output as text. With `--output-format json` the first line of the answer is not `READY` and `dft agent check --try` fails.
- The lead needs `Write` as well as `Edit`: it writes the reason files that its decisions cite.
- **On Windows nothing but the lead's instructions keeps its writes inside the project.** Claude Code has no operating-system sandbox there, and `Write` and `Edit` are allowed by name, not by folder. In the test the lead wrote three files, all in the project's `notes` folder.
- In the test the lead began every wake-up with one compound command (a `cd`, a shell function and a `dft` call in one line). The allow rule refused it each time and the lead went on with plain `dft` commands, which were all allowed. Nothing else was refused.

The test: both `dft agent check --try` runs answered READY. On a simulated project that replays the logs of the transition-state example, the reviewer answered AGREE on the plan, and the watcher's ticks, the woken lead and the reviewer went from six submitted jobs to a reviewed report in 14 minutes with nobody acting (9 wake-ups; the held transition-state search repeated by the lead; transition state, reaction path and energy table all AGREE; the same barrier and reaction free energy as with Codex). One model filled both roles. Not tested: a real project, the watcher started by the operating system's scheduler, macOS.

## Claude Code on macOS (not run yet)

The native installer puts the program at `~/.local/bin/claude`. The arguments are the same as on Windows.

## Before a real project depends on it

1. `dft agent check --try` for both roles.
2. Set `AGENTDFT_NOTICE=off` in the environment that runs the simulated ticks. On a replayed project with queued events, run `dft watch tick --project P --wake` and check what the lead recorded and requested (`dft status`, the `reviews/wake-*.log` file) and whether it acknowledged.
3. If the watcher will run from the operating system's scheduler, register it for the simulated project first with `dft watch install --no-notice` and confirm in `watch/tick.log` that it ticks every minute.
