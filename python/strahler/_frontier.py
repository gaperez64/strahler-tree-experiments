"""Replay the two AD failed-host frontiers on their original host domain."""
from functools import lru_cache
from itertools import takewhile
import sys


def _host_options(command):
    args = takewhile(lambda arg: arg != '--', map(str, command))
    return dict(arg.split('=', 1) for arg in args if '=' in arg)


def ad_host_caps(command):
    options = _host_options(command)
    leaves = int(options.get('--max-host-leaves', 1_000_000))
    # SIZE_MAX disables the leaf check. Other limits reject saturated unsigned counts.
    return (int(options.get('--tree-k', sys.maxsize)),
            None if leaves == 2 * sys.maxsize + 1 else min(leaves, 2**32 - 2))


def host_fits(pair, height, limit):
    return _host_fits(*pair, height, limit)


@lru_cache(maxsize=1024)
def _host_fits(k, t, height, limit):
    """Stop the U/V leaf recurrence once the taller player's host exceeds the limit."""
    if limit is None or k == 1 or t == 0:
        return limit is None or limit >= 1
    previous = {}
    for h in range(1, height + 1):
        current = {}
        for rank in range(1, min(h, k) + 1):
            forest = 1
            for budget in range(t + 1):
                leaves = 1
                if rank > 1 and budget:
                    forest = 2 * forest + previous[rank - 1, budget]
                    leaves = forest if rank == h else 2 * forest + previous[rank, budget]
                current[rank, budget] = leaves
        if h >= k and current[k, t] > limit:
            return False
        previous = current
    return True


class FailedFrontier:
    def __init__(self, heights, t_full, command):
        self.heights = heights
        self.t_full = t_full
        self.k_cap, self.leaf_limit = ad_host_caps(command)
        options = _host_options(command)
        self.start = (int(options.get('--start-k', 1)), min(int(options.get('--start-t', 0)), t_full))
        self.reset()

    def reset(self):
        self.failed = [set(), set()]

    def fits(self, k, t):
        height = max(self.heights)
        return (type(k) is int and type(t) is int and
                self.start <= (k, t) and 1 <= k <= min(height, self.k_cap, self.t_full + 1) and
                0 <= t <= self.t_full < 64 and
                all(host_fits((min(k, h), t), h, self.leaf_limit) for h in self.heights))

    def record(self, player, k, t):
        self.failed[player].add((min(k, self.heights[player]), t))

    def contains(self, k, t):
        if not self.fits(k, t):
            return False
        for height, failed in zip(self.heights, self.failed):
            rank = min(k, height)
            if not any(rank == 1 or t == 0 or
                       (rank == K and t <= T) or (rank < K and t + rank - 1 <= T) or
                       (rank <= K and T == self.t_full) for K, T in failed):
                return False
        return True


def check_skips(attempts, skips, heights, t_full, command, *, shaving):
    """Each completed attempt gives (k, t, Even won any, Odd won any)."""
    frontier = FailedFrontier(heights, t_full, command)
    known_empty = [None, None]
    pending = iter(skips)
    skip = next(pending, None)
    for index, (k, t, even, odd) in enumerate(attempts, 1):
        if not frontier.fits(k, t) or type(even) is not bool or type(odd) is not bool:
            raise ValueError('Invalid round history: invalid frontier attempt')
        for p, won in enumerate((even, odd)):
            host = min(k, heights[p]), t
            if won and host == known_empty[p]:
                raise ValueError('Invalid round history: productive known-empty pass')
            if not won and host != known_empty[p]:
                frontier.record(p, k, t)
            if shaving:
                known_empty[p] = None if won else host
        if shaving and (even or odd):
            frontier.reset()
        while skip is not None and skip['after'] == index:
            if type(skip['after']) is not int or not frontier.contains(*skip['pair']):
                raise ValueError('Invalid round history: uncertified frontier skip')
            skip = next(pending, None)
    if skip is not None:
        raise ValueError('Invalid round history: frontier skip position')
