# Workflow / symptom content evaluation, 2026-09-16

Use the production CLI, not a Python reimplementation of ranking:

```sh
cairn-cli pack reads packs measurements/2026-09-16-workflows/questions.json --show
cairn-cli pack reads packs measurements/2026-09-16-workflows/questions-old.json --show
python3 measurements/2026-09-16-workflows/score.py
```

Baseline pack snapshot: cairn-kb 5143fb7; projection baseline: Cairn 35d9cd8 (ranking unchanged).
The 32 new questions and source-entry labels were frozen before authoring. They cover 20 work
moments and reader descriptions of failures. They measure source coverage; newly authored guides
are not substituted for their sources in the score. The earlier 80 labels come from
ascend-distill/measurements/eval-2026-09-15; questions-old.json contains that full 180-request replay.
Only the 80 labeled questions are scored. These are authoring/regression sets, not an independent
blind evaluation: vocabulary was reviewed against their misses. No end-to-end model quality claim
follows from these recall numbers.

| Set | Needed in full, before → after | Needed shown, before → after | Mean bytes, before → after |
| --- | --- | --- | --- |
| 80 earlier labeled questions | 48.23% → 50.10% | 57.60% → 58.96% | 17,578 → 17,527 |
| 32 frozen work-moment questions | 62.50% → 81.25% | 71.88% → 87.50% | 18,230 → 17,884 |

No previously full needed entry in these sets was lost. 307 prior read cases pass; 23 new find/push
checks and each of two 23-case wrong-target suites pass. All use Library.project via the CLI.
The query response budgets, ranking and stage push settings are unchanged. Repeated conversation
carrying cost remains an explicit Cairn IMPLEMENTATION backlog item; these byte counts measure one
response only. The deployment's actual A+B verification status comes exclusively from execution
receipts and the product audit, never from this report or the pack.
