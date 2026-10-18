# cairn-kb

Target knowledge for [Cairn](../cairn), distributed as packs.

It lives outside the Cairn source tree on purpose. Knowledge decays on the target vendor's clock
rather than on the product's release clock, third-party material carries its own redistribution
terms, and a product source tree that carried knowledge would make a fixture's answer one careless
commit away from becoming production knowledge. Cairn's own rules say the repository carries
fixtures for testing the application and never product knowledge.

## What a pack is

A pack is the unit of distribution. Cairn never reads this directory at run time: it imports each
pack, ingesting every entry by content identity and minting a revision, and everything afterwards
is addressed by that identity. Editing a file here has no effect on a running deployment until the
pack is imported again.

```text
packs/<pack>/
  pack.json        written by hand: identity, provenance, upstream, applicability, licence, exposure
  manifest.json    derived by `cairn-cli pack seal`: the above plus each entry's content identity
  entries/*.json   one entry revision each
  payloads/<id>    bodies an entry refers to, named by the identity the entry names
```

`manifest.json` is generated. Editing it by hand is pointless: importing checks every entry against
the content the manifest describes, so a manifest that disagrees with the entries beside it is
refused by name rather than served.

## Authoring

```sh
cairn-cli pack seal   packs/cairn-observed   # recompute the manifest from the entries
cairn-cli pack verify packs/cairn-observed   # the same judgement importing makes, without a store
```

Sealing runs the same entry constructor importing runs, so a pack that seals is a pack that
imports. Verifying runs the import's own check without writing to any store, including the
refusal of an entry scoped by a dimension no task resolves (Cairn resolves `soc`, `architecture`
and `cann`; an entry scoped by anything else could never reach an episode).

## Reads

```sh
cairn-cli pack reads packs reads.json   # what the packs make episodes read, through Cairn's projection
```

`reads.json` names requests an episode actually makes (a stage view, a query by topic or words, a
toolchain symptom) or asks whether an entry is in supply at all, with the entries that must reach
each one and the entries that must not. It runs the projection a deployment runs, over the whole
tree, without a store. Run it before deploying a pack revision: a projection or pack change that
stops surfacing a correction, or that brings back an entry that was withdrawn, fails here by name.

- "Must not surface" for a withdrawn or refuted entry is asked as `{"kind": "supply"}`, of the
  whole library. Asked of a bounded list it would also hold for every entry the bound dropped.
- A stage view that is truncated fails whatever it names: a pack that pushes more at one moment
  than an episode is shown has stopped choosing. A case naming a stage the product never requests
  is refused.
- The run prints the index first: every topic and how many entries it holds for the target.
- A query answer with fewer than three entries carries an account of its words: per word, how many
  entries hold it inside and outside the topic asked about, under which topics, and the most of the
  words some entry holds together. A query case can assert it with `"words": {"found": [...],
  "not_found": [...], "closest": [...]}`; found and not-found are asked rather than counts, because a
  count is exact only until the next pack revision.

## The API reference pack

`packs/ascend-c-api-reference` is derived by machine from `gitcode.com/cann/asc-devkit` and is never
edited by hand: one Platform-tier entry per documented API page, scoped to the CANN window in which the
tag's headers declare it and to the products its page lists, with the page's prototypes, parameters
and constraints in the statement and the whole cleaned page as its body; and one per type those pages
use without documenting it, with the declaration a kernel reaches through the umbrella headers. `tools/api-reference/` holds
the scripts that regenerate it and says how. Its material is under the CANN Open Software License
Agreement Version 2.0, whose full text is the pack's `LICENSE`.

Cairn reaches it by name through `migration-lookup-api`; a read case asks the same with
`{"kind": "subject", "name": "GetWithOffset"}`. A case may state its own `target`, which is how a
version window is tested from the far side.

## Retrieval keys

Besides `key` (what an entry asserts about, which is what contradiction is decided on), an entry
carries two keys it is found by:

- `topics`: the situations it belongs to, in the pack's own vocabulary, at most four. The index an
  episode sees is counted by them and a query can be confined to one.
- `stages`: the moments of work at which it is shown without being asked for. The names belong to
  Cairn (`authoring`, `build-refused`, `run-did-not-complete`, `run-disagreed`, and the
  disagreement shapes `disagreement-every-element`, `disagreement-only-trailing-elements`,
  `disagreement-some-elements`, `disagreement-output-length-differs`); `pack verify` refuses any
  other. Pushing is the exception: most entries name no stage and are reached by query.

