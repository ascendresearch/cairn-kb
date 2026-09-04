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
imports. Verifying runs the import's own check without writing to any store.

## What may not go in a pack

- **Trust.** A pack ships content and the deployment owns trust. There is no field for a pack to
  call itself reviewed or validated, and every entry enters a deployment unaudited.
- **A fixture's answer.** No expected output, task identity, or bespoke prompt. A symptom pattern
  may match toolchain output and nothing else, which is what stops the symptom index from becoming
  a channel for carrying a known task's answer into production knowledge.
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
