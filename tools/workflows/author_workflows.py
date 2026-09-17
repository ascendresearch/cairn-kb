"""Author bounded, cited task entry points; seal via the product, never derive manifests here."""
import json,pathlib,subprocess,sys
ROOT=pathlib.Path(sys.argv[1])
CLI=pathlib.Path(sys.argv[2]).resolve()
all={}
revisions={}
for pack in (ROOT/'packs').iterdir():
 if not pack.is_dir() or pack.name=='ascend-c-workflows':continue
 for p in (pack/'entries').glob('*.json'):
  d=json.loads(p.read_text()); all[d['id']]=(p,d)
 for e in json.loads((pack/'manifest.json').read_text())['entries']: revisions[e['entry']]=e['revision']
# Reader-language symptoms belong in searchable prose, never in compiler-diagnostic patterns.
aliases={
 'tail-iteration-must-use-current-tile-size-not-nominal-factor':'Symptoms: only the last few elements or rows are wrong on odd sizes; last columns read past the input.',
 'tail-by-modulo-is-zero-on-exact-multiple-drops-last-chunk':'Symptoms: last chunk missing, output unwritten on exactly divisible input length; aligned sizes fail while odd sizes pass.',
 'datacopypad-rightpadding-semantics':'Symptoms: shifted last columns on unaligned rows when leftPadding or rightPadding is wrong.',
 'tque-depth-is-not-double-buffer':'Question: increasing TQue depth to two does not enable ping pong buffers; how is the number of buffers selected?',
 'sync-setflag-waitflag-pairing-hang':'Symptoms: kernel hangs or times out after adding synchronization flags, changing event IDs, or changing loop conditions.',
 'nn-sync-early-return-before-syncall-deadlock':'Symptoms: kernel hangs only with fewer elements than launched cores or with empty core partitions.',
 'nn-mem-pad-value-must-be-reduction-identity':'Symptoms: max reduction of negative values unexpectedly returns zero; tail padding participates in the result.',
 'apitpl-arch35-simt-atomics-hierarchical':'Questions: histogram counts too low, or histogram slower with more threads? Check initialization and block barriers as well as atomic contention; a count error is not explained by contention alone.',
 'cbs-double-rounding-two-stage-cast':'Symptoms: quantized output differs by one near half way values; rounding via fp16 produces off by one quantization.',
 'cannops-dtype-tiling-key-never-set-accuracy-failure':'Symptoms: half works but bfloat16 gives completely wrong output; one dtype fails while other types pass.',
 'corrects-fp32-kernels-have-no-sync-problem':'Symptoms: random garbage output changes between runs even without a Cast or precision conversion.',
 'implicit-tmp-buffer-from-remaining-ub':'Symptoms: results break after adding a temporary buffer or using all UB; investigate scratch allocation before changing tolerance.',
 'cbs-sticky-stream-after-device-exception':'Symptoms: all later test cases fail after the first device exception, including cases that passed alone.',
 'hand-carved-ub-regions-overlap-causes-unstable-results':'Symptoms: small inputs wrong while large ones pass; temporary overlap or a missing scratch allocation.',
 'equal-dims-hide-transposed-state-indexing':'Symptoms: square matrix tests pass but rectangular dimensions give wrong answers; multiple batches expose indexing errors.',
 'datacopypad-padding-values-are-dummy':'Question: padding bytes contain garbage instead of zeros after a copy; are the padded values defined?',
}
aliases.update({
 'tque-buffer-count-limit-hang':'Symptoms: VECIN queue allocation hangs after adding queues or enabling double buffering; check hardware event ID exhaustion per position.',
 'nnd-gm-scalar-getvalue-rule-and-dispute':'Porting CUDA constant memory or scalar parameters: distinguish host-known constants from device-resident runtime data before choosing tiling or a GM read.',
 'guide-simt-vf-scalar-params-by-value-no-stack-addresses':'Porting CUDA constant memory tables or helper parameters into a hybrid SIMT function: do not pass a scalar stack address to the VF.',
 'datacopy-count-rounds-down-silently':'Symptoms: the last elements are never copied, with no device error; count-form tail lengths may be rounded down.',
 'guide-simt-device-qualifier-is-refused':'Symptoms: a CUDA helper marked __device__ does not compile; the correct qualifier differs between pure SIMT and a __simt_vf__ helper.',
})
# Save original prose beside the overlay for deterministic regeneration without stacking aliases.
source=ROOT/'tools'/'workflows'; source.mkdir(parents=True,exist_ok=True)
original_path=source/'symptom-sources.json'
if original_path.exists():
 originals=json.loads(original_path.read_text())
 for id in aliases:
  if id not in originals: originals[id]=all[id][1]['statement']
 original_path.write_text(json.dumps(originals,ensure_ascii=False,indent=2)+'\n')
