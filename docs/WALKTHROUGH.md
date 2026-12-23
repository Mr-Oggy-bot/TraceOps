# Show the investigation

Start with [the demo](DEMO.md) already running and sign in off camera. These timings are presentation cues. Allow the live worker to finish.

## 60 seconds

| Time | Action and narration |
| --- | --- |
| 0–10 s | Select midnight checkout. “A release landed two minutes before the incident. How much does that tell us?” |
| 10–25 s | Click **Investigate**. Expand **Tool trace**. “These are the data sources the worker actually checked.” |
| 25–40 s | Open a quote and its metadata. “Here is the record. We have both errors and successes. The release is a lead.” |
| 40–55 s | Choose 01:00 and investigate. “Same service. This time the log window is empty. A deployment alone gets us zero supported observations.” |
| 55–60 s | Point at **INCONCLUSIVE**. “What additional signal would change your mind?” |

## Three minutes

| Time | Action and explanation |
| --- | --- |
| 0:00–0:25 | Show the two terminal lines, keeping secrets off screen. Explain that the demo submits two incidents, two deployments, twelve logs and a runbook. Only one incident has logs. |
| 0:25–0:55 | Start the first investigation. Describe the job accepted by FastAPI, persisted in PostgreSQL and claimed by a worker. The adapter is deterministic and offline. |
| 0:55–1:20 | Expand the trace. Compare six checkout logs and six payment logs with the two payment quotations. Check deployment timing and runbook retrieval. The embedding index is derived. Check the pinned dataset and corpus in **All evidence and versions**. |
| 1:20–1:55 | Open each observation. Read the exact excerpt and release. Show the stored source ID and digest, then the mixed-severity warning. Ask whether a successful request rules out a partial regression. |
| 1:55–2:20 | Download Markdown. Locate the observation's evidence ID, then the hypothesis support field. Explain why a valid reference is weaker than causal evidence. |
| 2:20–2:50 | Run the second investigation. Check deployment evidence and zero supported observations. Ask what telemetry would separate missing coverage from a genuinely healthy service. |
| 2:50–3:00 | Sign out. Explain that human claim review and diagnostic validation remain open. Invite a reproducible counterexample using synthetic data. |
