"""Replay borrowed-set and label events without using result trees as state."""

from collections import deque

from ._frontier import FailedFrontier, host_options


def vertices(node, side=True):
    if node is None:
        return set()
    return (set(node['H']) | set(node['T']) |
            (set(node['S']) if side else set()) |
            set().union(*(vertices(c) for c in node['children'])))


class _FrontierReplay:
    """Check each skipped host against completed passes on the current residual."""

    def __init__(self, command, legacy_scc_rank):
        self.command = command
        self.legacy_scc_rank = legacy_scc_rank
        self.shaving = '--iter-shave' in host_options(command)
        self.frontier = None
        self.heights = [0, 0]
        self.empty = [None, None]
        self.reused = [False, False]
        self.certified = self.known = 0
        self.stalled_chain = False
        self.k = self.t = self.t_full = self.residual_size = 0

    def pending_probe(self, observed=None):
        frontier = self.frontier
        if frontier.previous != (1, 0) or frontier.repeat:
            return None
        if frontier.decision is not None:
            return frontier.decision['scc_probe_selected']
        if frontier.order != 'skip-chain-scc':
            return None
        if self.legacy_scc_rank is not None:
            candidate = frontier.probe_candidate(self.legacy_scc_rank)
        elif frontier.pruning:
            raise ValueError('Invalid round history: missing SCC decision or legacy scc-rank report')
        elif observed is not None and any(observed == frontier.probe_candidate(r) for r in range(2, 8)):
            # Plain raw traces without stats only record the lifted probe.
            candidate = observed
        else:
            return None
        if candidate and candidate != [1, 0] and frontier.fits(*candidate):
            return candidate
        return None

    def visit(self, k, t, *, skipped=False, productive=False):
        if self.frontier.decision is None:
            candidate = self.pending_probe([k, t])
            if candidate is not None:
                self.frontier.insert_probe(candidate)
        self.frontier.visit(k, t, skipped=skipped, productive=productive)

    def phase(self, event, levels):
        phase = event['phase']
        player = event['player']
        if phase == 'preprocessed':
            self.residual_size = len(event['vertices'])
            self.t_full = self.residual_size.bit_length() - 1
            self.frontier = FailedFrontier(self.heights, self.t_full, self.command)
        elif phase == 'k_raised':
            self.k = event['value']
        elif phase == 't_raised':
            self.t = event['value']
            self.reused = [False, False]
            self.empty = [None, None]
        elif phase == 'known_empty':
            self.reused[player] = True
        elif phase == 'dominion_certified':
            self.heights[player] = (levels[player][()] - player) // 2 + 1
            self.empty[player] = not event['vertices']
            if player == 1:
                assert self.empty[0] is not None and self.frontier.fits(self.k, self.t), event
                self.visit(self.k, self.t, productive=self.shaving and not all(self.empty))
                if (self.k, self.t) == (1, 0) and all(self.empty):
                    self.stalled_chain = True
                self.known += sum(self.reused)
                for p in (0, 1):
                    if self.empty[p] and not self.reused[p]:
                        self.frontier.record(p, self.k, self.t)
                        self.certified += 1
        elif phase == 'shave_applied' and self.residual_size != len(event['vertices']):
            self.residual_size = len(event['vertices'])
            self.frontier.reset()
        elif phase == 'scc_probe':
            assert self.frontier.previous == (1, 0) and not self.frontier.repeat and self.frontier.decision is None
            self.frontier.check_decision(event['probe'])
            if self.legacy_scc_rank is not None:
                assert event['probe']['scc_raw_rank'] == self.legacy_scc_rank, 'SCC decision disagrees with companion rank'
        elif phase == 'frontier_skipped':
            assert self.frontier.pruning and self.frontier.contains(*event['round_pair']), event
            self.visit(*event['round_pair'], skipped=True)


