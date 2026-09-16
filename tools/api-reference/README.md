# ascend-c-api-reference: how the pack is made

The pack is derived by machine from `gitcode.com/cann/asc-devkit` and is never edited by hand. To
regenerate it, run these from a working directory holding a clone of asc-devkit:

```sh
python3 extract.py REPO v9.1.0-beta.1 records.jsonl        # pages to records, deterministic
python3 headers.py REPO headers.json                         # declarations and header hashes, every tag
python3 lineage.py headers.json records.jsonl v9.1.0-beta.1 lineage.json   # CANN windows, header check
python3 umbrellas.py REPO v9.1.0-beta.1 umbrellas.json                    # which umbrella header reaches each header
python3 types.py REPO v9.1.0-beta.1 records.jsonl umbrellas.json types.json # declarations of the types the pages use
python3 acl_host.py ACL_DIR IMAGE_DIGEST 9.1.0-beta.1 acl-host.json aclrtGetDevice aclrtGetDeviceInfo aclrtDevAttr aclrtStream
python3 model_extract.py REPO v9.1.0-beta.1 records.jsonl model.jsonl --sample 30   # pages that do not clean
python3 platform.py INI_DIR IMAGE_DIGEST 9.1.0-beta.1 platform.json Ascend950PR Ascend950DT Ascend910B Ascend910_93
python3 assemble_api_pack.py records.jsonl lineage.json umbrellas.json types.json acl-host.json platform.json model.jsonl LICENSE ../../packs/ascend-c-api-reference CAIRN_CLI
```

- **Pages.** One record per page under the tag's API documentation. Code fences are kept verbatim
  (entities unescaped) and split into individual declarations; tables are read whether HTML or pipe.
- **Listing.** Pages are listed NUL-separated: git quotes a path holding non-ASCII bytes, and a quoted
  path no longer ends in `.md`, which once dropped 304 of 2,181 pages (DataCopy, TQue and TPipe among them).
- **Subjects.** The subject is the identifier a lookup is asked for, never a Chinese title. An ASCII title
  keeps its name less an ASCII qualifier such as `(ISASI)`; a Chinese title yields its leading identifier
  when the page declares it or the rest is 简介, 接口 or 构造函数 (`TQue简介`, `Adds（灵活标量位置）`), else
  the name the page's declarations define most often (`基础数据搬运` is DataCopy). A class page without a
  function prototype takes its template declaration. A page with a prototype section and no identifier is
  a `guide` and is skipped by name. Ids of Chinese-named pages lead with the API and end in the page hash.
- **Pages with no prototype.** A page with no `函数原型` section used to be read as an overview and
  dropped whole. One that still carries a description, parameters or constraints is that API's
  reference without a prototype and says so in its statement (`Gather`, `Scatter`, `Reduce`,
  `MatmulPolicy`: 24 pages, one of them holding 15 KB of constraints).
- **Sections the API shape has no name for.** A page of general material has nothing else: the
  address-alignment table, the address-overlap rule, the pipeline types, the built-in types, the
  mask rules, the Layout notation, the register types, four worked examples. Hundreds of API pages
  point at this material by heading (213 entries name `通用地址对齐约束`, 140 name `通用地址重叠约束`),
  so each section of 300 bytes or more is an entry keyed by its heading, with its tables flattened
  and its code kept, its whole text in the body. A section whose heading and text repeat one already
  written is the same material at a second path and is left out.
- **Type pages.** A page with no prototype section whose fence declares the type its title names
  (`TPosition`, `UnaryRepeatParams`) is that type's reference: the fence is its declaration, outlined
  line by line, and the table of its values or fields its parameters.
- **Types.** A type a page's prototypes or parameter tables use and no page documents
  (`DataCopyExtParams`, `SELMODE`, `GM_ADDR`, and `KernelMetaType` for an enumerator a table names)
  gets an entry from `types.py`: its top-level declaration in a header the umbrellas reach, outlined
  with bodies removed, what to include, which APIs use it, and the vendor's field table where a page
  has one. A declaration only a host-side header makes (`using half = double` in the tiling headers)
  is not what a kernel compiles against and never becomes an entry; `decl.py` holds the outlining
  both kinds share.
- **Platform files.** One product name covers several SKUs with different core counts, clocks and L2 sizes
  (the Ascend 950PR files run from 4 to 36 AI cores). `platform.py` reads the image's
  `x86_64-linux/data/platform_config/<SoC_version>.ini` files with their sha256; the assembler writes two
  platform entries per family: the SKU table, and the per-core buffer sizes, UB banks and register widths every
  SKU shares (a value that differs is listed per SKU). They are the vendor's declared parameters, not measured
  bandwidths. Extract the files with
  `docker run --rm --entrypoint sh IMAGE -c "cd /usr/local/Ascend/cann-9.1.0-beta.1/x86_64-linux/data/platform_config && tar cf - *.ini" | tar xf - -C INI_DIR`.
- **Host calls.** A kernel's host entry point calls the ACL runtime, which asc-devkit does not carry: it
  launches on an `aclrtStream` and may read device properties (`aclrtGetDevice`, `aclrtGetDeviceInfo` and the
  `aclrtDevAttr` values) to choose its launch parameters. `acl_host.py` reads those declarations, their doc
  comments and the enumeration's values from the pinned build image's own headers, extracted with
  `docker run --rm --entrypoint sh IMAGE -c "cd /usr/local/Ascend/cann-9.1.0-beta.1/x86_64-linux/include/acl && tar cf - acl.h acl_rt.h acl_base.h acl_base_rt.h" | tar xf - -C ACL_DIR`
  on a worker host that holds the image. The window starts at the image's CANN because no other release was
  read; each entry records the image digest and the header's sha256. A function parameter typed by an
  enumeration read here is shown with its current values.
- **Headers.** Each statement says what to include: the umbrella (`kernel_operator.h`, `simt_api/asc_simt.h`) whose
  own `#include` lines reach the declaring header at the tag, else the declaring header itself. The walk
  follows includes into impl/, because an installed toolchain puts include/ and impl/ under one directory.
- **Windows.** A name's CANN window is the run of versions, in version order and not tag date,
  whose `include/` or `impl/` declares it. `.pre` snapshot tags are not versions.
- **The check.** Every declaration on a page is matched by name and parameter count against the
  same tag's sources; each entry's boundary says how many matched and names the ones that did not.
- **The model.** Only fills sections the deterministic pass left empty, and says so in the entry's
  boundary. Its error rate is measured on a fixed sample of pages that did clean.
- **Licence.** CANN Open Software License Agreement Version 2.0; the full text is the pack's
  `LICENSE`.
