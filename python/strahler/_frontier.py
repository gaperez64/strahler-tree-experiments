"""Replay host selections and per-player failure certificates on each residual."""
from collections import deque
from functools import lru_cache
from itertools import takewhile
import math
import sys

if __package__:
    from ._parameter_order import ratio_order, table_schedule
else:  # Standalone notebook bundle.
    from _parameter_order import ratio_order, table_schedule


def host_options(command):
    args = takewhile(lambda arg: arg != '--', map(str, command))
    return {key: value for key, _, value in (arg.partition('=') for arg in args if arg.startswith('--'))}


def ad_host_caps(command):
    options = host_options(command)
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
    def __init__(self, heights, t_full, command, *, pm=False, legacy_trace=False):
        self.pm = pm
        self.legacy_trace = legacy_trace
        self.heights = heights
        self.t_full = t_full
        self.k_cap, self.leaf_limit = ad_host_caps(command)
        if pm:
            self.leaf_limit = None
        options = host_options(command)
        self.start = (int(options.get('--start-k', 1)), min(int(options.get('--start-t', 0)), t_full))
        self.order = options.get('--search', 'pm-default' if pm else 'lexicographic')
        self.shaving = '--iter-shave' in options
        self.schedule = None
        self.repeat = False
        self.previous = None
        self.probe = None
        self.pruning = '--failed-frontier' in options
        self.gate = '--salvage-gate' in options
        self.decision = None
        self.reset()

    def reset(self):
        self.failed = [set(), set()]

    @property
    def cap(self):
        if self.order == 'pm-default':
            return min(self.heights[1] - int(self.shaving), self.t_full + 2)
        return min(max(self.heights), self.k_cap, self.t_full + 1)

    def fits(self, k, t):
        return (type(k) is int and type(t) is int and
                self.start <= (k, t) and 1 <= k <= self.cap and
                0 <= t <= max(int(self.order == 'pm-default'), self.t_full) < 64 and
                all(host_fits((min(k, h), t), h, self.leaf_limit) for h in self.heights))

    def _schedule(self):
        height = max(self.heights)
        cap = self.cap
        if self.order == 'pm-default':
            pairs = ratio_order(cap, max(1, self.t_full))
        elif self.order == 'ratio':
            pairs = ratio_order(cap, self.t_full) if self.t_full else ()
        elif self.order in ('lexicographic', 'skip-chain'):
            pairs = ((k, t) for k in range(1, cap + 1) for t in range(self.t_full + 1)
                     if self.order != 'skip-chain' or (k, t) == (1, 0)
                     or (k >= 2 and (k, t) != (2, 0)))
        else:
            order = 'skip-chain-tab' if self.order.startswith('skip-chain-scc') else self.order
            pairs = table_schedule(order, height, cap, self.t_full)
        return deque(pair for pair in pairs if pair >= self.start)

    def visit(self, k, t, *, skipped=False, productive=False):
        pair = k, t
        if self.schedule is None:
            self.schedule = self._schedule()
        if self.order.endswith('tab') or self.order == 'table' or self.order.startswith('skip-chain-scc'):
            while self.schedule and not self.fits(*self.schedule[0]):
                self.schedule.popleft()
        if self.repeat and (pair != self.previous or skipped):
            raise ValueError('Invalid round history: frontier skip or attempt after productive round')
        if not self.repeat:
            if self.schedule and pair == self.schedule[0]:
                self.schedule.popleft()
            elif (self.legacy_trace and self.order == 'skip-chain-scc'
                  and self.previous == (1, 0) and self.probe is None and self.decision is None
                  and pair != self.previous and any(
                      pair == (min(r, self.cap), min(r - 1, self.t_full)) for r in range(2, 8))):
                # Legacy raw traces identify the probe by its lifted or certified-skipped pair.
                self.probe = pair
                if pair in self.schedule:
                    self.schedule.remove(pair)
            else:
                raise ValueError('Invalid round history: frontier skip or attempt out of order')
        self.previous = pair
        self.repeat = productive

    def record(self, player, k, t):
        self.failed[player].add((min(k, self.heights[player]), t))

    def contains_side(self, player, k, t):
        k = min(k, self.heights[player])
        return any(self.embeds(k, t, K, T) for K, T in self.failed[player])

    def embeds(self, k, t, K, T):
        return (k == 1 or t == 0 or (k == K and t <= T) or
                (k < K and t + k - 1 <= T) or (k <= K and T == self.t_full))

    def contains(self, k, t):
        return self.fits(k, t) and all(self.contains_side(p, k, t) for p in (0, 1))

    def check_decision(self, decision):
        if self.order not in ('skip-chain-scc', 'skip-chain-scc-attractor'):
            raise ValueError('Invalid round history: unexpected SCC decision')
        check_probe_fields(decision, self.pm)
        cap = self.cap
        rank = decision['scc_attractor_rank' if self.order.endswith('-attractor') else 'scc_raw_rank']
        candidate = [min(rank, cap), min(rank - 1, self.t_full)] if rank >= 2 else None
        reason = None
        credit = [0, 0] if self.pm else None
        if not candidate:
            reason = 'rank_below_two'
        else:
            K, T = candidate
            if self.pm:
                # Only (1,0) has been visited at the chain stall. All positive table pairs are untried.
                for p, h in enumerate(self.heights):
                    credit[p] = sum((min(k, h), t) != (min(K, h), T) and not self.contains_side(p, k, t)
                                    and self.embeds(min(k, h), t, min(K, h), T)
                                    for k in range(2, cap + 1) for t in range(1, self.t_full + 1))
            if candidate == [1, 0]:
                reason = 'already_tried'
            elif not self.fits(K, T):
                reason = 'leaf_budget'
            elif self.gate and self.contains(K, T):
                reason = 'already_certified'
            elif self.gate and not any(credit):
                reason = 'zero_credit'
        if ((candidate, None if reason else candidate, reason, credit) !=
                tuple(decision[key] for key in PROBE_FIELDS)):
            raise ValueError('Invalid round history: inconsistent SCC decision')
        self.decision = decision
        if reason is None and self.schedule is not None:
            self.insert_probe(candidate)

    def insert_probe(self, candidate):
        pair = tuple(candidate)
        if pair in self.schedule:
            self.schedule.remove(pair)
        self.schedule.appendleft(pair)
        self.probe = pair


