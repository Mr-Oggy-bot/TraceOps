# Reproduce a local evaluation

Use a fresh checkout, Python 3.12 on PATH and Docker Compose v2 with a running Linux engine. The first demo build downloads the pinned packages, base images and CPU embedding model. No host package installation is needed. Choose unused subnets and a loopback port as described in [the demo guide](DEMO.md). Keep this checkout and its volumes together. Use one project at a time.

From the repository root on Windows run

```powershell
python scripts/community.py demo
python scripts/community.py evaluate
```

On Linux or integrated Ubuntu WSL2 run

```sh
python3 scripts/community.py demo
python3 scripts/community.py evaluate
```

The second command requires the running demo. Leave the UI idle. Expect progress through 12 runs, then an `evaluation_published` event with six cases and human review pending. This writes only to the local database. Once all investigations finish, open the local UI, use evaluation access and download the JSON. End with `python scripts/community.py stop` (Linux uses `python3`). The journal and data survive stop. Repeat the same command after a restart to resume the same campaign. For an independent new run use a fresh checkout with new volumes.

## What runs

The separate evaluator uses trusted local database privileges to publish through the evaluator role. Never run unreviewed evaluator code. Only that service receives the evaluation volume and evaluator source during the demo. It freezes synthetic inputs from `m5_fixture.build` with seeds 41, 73 and 17, stores runtime facts separately from labels, then posts only synthetic facts, documents and investigation requests. It pairs retrieval-only and agent runs on five held-out cases and one control, one repetition each. The generator creates 55 candidate cases, 660 logs, 20 runbooks and a future note. Only the six selected cases are scored. IDs, timing and cache readings can vary.

The project evaluation volume contains `frozen-v1/`, a campaign UUID directory with `progress.json`, and `results/M5_V3/<publication UUID>/` with `evaluation.json`, `evaluation.md` and `claims.json`. Treat the volume and downloads as evaluator-only. The JSON contains manifest, per-strategy metrics, paired results and limitations. Do not put any of these files into ingestion, prompts, runtime images or indexes.

## Reading the metrics

* First held-out repetitions supply the denominator for generator cause agreement, hit at five (any provisional relevant document), mean set recall (fraction of the provisional set found) and mean reciprocal rank (zero for a miss). Each strategy has five such rows here.
* A confident prediction must commit to one cause. Agreement counts a miss for abstention. Conditional correctness divides by confident predictions only. With none, accuracy is undefined. Controls measure explicit abstention separately. The v5 phrase rules flag some unfamiliar causal links. Confident claims such as “Connection pool exhaustion killed checkout” and “Blame the new release” can pass without a review flag or a detected commitment. Misses can distort abstention and conditional correctness. Review unflagged text independently before drawing conclusions about any model.
* Citation coverage counts cited substantive claims over all first-repetition substantive claims including controls. Citation integrity errors block publication. Human citation support stays null pending real review. Timing percentiles use all strategy runs. Repeat consistency requires multiple repetitions.
* This smoke run checks mechanics. It cannot reproduce the historical 220 outcomes or establish usefulness. Five repeated templates, generator labels, provisional relevance and a deterministic offline adapter limit interpretation. Keep historical failures and thresholds unchanged. Never infer diagnostic accuracy from literal support.