class Replay:
    def __init__(self, *, legacy_scc_rank=None):
        """Stage-2 frontier traces record the raw rank only in the companion stats."""
        if legacy_scc_rank is not None and (type(legacy_scc_rank) is not int or not 1 <= legacy_scc_rank <= 7):
            raise ValueError('Invalid legacy SCC rank')
        self.legacy_scc_rank = legacy_scc_rank
        self.nodes = [{}, {}]
        self.labels = [None, None]
        self.levels = [{}, {}]
        self.shaves = []
        self.scc_probe = False
        self.frontier = None
        self.frontier_skips = []
        # Two raises describe an SCC round. A third suffices to detect extras.
        self.round_parameters = deque(maxlen=3)
        self.step = 0

    def tree(self, player, root=(), domain=None, candidate=False):
        if self.labels[player] is None:
            def visit(path):
                node = self.nodes[player].get(path)
                if node is None:
                    return None
                return {**{k: sorted(node[k]) for k in 'HTS'}, 'h': node['h'],
                        'children': [visit(path + (i,))
                                     for i in range(node['children'])]}
            return visit(root)
        if domain is not None and not domain:
            return None
        parts = {}
        for vertex, (path, part, h) in self.labels[player].items():
            if domain is not None and vertex not in domain:
                continue
            if path[:len(root)] != root:
                continue
            for depth in range(len(root), len(path) + 1):
                prefix = path[:depth]
                parts.setdefault(prefix, {'h': h + 2 * (len(path) - depth),
                                           'H': [], 'T': [], 'S': []})
            parts[path][part].append(vertex)
        if candidate:
            parts.setdefault(root, {'h': self.levels[player][root],
                                    'H': [], 'T': [], 'S': []})

        def visit(path):
            if path not in parts:
                return (dict(h=parts[path[:-1]]['h'] - 2, H=[], T=[], S=[], children=[])
                        if candidate else None)
            node = parts[path]
            indices = [p[-1] for p in sorted(parts)
                       if len(p) == len(path) + 1 and p[:-1] == path]
            if candidate:
                # Checker paths must retain gaps in the occupied host children.
                indices = range(max(indices, default=-1) + 1)
            node = {**{k: sorted(node[k]) for k in 'HTS'}, 'h': node['h'],
                    'children': [visit(path + (i,)) for i in indices]}
            return node
        return visit(root)

    def materialized(self, player):
        """Root TOP lies outside the certified dominion, but stays in replay."""
        node = self.tree(player)
        if self.labels[player] is not None and node is not None:
            node['S'] = []
            if not vertices(node, False):
                return None
        return node

    def apply(self, event):
        kind = event['event']
        if kind == 'header':
            assert event['schema'] == 'strahler-trace/1'
            options = host_options(event.get('options', ()))
            self.scc_probe = options.get('--search') in ('skip-chain-scc', 'skip-chain-scc-attractor')
            if self.scc_probe or '--failed-frontier' in options:
                self.frontier = _FrontierReplay(event['options'], self.legacy_scc_rank)
            return
        assert event['step'] == self.step + 1, event
        self.step = event['step']
        player = event.get('player', 0)
        path = tuple(event.get('path', ()))
        if kind == 'phase':
            if self.frontier is not None:
                try:
                    self.frontier.phase(event, self.levels)
                except ValueError as error:
                    raise AssertionError(f"invalid iteration_done or frontier history: {error}") from error
            if event['phase'] in ('k_raised', 't_raised'):
                self.round_parameters.append((event['phase'], event['value']))
            elif event['phase'] == 'frontier_skipped':
                assert self.frontier is not None, event
                self.frontier_skips.append(tuple(event['round_pair']))
                self.round_parameters.clear()
                self.nodes = [{}, {}]
                self.labels = [None, None]
                self.levels = [{}, {}]
            elif event['phase'] == 'iteration_done':
                assert not self.scc_probe or 'round_pair' in event, event
                if 'round_pair' in event:
                    k, t = event['round_pair']
                    assert list(self.round_parameters) == [('k_raised', k), ('t_raised', t)], event
                self.round_parameters.clear()
            elif event['phase'] == 'labels_reset':
                self.labels[player] = {}
                self.levels[player] = {}
            elif event['phase'] == 'discard':
                self.nodes[player] = {p: n for p, n in self.nodes[player].items()
                                      if p[:len(path)] != path}
            elif event['phase'] == 'shave_applied':
                actual = [self.materialized(p) for p in range(2)]
                assert actual == event['result']['trees'], (actual, event)
                self.shaves.append(actual)
                self.nodes = [{}, {}]
                self.labels = [None, None]
                self.levels = [{}, {}]
        elif kind == 'set':
            self.labels[player] = None
            node = self.nodes[player].setdefault(
                path, {'H': set(), 'T': set(), 'S': set()})
            node.update(h=event['h'], children=event['children'])
            node[event['part']] = set(event['vertices'])
            for child in list(self.nodes[player]):
                if (len(child) > len(path) and child[:len(path)] == path and
                        child[len(path)] >= event['children']):
                    del self.nodes[player][child]
        elif kind == 'move':
            moved = set(event['vertices'])
            self.nodes[player][path][event['part']] -= moved
            self.nodes[player][tuple(event['to_path'])][event['to_part']] |= moved
        elif kind == 'labels':
            assert self.labels[player] is not None, event
            self.labels[player][event['vertex']] = path, event['part'], event['h']
            for depth in range(len(path) + 1):
                self.levels[player][path[:depth]] = event['h'] + 2 * (len(path) - depth)
        elif kind == 'result':
            if self.scc_probe and self.frontier.stalled_chain:
                frontier = self.frontier.frontier
                if (frontier.order.endswith('-attractor') or 'certified_empty_passes' in event or
                        (frontier.pruning and self.legacy_scc_rank is None)):
                    assert frontier.decision is not None, 'missing SCC decision'
                assert self.frontier.pending_probe() is None, 'missing SCC probe visit before result'
            if 'certified_empty_passes' in event:
                assert self.frontier is not None, event
                for field, expected in (('certified_empty_passes', self.frontier.certified),
                                        ('known_empty_passes', self.frontier.known),
                                        ('frontier_skipped_pairs', len(self.frontier_skips)),
                                        ('frontier_skipped_player_passes', 2 * len(self.frontier_skips))):
                    assert type(event[field]) is int and event[field] == expected, event
            assert not (self.scc_probe and self.round_parameters), 'missing iteration_done before result'
            actual = [self.materialized(p) for p in range(2)]
            assert actual == event['result']['trees'], (actual, event['result']['trees'])
            assert self.shaves == [s['certified']['trees']
                                    for s in event['result']['shaves']]


def check_input(event, node):
    """The tiny C checker accepts a preorder tree, using external vertex IDs."""
    def ids(values):
        return f'{len(values)} ' + ' '.join(map(str, sorted(values))) + ' '

    def encode(current):
        if current is None:
            return '0 '
        output = f"1 {current['h']} " + ids(set(current['H']) | set(current['T']))
        output += f"{len(current['children'])} "
        for child in current['children']:
            output += ids(vertices(child, False)) + ids(vertices(child)) + encode(child)
        return output
    return f"{event['player']} " + ids(event['subgame']) + encode(node) + '\n'
