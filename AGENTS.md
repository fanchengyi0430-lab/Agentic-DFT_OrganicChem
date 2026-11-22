# Project instructions

**Draft, revision 1.**

Start with `SKILL.md`. It says which role file to read: `agents/lead.md` to run a project, `agents/resume.md` to return to one, `agents/reviewer.md` when another agent started you as a reviewer.

When working on this repository's own code, not on a user's project:

- Rule files, protocols and the recovery table under `references/` hold scientific limits. Do not change a value there to make a test or a calculation pass.
- Keep private site details and calculation projects out of the repository. A user's project lives in its own folder outside this checkout.
- Only the controller admits work to a cluster, and the cluster-side helper accepts only its five operations. Do not add a path that runs arbitrary remote commands.
- Run the offline suite before finishing: `python -B -m unittest discover -s tests -t .`
