import pathlib,json,subprocess,tarfile,sys,io,gzip
root=pathlib.Path(sys.argv[1]);cli=pathlib.Path(sys.argv[2]).resolve();pack=root/'packs'/'ascend-c-workflows'
out=root/'examples';out.mkdir(exist_ok=True)
# A is a mechanism control, B is a complete non-evaluation operator. Neither comes from a migrated task.
a=r'''#include "kernel_operator.h"
using namespace AscendC;
constexpr uint32_t TILE = 256;
class CopyPipeline {
    TPipe pipe;
    TQue<QuePosition::VECIN, 1> in;
    TQue<QuePosition::VECOUT, 1> out;
    GlobalTensor<float> x, z;
public:
    __aicore__ inline void Run(GM_ADDR src, GM_ADDR dst, uint64_t n) {
        // Partition 32-byte units; keep each block's GM start aligned, including short inputs.
        const uint64_t units = (n + 7) / 8;
        const uint64_t begin = units * GetBlockIdx() / GetBlockNum() * 8;
        const uint64_t limit = units * (GetBlockIdx() + 1) / GetBlockNum() * 8;
        const uint64_t end = limit < n ? limit : n;
        if (begin >= end) return;
        x.SetGlobalBuffer((__gm__ float*)src + begin, end - begin);
        z.SetGlobalBuffer((__gm__ float*)dst + begin, end - begin);
        pipe.InitBuffer(in, 2, TILE * sizeof(float));
        pipe.InitBuffer(out, 2, TILE * sizeof(float));
        for (uint64_t off = 0; off < end - begin; off += TILE) {
            const uint32_t count = static_cast<uint32_t>((end - begin - off) < TILE ? (end - begin - off) : TILE);
            LocalTensor<float> input = in.AllocTensor<float>();
            DataCopyExtParams copy{1, count * uint32_t(sizeof(float)), 0, 0, 0};
            DataCopyPadExtParams<float> pad{true, 0, 0, 0.0f};
            DataCopyPad(input, x[off], copy, pad);
            in.EnQue(input);
            input = in.DeQue<float>();
            LocalTensor<float> output = out.AllocTensor<float>();
            Abs(output, input, count);
            out.EnQue(output);
            in.FreeTensor(input);
            output = out.DeQue<float>();
            DataCopyPad(z[off], output, copy);
            out.FreeTensor(output);
        }
    }
};
__global__ __aicore__ void absolute_pipeline(GM_ADDR x, GM_ADDR z, uint64_t n) {
    KERNEL_TASK_TYPE_DEFAULT(KERNEL_TYPE_AIV_ONLY);
    CopyPipeline pipeline;
    pipeline.Run(x,z,n);
}
extern "C" int32_t cairn_operator_launch(void* stream, void* const* args, uint64_t n) {
    absolute_pipeline<<<4, nullptr, stream>>>((GM_ADDR)args[0], (GM_ADDR)args[1], n);
    return 0;
}
'''
# Hybrid stages through UB, unlike a direct-GM scalar loop. No fixture algorithm is reused.
b=r'''#include "kernel_operator.h"
#include "simt_api/asc_simt.h"
using namespace AscendC;
constexpr uint32_t TILE = 256;
__simt_vf__ __launch_bounds__(64) inline void difference_vf(
    __ubuf__ float* z, __ubuf__ float* x, __ubuf__ float* y, uint32_t count) {
    for (uint32_t i = threadIdx.x; i < count; i += blockDim.x) z[i] = fabsf(x[i] - y[i]);
}
class DifferencePipeline {
    TPipe pipe;
    TQue<QuePosition::VECIN, 1> inX, inY;
    TQue<QuePosition::VECOUT, 1> out;
    GlobalTensor<float> x, y, z;
public:
    __aicore__ inline void Run(GM_ADDR a, GM_ADDR b, GM_ADDR c, uint64_t n) {
        const uint64_t units = (n + 7) / 8;
        const uint64_t begin = units * GetBlockIdx() / GetBlockNum() * 8;
        const uint64_t limit = units * (GetBlockIdx() + 1) / GetBlockNum() * 8;
        const uint64_t end = limit < n ? limit : n;
        if (begin >= end) return;
        x.SetGlobalBuffer((__gm__ float*)a + begin, end - begin);
        y.SetGlobalBuffer((__gm__ float*)b + begin, end - begin);
        z.SetGlobalBuffer((__gm__ float*)c + begin, end - begin);
        pipe.InitBuffer(inX, 2, TILE * sizeof(float));
        pipe.InitBuffer(inY, 2, TILE * sizeof(float));
        pipe.InitBuffer(out, 2, TILE * sizeof(float));
        for (uint64_t off = 0; off < end - begin; off += TILE) {
            const uint32_t count = static_cast<uint32_t>((end - begin - off) < TILE ? (end - begin - off) : TILE);
            LocalTensor<float> a = inX.AllocTensor<float>();
            LocalTensor<float> b = inY.AllocTensor<float>();
            DataCopyExtParams copy{1, count * uint32_t(sizeof(float)), 0, 0, 0};
            DataCopyPadExtParams<float> pad{true, 0, 0, 0.0f};
            DataCopyPad(a, x[off], copy, pad); DataCopyPad(b, y[off], copy, pad);
            inX.EnQue(a); inY.EnQue(b);
            a = inX.DeQue<float>(); b = inY.DeQue<float>();
            LocalTensor<float> result = out.AllocTensor<float>();
            asc_vf_call<difference_vf>(dim3(64), (__ubuf__ float*)result.GetPhyAddr(),
                (__ubuf__ float*)a.GetPhyAddr(), (__ubuf__ float*)b.GetPhyAddr(), count);
            out.EnQue(result); inX.FreeTensor(a); inY.FreeTensor(b);
            result = out.DeQue<float>(); DataCopyPad(z[off], result, copy); out.FreeTensor(result);
        }
    }
};
__global__ __aicore__ void difference_kernel(GM_ADDR a, GM_ADDR b, GM_ADDR c, uint64_t n) {
    KERNEL_TASK_TYPE_DEFAULT(KERNEL_TYPE_AIV_ONLY);
    DifferencePipeline pipeline; pipeline.Run(a,b,c,n);
}
extern "C" int32_t cairn_operator_launch(void* stream, void* const* args, uint64_t n) {
    difference_kernel<<<4, nullptr, stream>>>((GM_ADDR)args[0], (GM_ADDR)args[1], (GM_ADDR)args[2], n);
    return 0;
}
'''
for slug,source,inputs,math in [('queue-absolute',a,['x'],'std::fabs(x[i])'),('hybrid-absolute-difference',b,['x','y'],'std::fabs(x[i] - y[i])')]:
 id='exemplar-'+slug;directory=out/slug;(directory/'authored').mkdir(parents=True,exist_ok=True);(directory/'reference').mkdir(exist_ok=True)
 ref='#include <cmath>\n#include <cstdint>\nextern "C" int32_t cairn_operator_reference(void* const* args, uint64_t n) {\n'
 for i,name in enumerate(inputs):ref+=f'    const float* {name} = static_cast<const float*>(args[{i}]);\n'
 ref+=f'    float* z = static_cast<float*>(args[{len(inputs)}]);\n    for (uint64_t i=0; i<n; ++i) z[i] = {math};\n    return 0;\n}}\n'
 files={'authored/example.asc':source,'reference/example.cpp':ref}
 for path,text in files.items():(directory/path).write_text(text)
 definition={'schema_version':1,'target':{'architecture':'dav-3510','cann':'9.1.0-beta.1','soc':'ascend-950pr'},'interface':{'shape':'elementwise-contiguous','arguments':[{'name':name,'role':'input','element':'f32'} for name in inputs]+[{'name':'z','role':'output','element':'f32'}]},'subject':{'translation_units':['authored/example.asc'],'files':['authored/example.asc']},'reference':{'derivation':'independent','implementation':{'translation_units':['reference/example.cpp'],'files':['reference/example.cpp']}},'assertion':{'comparator':{'kind':'exact-bytes'},'allowance_provenance':'not-applicable'}}
 definition['measurement_plan']={'points':[{'elements':n,'warmups':1,'samples':3} for n in [1,7,4095,4096,4097,12305,98317]],'execution_budget':28,'input_byte_limit':67108864}
 (directory/'definition.json').write_text(json.dumps(definition,indent=2)+'\n')
 with (directory/'sources.tar.gz').open('wb') as output, gzip.GzipFile(fileobj=output,mode='wb',filename='',mtime=0) as zipped, tarfile.open(fileobj=zipped,mode='w') as tar:
  for path,text in sorted(files.items()):
   data=text.encode();info=tarfile.TarInfo(path);info.size=len(data);info.mode=0o644;tar.addfile(info,io.BytesIO(data))
 payload={'schema_version':1,'definition':definition,'files':files}
 (pack/'bodies'/id).write_text(json.dumps(payload,indent=2)+'\n')
 d={'id':id,'tier':'exemplar','key':{'subject':slug.replace('-',' ')+' executable example','attribute':'complete source and independent reference'},'statement':('A complete queue-based SIMD example for absolute value, showing two buffers per queue, block partitioning, exact-byte tail copies and balanced queue lifetimes.' if len(inputs)==1 else 'A complete hybrid example for elementwise absolute difference of two fp32 arrays: queue-managed GM-to-UB copies, a SIMT function over UB, and UB-to-GM output. This is an operator outside the migration evaluation set.')+' The body is a current-V1 executable recipe: definition plus all source files. Submit its sources and definition through target-class bring-up. Expected subject_disagreements=0 against the independent reference in the generated bring-up cases. A verification badge covers only the recorded comparison cases in the exact bound environment, not arbitrary shapes or performance.', 'boundary':'Ascend 950PR, dav-3510, CANN 9.1.0-beta.1 only. Four blocks and 256-element tiles illustrate mechanics; they are not tuned choices. Finite fp32 inputs; the reference uses independent host arithmetic. No claim about NaN payloads, signed-zero distinctions, arbitrary input ranges, or speed. Pack authorship grants no trust.','claim':{'kind':'correctness','reference':'independent'},'provenance':'Original builder-authored mechanism example, 2026-09-16; API forms from the pinned asc-devkit documentation and headers. No migration candidate or evaluation fixture reused. Verification is derived by the deployment, never declared by this pack.','applies_to':[{'dimension':name,'comparator':{'kind':'is','value':value}} for name,value in sorted(definition['target'].items())],'symptoms':[],'topics':['arch35.porting','sync.intra-core'],'stages':[],'anchors':[{'label':'subject_disagreements','kind':{'kind':'identifier'},'expected':'subject_disagreements=0'}],'lineage':None,'body':None}
 (pack/'entries'/f'{id}.json').write_text(json.dumps(d,indent=2)+'\n')
subprocess.run([str(cli),'pack','seal',str(pack)],check=True)
print('two examples authored and sealed; no execution verdict claimed')