PROBE_FIELDS = ('scc_probe_candidate', 'scc_probe_selected', 'scc_probe_rejection_reason',
                'scc_probe_salvage_credit')
ESTIMATES = {'scc_raw_rank', 'scc_attractor_rank', 'scc_raw_truncated', 'scc_attractor_truncated'}
DECISION_FIELDS = {*PROBE_FIELDS, 'scc_prepass_seconds'}


def check_probe_fields(row, pm):
    if not isinstance(row, dict) or not (DECISION_FIELDS | ESTIMATES <= row.keys()):
        raise ValueError('Invalid round history: incomplete SCC decision')
    for mode in ('raw', 'attractor'):
        rank, truncated = row[f'scc_{mode}_rank'], row[f'scc_{mode}_truncated']
        if type(rank) is not int or not 1 <= rank <= 7 or type(truncated) is not bool or (rank == 7 and not truncated):
            raise ValueError('Invalid SCC rank report')
    for key in PROBE_FIELDS[:2]:
        pair = row[key]
        if pair is not None and (not isinstance(pair, list) or len(pair) != 2 or
                                 any(type(n) is not int or n < 0 for n in pair) or not pair[0]):
            raise ValueError('Invalid SCC probe pair')
    seconds, credit = row['scc_prepass_seconds'], row['scc_probe_salvage_credit']
    if (type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds < 0 or
            (pm and (not isinstance(credit, list) or len(credit) != 2 or
                     any(type(n) is not int or n < 0 for n in credit))) or
            (not pm and credit is not None)):
        raise ValueError('Invalid SCC probe diagnostics')


_NO_RANK_REPORT = object()  # A legacy rank report explicitly gives either a pair or None.


def check_skips(attempts, skips, heights, t_full, command, *, shaving, pm=False, decision=None,
                legacy_probe=_NO_RANK_REPORT, complete=False, finished=True):
    """Each completed attempt gives (k, t, Even won any, Odd won any)."""
    frontier = FailedFrontier(heights, t_full, command, pm=pm)
    if skips and not frontier.pruning:
        raise ValueError('Invalid round history: unexpected frontier skips')
    needs_decision = (frontier.order == 'skip-chain-scc-attractor' or
                      (frontier.order == 'skip-chain-scc' and frontier.pruning and legacy_probe is _NO_RANK_REPORT))
    known_empty = [None, None]
    certified = reused = 0
    pending = iter(skips)
    skip = next(pending, None)
    for index, (k, t, even, odd) in enumerate(attempts, 1):
        if not frontier.fits(k, t) or type(even) is not bool or type(odd) is not bool:
            raise ValueError('Invalid round history: invalid frontier attempt')
        frontier.visit(k, t, productive=shaving and frontier.order != 'pm-default' and (even or odd))
        for p, won in enumerate((even, odd)):
            host = (k if pm else min(k, heights[p])), t
            if won and host == known_empty[p]:
                raise ValueError('Invalid round history: productive known-empty pass')
            if not won:
                # Even may have just shaved the entire residual before Odd's pass.
                empty_domain = pm and shaving and complete and index == len(attempts) and p == 1 and even
                if host == known_empty[p]:
                    reused += 1
                elif not empty_domain:
                    frontier.record(p, k, t)
                    certified += 1
            if pm and shaving and won:
                frontier.reset()
            if shaving:
                known_empty[p] = None if won else host
        if not pm and shaving and (even or odd):
            frontier.reset()
        if (k, t) == (1, 0) and not (even or odd):
            if decision is not None:
                frontier.check_decision(decision)
            elif needs_decision and (finished or index < len(attempts) or skip is not None):
                raise ValueError('Invalid round history: missing SCC decision')
            elif legacy_probe is not _NO_RANK_REPORT and legacy_probe is not None:
                frontier.insert_probe(legacy_probe)
        while skip is not None and skip['after'] == index:
            if type(skip['after']) is not int or not frontier.contains(*skip['pair']):
                raise ValueError('Invalid round history: uncertified frontier skip')
            frontier.visit(*skip['pair'], skipped=True)
            skip = next(pending, None)
    if decision is not None and frontier.decision is None:
        raise ValueError('Invalid round history: SCC decision without a stalled chain')
    if skip is not None:
        raise ValueError('Invalid round history: frontier skip position')
    return certified, reused
