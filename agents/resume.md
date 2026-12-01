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

## If the watcher started you

The watcher starts you without a chat window when jobs end, with a prompt that names the project, an event packet, the event IDs and a claim token. Nobody is watching. Do the steps above, handle what the events need within the lead's authority, and finish with `dft watch ack --project PROJECT --token TOKEN --event ID … --handoff TEXT`: what you found, what you recorded and what the next session must do first. Until you acknowledge, the watcher starts no second lead for this project; if you never acknowledge, the events are delivered again after the lease ends. New events that arrive while you work are claimed by `dft resume`, which names a new event packet; acknowledge those too, with the event IDs and the claim token written in that packet.

In that run you never reach the cluster: the watcher, which runs as the user, does it. `dft resume` then reads only the project folder and tells you when the watcher last checked. `dft cluster submit` records a request that the watcher carries out within about a minute, and `dft review run` records a request for the reviewer the user configured, which the watcher starts. `dft status` lists the requests and their state. A refused request and a reviewer's answer come back to you as events, like a finished job.

When a question event wakes you, read it with `dft escalation show` and check that every unaffected branch can still run. While the question is open, leave the answer to the user. An answer event carries the user's recorded line. Apply the choice, requesting the calculation again if the user raised the cap. An `idle` event lists ready and waiting jobs. Request the next calculation, close the step or open a question before acknowledging it.

## Then carry on as the lead

Read `agents/lead.md` and continue from the first job that needs a decision.
