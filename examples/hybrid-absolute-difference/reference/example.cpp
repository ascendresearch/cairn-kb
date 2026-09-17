#include <cmath>
#include <cstdint>
extern "C" int32_t cairn_operator_reference(void* const* args, uint64_t n) {
    const float* x = static_cast<const float*>(args[0]);
    const float* y = static_cast<const float*>(args[1]);
    float* z = static_cast<float*>(args[2]);
    for (uint64_t i=0; i<n; ++i) z[i] = std::fabs(x[i] - y[i]);
    return 0;
}
