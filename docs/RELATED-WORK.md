# Related work

This page places the project beside other tools that automate quantum-chemistry calculations, and says what each one is, under which licence it is released, and how this project differs. Every entry was read on 11 December 2026 from the project's own paper, preprint, documentation or repository, which is linked. None of the tools was run for this page. Preprints are marked; they have not been peer reviewed.

No code from any tool on this page is part of this repository. GoodVibes and cclib can be installed as optional packages for a [cross-check](CROSS-CHECK.md) of the energies; they are called, not copied. [Third-party notices](../THIRD-PARTY-NOTICES.md) lists what the repository does use and the licence rule for adding anything.

## Agents that run quantum-chemistry calculations

| Tool | What it does, as its authors describe it | Programs | Checks before a transition state is accepted | Where jobs run | Licence | Source |
|---|---|---|---|---|---|---|
| CoRAgent | A language model proposes and revises mechanistic hypotheses, calls calculations through modular skills and keeps validated results in a structured research memory | Gaussian 16 (M06-2X/6-31G(d,p) in the paper), GFN2-xTB and CREST for screening | One imaginary frequency on the intended bond change; connection by IRC, by local quadratic approximation or by optimisations displaced both ways along the imaginary mode; wavefunction stability and ⟨S²⟩ | "Local or remote" resources through a job manager | Apache-2.0 | Preprint: [arXiv 2612.01886](https://arxiv.org/abs/2612.01886); [repository](https://github.com/iawnix/coragent) |
| ATLAS | An agent searches for transition states where scripted searches fail, guided by skill files | VASP, ORCA, xTB, Gaussian, and machine-learned potentials through ASE | Exactly one significant imaginary frequency whose motion matches the step; IRC in both directions, with the bonded atom pairs of the relaxed ends compared with the intended states | Slurm, with a compute budget checked before each submission | GPL-3.0-only | Preprint: [arXiv 2605.14154](https://arxiv.org/abs/2605.14154); [repository](https://github.com/varun-madhavan/ATLAS) |
| Aitomia | A planner routes natural-language requests to task agents built on MLatom; transition-state search and IRC are among the listed tasks | MLatom with PySCF, xTB and Gaussian | Not described in its README | Local | Apache-2.0 | [J. Chem. Theory Comput. 2026, 22, 6557](https://doi.org/10.1021/acs.jctc.6c00591); [repository](https://github.com/dralgroup/aitomia) |
| ChemGraph | Agents turn natural-language requests into optimisations, frequencies and thermochemistry on ASE calculators | NWChem, ORCA, TBLite, MACE and others through ASE | Its documentation does not describe transition-state searches or IRC | Local, Parsl, Globus Compute | Apache-2.0 | [Commun. Chem. 2026, 9, 33](https://doi.org/10.1038/s42004-025-01776-9); [repository](https://github.com/argonne-lcf/ChemGraph) |
| El Agente Quntur | A multi-agent research collaborator for quantum chemistry | ORCA | Not stated in the abstract | Not stated | No code release found | Preprint: [arXiv 2602.04850](https://arxiv.org/abs/2602.04850) |
| Cloudra | Several agents build a graph of species and elementary steps | Not stated in the abstract | Frequency and IRC calculations confirm stationary points and the species they connect | Not stated | No code release found | Preprint: [arXiv 2611.02909](https://arxiv.org/abs/2611.02909) |
| Agentic Construction of Aqueous Transition States | Agents build transition-state geometries in water for formose reactions | Not stated in the abstract | An independent first-principles reaction-path verifier | An isolated sandbox | No code release found | Preprint: [arXiv 2611.38099](https://arxiv.org/abs/2611.38099) |

## Skill libraries for coding agents

| Library | Content | Licence | Source |
|---|---|---|---|
| AtomisticSkills | More than a hundred skills for atomistic simulation, mostly materials and machine-learned potentials, with a separate benchmark of graded tasks | MIT | Preprint: [arXiv 2605.24002](https://arxiv.org/abs/2605.24002); [repository](https://github.com/learningmatter-mit/AtomisticSkills) |
| Computational chemistry agent skills (Zeng group) | 35 skills, including building Gaussian input files, running Gaussian jobs and submitting through Slurm; none for transition states or IRC | LGPL-3.0 | [J. Chem. Theory Comput. 2026, 22, 5919](https://doi.org/10.1021/acs.jctc.6c00622); [repository](https://github.com/jinzhezenggroup/computational-chemistry-agent-skills) |
| Scientific Agent Skills (K-Dense) | A large general library of skills for science across many fields | MIT | [repository](https://github.com/K-Dense-AI/scientific-agent-skills) |
| Organic chemistry toolchain for Claude Code and Codex | RDKit-based structure checks, a review workbench and mechanism figures; no DFT | MIT, with a bundled GPLv3 component | [repository](https://github.com/LaoZhong-Mihari/codex-organic-chem) |

**AtomisticSkills and K-Dense's Scientific Agent Skills**

The plugin layout here follows their conventions: a marketplace file in `.claude-plugin` at the repository root, as in AtomisticSkills, and a skill folder with its own `SKILL.md` that other agents can copy, as in both. Nothing is copied from either project.

## Automation without a language model

| Tool | Content | Licence | Source |
|---|---|---|---|
| autodE | Reaction energy profiles from SMILES: conformers, transition-state location and thermochemistry, wrapping ORCA, Gaussian, NWChem, Q-Chem, xTB and MOPAC installed on the same computer | MIT | [Angew. Chem. Int. Ed. 2021, 60, 4266](https://doi.org/10.1002/anie.202011941); [repository](https://github.com/duartegroup/autodE) |
| AQME | Conformer generation, input preparation, and a module that sorts finished calculations and writes corrected inputs for those with errors, extra imaginary frequencies, duplicates or spin contamination. Three of its checks are now used here: the duplicate test for shapes of one species, the comparison of the level of theory across a table, and its bonded definition as a second connectivity test for minima (see [the method review packet](METHOD-REVIEW.md)). | MIT | [WIREs Comput. Mol. Sci. 2023, 13, e1663](https://doi.org/10.1002/wcms.1663); [repository](https://github.com/TheAlegreGroup/aqme) |
| GoodVibes | Thermochemistry from frequency calculations, with quasi-harmonic, concentration and symmetry corrections | MIT | [F1000Research 2020, 9, 291](https://doi.org/10.12688/f1000research.22758.1); [repository](https://github.com/patonlab/GoodVibes) |
| pyQRC | Displaces a structure along a normal mode and writes the input for the next optimisation. Its method and default amplitude are used here for the fallback after a reaction path stops early twice (`displaced_ends`). | MIT | [repository](https://github.com/patonlab/pyQRC) |
| cclib | Reads the output files of many quantum-chemistry programs into one format | BSD-3-Clause | [J. Comput. Chem. 2008, 29, 839](https://doi.org/10.1002/jcc.20823); [repository](https://github.com/cclib/cclib) |
| ARC | Automated rate calculations with troubleshooting of failed jobs | MIT | [repository](https://github.com/ReactionMechanismGenerator/ARC) |

## How this project differs

This project is narrower than most entries above and stricter about who decides what.

- **One approval, one budget.** The user approves a written plan once, with a hard cap in core-hours. Every submission reserves its full allocation under that cap first.
- **Coded checks with written rules.** A job counts only when a check tool passes it against a rule file kept in [references/gates](../references/gates). A normal end of the program is not acceptance.
- **An independent reviewer.** At the checkpoints the plan names, a second agent with no memory of the run reads a packet of evidence and answers AGREE, DISAGREE or CANNOT TELL. Jobs behind a checkpoint are released only by AGREE.
- **Unattended from a personal computer.** A watcher on the user's own computer reaches a Slurm cluster over SSH, collects results, wakes the lead agent and submits what the lead requests.
- **Unresolved is a result.** A step that cannot be verified is reported without a barrier, with the reason.

What other tools do that this one does not:

- CoRAgent generates and revises mechanistic hypotheses. Here the user supplies the reaction and the transition-state idea, and the agent labels anything it proposes as its own hypothesis.
- autodE and CoRAgent build transition-state guesses automatically, with semiempirical screening. Here the lead builds a frozen-distance guess from the user's guidance.
- ATLAS reports success rates over hundreds of reactions. This project has five worked examples, each run on one cluster.
- Several tools drive more than one program, use solvent models or machine-learned potentials. This project runs Gaussian 16 in the gas phase with three protocol entries that await review by a computational chemist.

## Licences at a glance

| Licence | Tools on this page |
|---|---|
| MIT | AtomisticSkills, Scientific Agent Skills, autodE, AQME, GoodVibes, pyQRC, ARC |
| BSD-3-Clause | cclib |
| Apache-2.0 | CoRAgent, Aitomia, ChemGraph |
| LGPL-3.0 | Computational chemistry agent skills |
| GPL-3.0-only | ATLAS |

Licences were read from each repository's licence file or from GitHub's licence field on 11 December 2026. Check the repository before relying on one.
