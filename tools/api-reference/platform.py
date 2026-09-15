#!/usr/bin/env python3
"""Platform parameters of each SKU, read from the pinned build image's own platform files.

CANN ships one platform file per SKU (x86_64-linux/data/platform_config/<SoC_version>.ini): core
counts, clocks, L2 and device memory size, per-core buffer sizes, UB bank geometry, register widths
and declared transfer rates. One product name covers several SKUs with different core counts (the
Ascend 950PR files run from 4 to 36 AI cores), so a kernel reads its counts at run time; these records
say what the values are and which SKU a card is. The image digest and each file's sha256 are recorded,
and the CANN window starts at the image's version: other releases were not read.

usage: platform.py INI_DIR IMAGE_DIGEST CANN_VERSION OUT.json PREFIX...
"""
import configparser, hashlib, json, os, sys

INI_DIR, IMAGE, CANN, OUT, *PREFIXES = sys.argv[1:]
FIELDS = {
    'version': ['SoC_version', 'Short_SoC_version', 'NpuArch', 'CCEC_AIV_version', 'CCEC_AIC_version'],
    'SoCInfo': ['ai_core_cnt', 'cube_core_cnt', 'vector_core_cnt', 'ai_cpu_cnt', 'memory_size', 'l2_size', 'cube_vector_combine'],
    'AICoreSpec': ['cube_freq', 'cube_m_size', 'cube_n_size', 'cube_k_size', 'vec_calc_size', 'l0_a_size', 'l0_b_size', 'l0_c_size',
                   'l1_size', 'fb0_size', 'fb1_size', 'fb2_size', 'fb3_size', 'bt_size', 'ub_size', 'ubblock_size', 'ubbank_size',
                   'ubbank_num', 'ubsubbank_num', 'ubburst_in_one_block', 'ubbank_group_num', 'vector_reg_width',
                   'predicate_reg_width', 'wide_reg_width'],
    'VectorCoreSpec': ['vec_freq'],
    'AICoreMemoryRates': None,
    'DtypeMKN': None,
}

skus = []
for name in sorted(os.listdir(INI_DIR)):
    if not name.endswith('.ini') or not name.startswith(tuple(PREFIXES)):
        continue
    raw = open(os.path.join(INI_DIR, name), 'rb').read()
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    parser.read_string(raw.decode('utf-8', errors='replace'))
    sku = {'file': name, 'sha256': hashlib.sha256(raw).hexdigest(), 'values': {}}
    for section, keys in FIELDS.items():
        if not parser.has_section(section):
            continue
        items = dict(parser.items(section))
        sku['values'][section] = {k: items[k] for k in (keys or items) if k in items and items[k].strip() != ''}
    skus.append(sku)
    # A file whose SoC_version disagrees with its name would make every lookup by name wrong.
    declared = sku['values'].get('version', {}).get('SoC_version')
    if declared != name[:-4]:
        sys.exit(f"{name}: SoC_version is {declared!r}, not the file's name")
json.dump({'image': IMAGE, 'cann': CANN, 'prefixes': PREFIXES, 'skus': skus}, open(OUT, 'w'), indent=1, ensure_ascii=False)
print(json.dumps({'skus': len(skus), 'by_prefix': {p: sum(s['file'].startswith(p) for s in skus) for p in PREFIXES}}))
