/* Atomic updates for the RTSS shared-memory header on Windows x64. */
#ifdef _MSC_VER
#include <intrin.h>
typedef long word;
#define RTSS_EXPORT __declspec(dllexport)
#else
#include <stdint.h>
typedef int32_t word;
#define RTSS_EXPORT __attribute__((ms_abi))
#endif

RTSS_EXPORT int try_lock(volatile word *busy)
{
#ifdef _MSC_VER
    return !(_InterlockedOr(busy, 1) & 1);
#else
    return !(__atomic_fetch_or(busy, 1, __ATOMIC_ACQUIRE) & 1);
#endif
}

RTSS_EXPORT void unlock(volatile word *busy)
{
#ifdef _MSC_VER
    _InterlockedAnd(busy, ~1L);
#else
    __atomic_fetch_and(busy, ~1, __ATOMIC_RELEASE);
#endif
}

RTSS_EXPORT void advance(volatile word *frame)
{
#ifdef _MSC_VER
    _InterlockedIncrement(frame);
#else
    __atomic_fetch_add(frame, 1, __ATOMIC_RELAXED);
#endif
}
