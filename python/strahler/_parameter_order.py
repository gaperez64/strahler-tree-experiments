"""Native host search orders, shared by replay and benchmark tools."""
from functools import lru_cache


def ratio_order(k_max, t_max):
    """The native bounded integer-ratio heap, including its tie behavior."""
    heap, seen, result = [], set(), []

    def ratio(pair):
        return max(pair) // min(pair)

    def push(pair):
        if pair in seen:
            return
        seen.add(pair)
        hole = len(heap)
        heap.append(pair)
        while hole:
            parent = (hole - 1) // 2
            if ratio(heap[parent]) <= ratio(pair):
                break
            heap[hole] = heap[parent]
            hole = parent
        heap[hole] = pair

    push((1, 1))
    while heap:
        pair, last = heap[0], heap.pop()
        if heap:
            hole = 0
            while 2 * hole + 1 < len(heap):
                child = 2 * hole + 1
                if child + 1 < len(heap) and ratio(heap[child + 1]) <= ratio(heap[child]):
                    child += 1
                heap[hole] = heap[child]
                hole = child
            while hole:
                parent = (hole - 1) // 2
                if ratio(heap[parent]) <= ratio(last):
                    break
                heap[hole] = heap[parent]
                hole = parent
            heap[hole] = last
        result.append(pair)
        k, t = pair
        if k < k_max:
            push((k + 1, t))
        if t < t_max:
            push((k, t + 1))
    return result


def monotone_prefix(order, k_max, t_max):
    """Greedy nested prefix, generated once for each table and cap."""
    result = [(1, 0)]
    for k, t in order:
        if k > k_max or t > t_max or k == 1 or t == 0:
            continue
        old_k, old_t = result[-1]
        if old_k == 1 or (k == old_k and t > old_t) or (k > old_k and t >= old_t + old_k - 1):
            result.append((k, t))
    return result


@lru_cache(maxsize=None)
def host_size(k, t, height, nodes=True):
    """Count nodes or leaves without materializing either U or its V forest."""
    previous = {}
    for h in range(1, height + 1):
        current = {}
        for a in range(1, min(h, k) + 1):
            # Descendants in V are two copies of the previous forest and a middle U.
            forest = h - 1 if nodes else 1
            for b in range(t + 1):
                if a == 1 or b == 0:
                    current[a, b] = h if nodes else 1
                else:
                    forest = 2 * forest + previous[a - 1, b]
                    current[a, b] = (forest + int(nodes) if a == h else
                                     2 * forest + previous[a, b] + int(nodes))
        previous = current
    return previous[k, t]


@lru_cache(maxsize=None)
def table_schedule(order, height, k_max, t_max):
    table_k = min(6, height, k_max) if height <= 1000 else 0
    cells = [(k, t) for k in range(1, table_k + 1)
             for t in range(min(6, t_max) + 1)]
    cells.sort(key=lambda p: (host_size(*p, height, nodes=False), *p))
    prefix = (cells + [(k, 0) for k in range(table_k + 1, k_max + 1)] if order == 'table' else
              monotone_prefix(cells, k_max, t_max))
    tail = ratio_order(k_max, t_max) if t_max else []
    if order == 'skip-chain-tab':
        tail = [pair for pair in tail if pair[0] > 1]
    return list(dict.fromkeys([*prefix, *tail]))
