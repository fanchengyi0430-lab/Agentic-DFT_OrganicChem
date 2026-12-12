# Agentic DFT plugin

This folder is a small plugin for Claude Code. It holds one skill, `agentic-dft`, and nothing of the tool itself.

The skill tells the agent how to find a checkout of [Agentic DFT for Organic Chemistry](https://github.com/fanchengyi0430-lab/Agentic-DFT_OrganicChem) on your computer, or how to clone and install one with your go-ahead, and then hands the agent to the instructions in that checkout. The tool always runs from the checkout, where the installer builds its Python environment. Your cluster details stay in a private settings folder outside both.

Install it in Claude Code:

```text
claude plugin marketplace add fanchengyi0430-lab/Agentic-DFT_OrganicChem
claude plugin install agentic-dft@agentic-dft
```

For Codex, copy the folder `skills/agentic-dft` to `.agents/skills/agentic-dft` in your home folder. The [quick start](../../docs/QUICKSTART.md) has the full steps.

No version number is set, so Claude Code follows the repository's commits.
