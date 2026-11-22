# Returning to a project

**Draft, revision 1.** Written by Claude and distilled from the workflow that ran two earlier in-house projects. Awaiting review by a computational chemist.

You are picking up a project that you, or another session, left running. You remember none of it. The project folder does.

## First, find out what happened

1. `dft resume`: reconciles submissions whose outcome was uncertain, collects what finished, settles costs, and lists the events waiting for you.
2. `dft status`: every job and its state.
3. `dft budget`: what is spent, what is reserved, what is left under the cap.
4. `dft next`: what is ready to run.

Then read the recorded decisions and the check files for anything that finished while nobody was watching. Do this before submitting anything.

## Rules for a return

- Never submit a job again to find out whether it was submitted. An uncertain submission is reconciled by its recorded identity, and its reservation stays until the scheduler's accounting settles it.
- A job that vanished from the queue is not a finished job. Wait for its terminal state and its accounting.
- A job collected while you were away has been checked by the tool, not reviewed by you. Read every HOLD, RETRY and ERROR, and every PASS at a checkpoint, as if it had just arrived.
- If the sign-in session is gone, the user has to open it again. Tell them so; do not look for another way in.
- If a monitor or watcher was running before, check whether it still is before starting another.

## Then carry on as the lead

Read `agents/lead.md` and continue from the first job that needs a decision.