Which entries a pack pushes, and why, is the pack author's choice, written beside the choice. For
`ascend-c-ecosystem` it is `ascend-distill/landing/stages.json`, applied by the landing assembler.

## What may not go in a pack

- **Trust.** A pack ships content and the deployment owns trust. There is no field for a pack to
  call itself reviewed or validated, and every entry enters a deployment unaudited.
- **A fixture's answer.** No expected output, task identity, or bespoke prompt. A symptom pattern
  may match toolchain output and nothing else, which is what stops the symptom index from becoming
  a channel for carrying a known task's answer into production knowledge.
- **A claim known to be wrong.** A vendor statement that probes or the vendor's own code refute
  enters as a correction keyed on the claim's subject: the correct rule, naming the claim and
  quoting it in the body. The wrong statement itself is never an entry, and `reads.json` asserts
  it never surfaces.
- **A tier's admission basis it does not meet.** `platform` is derived from the toolchain by
  machine and never hand-edited. `exemplar` requires a reference implementation that compiled and
  passed the oracle on the exact target. Writing either by hand is a claim about how the statement
  was admitted, and it would be false.

## Deploying

Copy a pack into the deployment's `packs/` tree. The product process imports the whole tree at
startup, before its API accepts anything, and an unchanged directory costs nothing.

```sh
cp -R packs/cairn-observed /opt/cairn/server/packs/
systemctl restart cairn-server
```

A deployment may pin a pack's revision in its configuration. A directory holding anything else then
stops startup rather than being imported.

## Packs

| Pack | Holds | Established from |
| --- | --- | --- |
| `cairn-observed` | Toolchain facts about building Ascend C on `dav-3510` under CANN `9.1.0-beta.1` | This deployment's own recorded build receipts |
| `ascend-factory-seed` | The predecessor project's platform constants, measurements and skills (99 entries since 2026-09-12, when an entry describing evaluation-side material was withdrawn) | ascend-factory `kb/` and `skills/`, as of 2026-07 |
| `ascend-c-ecosystem` | Hazards, facts, cases and skills distilled from 36 Ascend C repositories and their issue, merge-request and comment histories, plus corrections of vendor claims that probes refuted. 1,038 entries under 18 topics; 31 pushed while a candidate is written, the rest pushed after a refusal of the matching kind or reached by query | The ascend-distill snapshot named in its `pack.json`; probes on the 950PR |
| `cannbot-ascendc-api` | 558 stable Ascend C API cards applicable to the 950 family and CANN >=9.1.0-beta.1, imported from the community `cannbot-knowledge` repo. The first tranche is limited to API cards not already in `ascend-c-api-reference`; bodies retain the source page and its status/role metadata | `gitcode.com/cann/cannbot-knowledge` commit `ef37bed1bbec2782cb07d2b086e80361fc0ea3c0`, CANN 2.0 |

## Cannbot import trial

`packs/cannbot-ascendc-api` is a first, deliberately narrow projection of
[`cannbot-knowledge`](https://gitcode.com/cann/cannbot-knowledge) into the current V1 entry format.
It is not a replacement for `ascend-c-api-reference` and it is not a second format version:

- only `status: stable`, `type: API`, Ascend C, platforms containing `950` or `agnostic`;
- normalized API titles already present in `ascend-c-api-reference` are excluded;
- every entry is projected to `ascend-950pr` and `cann >= 9.1.0-beta.1`; other platforms/versions
  declared by the source card remain outside this first tranche;
- the source card's `status`, `sources[].role`, `aliases`, `source_headers` and `cann_versions`
  are retained in the body/boundary but are not yet first-class Cairn fields;
- every entry remains unaudited. `pack verify` checks format, reach and manifest identity, not
  technical correctness.

The deployed trial composition is recorded in
[`trials/2026-10-18-cannbot-trial.json`](trials/2026-10-18-cannbot-trial.json). The
`ascend-c-workflows` pack remains in this repository but is not part of that trial tree.

## Task workflows and examples

`packs/ascend-c-workflows` provides 20 source-cited task guides and two executable examples.
The 21 reader-vocabulary overlays and the full reproduction/verification commands are documented
in [tools/workflows/README.md](tools/workflows/README.md). Retrieval measurements are kept in
`measurements/2026-09-16-workflows/`, outside importable packs.