else: originals={id:all[id][1]['statement'] for id in aliases};original_path.write_text(json.dumps(originals,ensure_ascii=False,indent=2)+'\n')
for id,prefix in aliases.items():
 p,d=all[id]
 if d['statement'] not in (originals[id], prefix+' '+originals[id]): raise ValueError((id,'source changed: review and update symptom-sources before regenerating'))
 d['statement']=prefix+' '+originals[id]
 if len(d['statement'].encode())>2000: raise ValueError((id,'statement exceeds product limit'))
 p.write_text(json.dumps(d,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n')
# Seal edited sources before pinning workflow citations to their current revision.
subprocess.run([str(CLI),'pack','seal',str(ROOT/'packs'/'ascend-c-ecosystem')],check=True)
for e in json.loads((ROOT/'packs'/'ascend-c-ecosystem'/'manifest.json').read_text())['entries']: revisions[e['entry']]=e['revision']
# id, moment, topic, original supporting entries, task-generic guidance. No stages: queried, never all pushed.
tasks=[
('first-kernel','Writing a first kernel: choose a route','arch35.porting',['skill-arch35-kernel-route-choice'],
 'Before writing a first kernel, classify contiguous versus indexed memory accesses, uniform versus data-dependent control, and operations missing from the vector API. Use these observations to choose SIMD, SIMT or hybrid; do not choose from whichever sample appears first. For regular data, SIMD stages tiles through UB; hybrid keeps those copies and moves irregular computation into a VF. Direct GM SIMT is an explicit simplicity tradeoff, not a throughput claim.'),
('core-split','Partition work across cores without gaps','tiling.core-split',['nn-multicore-split-head-tail','nn-sync-early-return-before-syncall-deadlock'],
 'To partition work across cores, choose a DMA-aligned work unit and distribute the quotient plus one extra unit to the first remainder cores. Compute valid work separately from allocation alignment. Check that the core intervals cover the input without gaps or duplicate output writes. A core with no work may skip computation, but cannot skip a counting barrier reached by working cores.'),
('ub-budget','Choose a tile that fits queues and scratch','memory.ub-budget',['nn-elewise-tiling-buffer-divisor','implicit-tmp-buffer-from-remaining-ub'],
 'Before choosing a tile size, list every simultaneously live UB allocation: input and output queues times their buffer counts, intermediates at their actual dtype width, and API scratch. Divide the available byte budget by this per-element cost and respect each allocation alignment. No-tmp math overloads may consume unallocated UB: either reserve their documented requirement or use explicit scratch. Recheck the budget when adding a temporary or changing dtype.'),
('last-tile','Handle partial and exactly full final tiles','tiling.tail',['tail-iteration-must-use-current-tile-size-not-nominal-factor','tail-by-modulo-is-zero-on-exact-multiple-drops-last-chunk'],
 'For every tile derive the current valid count from the remaining work, and use it for copies, computation and output. Distinguish allocated length from valid length. Test both a partial last tile and an exactly divisible length: a remainder of zero does not mean that the last full tile has zero elements. Handle the empty input separately before deriving a last-iteration length.'),
('copy-padding','Copy an unaligned row without shifted data','memory.copy',['datacopypad-rightpadding-semantics','datacopypad-padding-values-are-dummy'],
 'When copying an unaligned row, separate valid bytes, the aligned UB pitch, and any inter-row gap. DataCopyPad rightPadding counts elements to the burst alignment, not all unused space in the UB row. Check the selected overload and direction before converting stride units. Padded bytes are not guaranteed to be zero unless explicitly requested; exclude them from observable results or set the identity required by the computation.'),
('queue-buffers','Build a queue pipeline with two buffers','sync.intra-core',['tque-depth-is-not-double-buffer','guide-double-buffer-halves-main-tiles-keeps-tail-whole'],
 'For a two-buffer queue pipeline, distinguish TQue depth from InitBuffer buffer count: depth limits consecutive enqueues, while num=2 allocates the two rotating buffers. Keep AllocTensor, EnQue, DeQue and FreeTensor balanced across iterations. Budget both buffers, including the largest tail allocation; splitting main tiles in half does not guarantee that the tail can be split in half. Check odd and exactly divisible sizes before discussing overlap.'),
('copy-sync','Review buffer reuse between copies and computation','sync.intra-core',['sync-hardevent-hazard-map'],
 'When reviewing copy and compute synchronization, name the producer and consumer of each buffer and the pipe for each access. Cover forward MTE2-to-V and V-to-MTE3 handoffs, and reverse V-to-MTE2 and MTE3-to-V edges before reuse. Queue-managed handoffs and manually allocated TBuf storage have different responsibilities. A barrier on an unrelated pipe is not evidence that the required edge exists; audit a second iteration as well as the first.'),
('hang','Investigate a kernel timeout after adding synchronization','sync.intra-core',['sync-setflag-waitflag-pairing-hang','nn-sync-early-return-before-syncall-deadlock'],
 'If a kernel times out after synchronization changes, pair every SetFlag with one WaitFlag of the same event and ID along every executed path. Check loop entry, loop exit and empty partitions; a conditional wait cannot consume a flag that was never set. For cross-core barriers check that every launched core reaches the same barrier sequence. Separate a device or runtime failure from this hypothesis before changing synchronization.'),
('shared-memory','Port shared memory and thread barriers','arch35.porting',['guide-simt-shared-memory-is-ubuf-with-asc-syncthreads'],
 'When porting thread-block shared memory, Ascend C SIMT uses UB storage and asc_syncthreads for a block-local barrier. Keep static, dynamic and cache reservations within the applicable UB budget. Do not independently allocate the same dynamic UB range through extern arrays and TPipe or LocalMemAllocator. A hybrid VF should receive the caller-owned UB address. A block barrier does not synchronize different blocks.'),
('hybrid-params','Pass scalar parameters through UB to a SIMT function','arch35.porting',['nn-a35-simt-param-ub-needs-datasyncbarrier'],
 'When scalar code writes parameters into UB with SetValue and then passes that memory to a SIMT function through asc_vf_call, order the stores with DataSyncBarrier<MemDsbT::UB>() before launching the VF. This addresses scalar-to-SIMT UB handoff only. It does not replace the vector-to-scalar event or the copy-to-vector dependencies of a larger pipeline; identify the producer before choosing the synchronization primitive.'),
('reduce-tail','Choose padding for a reduction over a partial row','tiling.tail',['nn-mem-pad-value-must-be-reduction-identity','datacopypad-padding-values-are-dummy'],
 'Before reducing a partial row, determine whether padded lanes enter the computation. If they do, initialize them to a valid identity for that operation, such as zero for sum or the lowest representable value or negative infinity for maximum. An all-negative maximum test detects accidental zero padding. Index the local row by its actual aligned pitch while keeping the valid count distinct; not every reduction admits a harmless padding value.'),
('scan','Compute prefix offsets across several blocks','arch35.porting',['sparse-multi-launch-scan-for-offsets'],
 'For a prefix scan spanning several blocks, consider separate local-scan, block-total-scan and add-prefix launches, ordered on the same stream. The launch boundary supplies the global ordering; a block barrier alone cannot publish all block totals. Short arrays may use a single block. Preserve integer width for counts and offsets, and test lengths around block boundaries. The source describes alternatives, not a measured winner for this deployment.'),
('histogram','Plan a histogram with block-local accumulation','arch35.porting',['apitpl-arch35-simt-atomics-hierarchical'],
 'For a histogram, separate correctness of initialization and barrier placement from the cost of contended atomics. If a block-local histogram fits in UB, initialize it cooperatively, synchronize, accumulate with UB atomics, synchronize again, and merge into the global histogram with GM atomics. Ensure the global output is initialized before any block accumulates. Compare skewed and uniform inputs: fewer counts indicate a correctness defect, while serialization explains latency.'),
('transpose','Make transpose memory accesses contiguous','arch35.porting',['devkit-commits-simt-transpose-numbers','equal-dims-hide-transposed-state-indexing'],
 'For a matrix transpose, inspect the coalescing of both reads and writes. A UB tile can make both GM directions contiguous, after which UB bank conflicts and buffer reuse barriers become separate tuning questions. Vendor measurements for one tile and one shape do not fix the optimal padding or thread count for another. Test unequal row and column extents and multiple tiles so a mistaken dimension order is visible.'),
('cast','Diagnose off-by-one quantization near half-way values','precision',['cbs-double-rounding-two-stage-cast'],
 'If quantized values differ by one near half-way points, inspect every intermediate conversion and its rounding mode. Converting fp32 through fp16 before int8 can round twice. Build discriminating inputs just below, at and just above a half-way value, including both signs. Round at the intended precision before an exact integer conversion when the contract calls for that behavior; do not hide a changed rounding rule by widening tolerance.'),
('dtype','Diagnose failure of only one dtype','arch35.porting',['cannops-dtype-tiling-key-never-set-accuracy-failure'],
 'If half succeeds but bfloat16 is entirely wrong, first inspect host dispatch and the kernel template actually selected. Equal element sizes do not mean equal dtypes. Carry the explicit dtype identity through tiling and dispatch, and verify each supported dtype independently before attributing the failure to numerical accuracy. Also check that the producer and consumer interpret the same byte width.'),
('matmul-l1','Feed a preloaded L1 matrix to Matmul','matmul',['guide-matmul-api-tscm-input-fully-resident','guide-mix-matmul-iterate-async-needs-workspace'],
 'Before feeding an L1-resident operand to Matmul, establish who owns the GM-to-L1 transfer and whether the entire matrix fits. An input declared at TPosition::TSCM is read from the passed L1 address; the API does not perform that copy. Populate and hand off the queue-managed tensor before SetTensorA or SetTensorB. For mixed cube/vector asynchronous iteration, separately provide the documented output workspace and verify its per-core extent.'),
('profile','Choose the next optimization after correctness','performance',['guide-double-buffer-when-it-does-not-pay','sync-scalar-loop-cost'],
 'After correctness, measure where time goes before adding double buffering. Separate copy time, vector compute and scalar setup; a per-element GetValue/SetValue loop is a different bottleneck from exposed copies. Two buffers can help overlap independent pipelines but can make a small one-pass workload slower. Preserve the correct candidate, compare representative large and small workloads on the same target, and retain numerical checks after each change.'),
('reference-shapes','Choose tests that reveal indexing errors','precision',['equal-dims-hide-transposed-state-indexing','tail-by-modulo-is-zero-on-exact-multiple-drops-last-chunk'],
 'To reveal an indexing bug, use unequal extents, more than one batch and non-zero input state; equal dimensions can hide a transpose or collapsed batch index. Include partial tiles and exactly divisible lengths, since those expose different last-iteration mistakes. These are discriminating shapes, not evidence that an arbitrary kernel is correct; keep the independent reference and test the comparator with a wrong output.'),
('device-exception','Isolate failures after a device exception','runtime',['cbs-sticky-stream-after-device-exception','blas-destroy-handle-before-stream'],
 'If all tests after the first device exception fail, rerun the reference and the suspect case in fresh processes before counting later failures as separate kernel defects. A poisoned stream can make otherwise valid cases fail. Preserve the first diagnostic and distinguish environment startup failure from an executed kernel failure. Tear down dependent library handles before destroying their streams; a successful run on one target does not prove cleanup order portable.'),
]
pack=ROOT/'packs'/'ascend-c-workflows'
(pack/'entries').mkdir(parents=True,exist_ok=True);(pack/'bodies').mkdir(exist_ok=True)
(pack/'pack.json').write_text(json.dumps({'schema_version':1,'pack':'ascend-c-workflows','version':'2026-09-16','provenance':{'author':'Cairn builder, source-cited workflow synthesis','upstream':'Entry revisions and upstream citations in each body; retrieval evaluation kept outside the pack'},'license':'Original workflow text: MIT. Referenced source material retains its upstream licence.','applies_to':[],'requested_exposure':'organic-reasoning-safe'},indent=2)+'\n')
for slug,title,topic,ids,text in tasks:
 id='workflow-'+slug
 refs=[]
 for sid in ids:
  _,d=all[sid]
  refs.append({'entry':sid,'revision':revisions[sid],'subject':d['key']['subject'],'boundary':d['boundary'],'source_body':d['body']})
 body=title+'\n\n'+text+'\n\nSources (inspect their applicability and provenance; these links do not grant trust):\n'+json.dumps(refs,ensure_ascii=False,indent=2)+'\n'
 scope=[{'dimension':'architecture','comparator':{'kind':'is','value':'dav-3510'}},{'dimension':'cann','comparator':{'kind':'is','value':'9.1.0-beta.1'}}]
 d={'id':id,'tier':'skill','key':{'subject':title,'attribute':'work sequence and checks'},'statement':text,'boundary':'Scoped reading guide for dav-3510 and CANN 9.1.0-beta.1. It is a synthesis of the cited entries, not a tested kernel, a performance promise, or a new verification verdict. Source-specific caveats and historical measurements remain in the body; check current API references before use.','claim':{'kind':'capability','reference':'authority'},'provenance':'Builder-authored synthesis from the cited knowledge entry revisions and their upstream sources; not reviewed or verified by this deployment.','applies_to':scope,'symptoms':[],'topics':[topic],'stages':[],'anchors':[],'lineage':None,'body':None}
 (pack/'entries'/f'{id}.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
 (pack/'bodies'/id).write_text(body)
(source/'symptoms.json').write_text(json.dumps(aliases,ensure_ascii=False,indent=2)+'\n')
(source/'workflows.json').write_text(json.dumps(tasks,ensure_ascii=False,indent=2)+'\n')
for p in [ROOT/'packs'/'ascend-c-ecosystem',pack]:subprocess.run([str(CLI),'pack','seal',str(p)],check=True);subprocess.run([str(CLI),'pack','verify',str(p)],check=True,stdout=subprocess.DEVNULL)
print('Authored',len(tasks),'task entries;',len(aliases),'symptom vocabularies; no pushed stages or diagnostic regex changes')
