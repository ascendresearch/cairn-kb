# ascend-c-api-reference: how the pack is made

The pack is derived by machine from `gitcode.com/cann/asc-devkit` and is never edited by hand. To
regenerate it, run these from a working directory holding a clone of asc-devkit:

```sh
python3 extract.py REPO v9.1.0-beta.1 records.jsonl        # pages to records, deterministic
python3 headers.py REPO headers.json                         # declarations and header hashes, every tag
python3 lineage.py headers.json records.jsonl v9.1.0-beta.1 lineage.json   # CANN windows, header check
python3 model_extract.py REPO v9.1.0-beta.1 records.jsonl model.jsonl --sample 30   # pages that do not clean
python3 assemble_api_pack.py records.jsonl lineage.json model.jsonl LICENSE ../../packs/ascend-c-api-reference CAIRN_CLI
```

- **Pages.** One record per page under the tag's API documentation. Code fences are kept verbatim
  (entities unescaped) and split into individual declarations; tables are read whether HTML or pipe.
- **Windows.** A name's CANN window is the run of versions, in version order and not tag date,
  whose `include/` or `impl/` declares it. `.pre` snapshot tags are not versions.
- **The check.** Every declaration on a page is matched by name and parameter count against the
  same tag's sources; each entry's boundary says how many matched and names the ones that did not.
- **The model.** Only fills sections the deterministic pass left empty, and says so in the entry's
  boundary. Its error rate is measured on a fixed sample of pages that did clean.
- **Licence.** CANN Open Software License Agreement Version 2.0; the full text is the pack's
  `LICENSE`.
