# Task entry points, reader vocabulary and executable examples

These are original, source-cited reading guides and two original executable examples. No migrated
candidate or evaluation answer is a source. All are unaudited on import; the deployment owns trust.

From the cairn-kb root, with a built Cairn CLI:

```sh
python3 tools/workflows/author_workflows.py . /absolute/path/to/cairn-cli
python3 tools/workflows/author_examples.py . /absolute/path/to/cairn-cli
cairn-cli pack verify packs/ascend-c-workflows
cairn-cli pack reads packs reads.json
cairn-cli pack reads packs tools/workflows/reads.json
cairn-cli pack reads packs tools/workflows/reads-other-architecture.json
cairn-cli pack reads packs tools/workflows/reads-other-cann.json
```

Run the vocabulary overlay after upstream ecosystem assembly. `symptom-sources.json` preserves the
original prose and the generator refuses an unexpected source change: review the new upstream text
and update that authored input before rerunning. Repeating the generator does not stack prefixes.
It seals the modified ecosystem through Cairn before binding the workflow bodies to source revisions.
The generator owns the workflow prose and example source; edit it and regenerate. The JSON exports
are a reviewable inventory, not a second input. Archive metadata is fixed for reproducible submissions.
Generated manifests and payload identities are always produced by `cairn-cli pack seal`.

The 20 skills cover work moments and the 21 overlays add reader vocabulary to existing cases. They
have no stage push or diagnostic-regex additions. The two examples exercise SIMD queues and a hybrid
UB/SIMT operator, including multicore partitions and tails. Four blocks and 256-element tiles are
illustrations, not tuned settings; neither example makes a speed claim.

Import this pack before submitting either example with the ordinary product route:

```sh
cairn-cli --config CLIENT.json target-class bring-up examples/queue-absolute/sources.tar.gz examples/queue-absolute/definition.json
cairn-cli --config CLIENT.json target-class bring-up examples/hybrid-absolute-difference/sources.tar.gz examples/hybrid-absolute-difference/definition.json
cairn-cuda-migration-server PRODUCT.json --audit-knowledge
```

The app binds the exact entry/body revision before any job executes and reconstructs comparison from
worker receipts. Expect `subject_disagreements=0`; a stopped device job grants no verification. An
entry edit requires a new enrolled run, as does a changed execution contract. Audit reads the current
record; restart the server after verification to refresh its cold knowledge snapshot. This is manual
verification, not automatic deployment self-check. Retrieval measurements live outside `packs/`.
