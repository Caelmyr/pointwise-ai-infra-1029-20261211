from time import perf_counter_ns
import tracemalloc


def observe(operation, passes, positions):
    if not 1 <= passes <= 30:
        raise ValueError('expected 1 to 30 passes')
    marks = []
    tracemalloc.start()
    try:
        for _ in range(passes):
            start = perf_counter_ns()
            last = operation()
            marks.append(perf_counter_ns()-start)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    marks.sort()
    return {
        'positions': positions, 'passes': passes, 'peak_bytes': peak,
        'positions_per_second': positions*passes*1e9/max(1,sum(marks)),
        'p95_ms':marks[(95*passes+99)//100-1]/1e6,
        'last':last,
    }
