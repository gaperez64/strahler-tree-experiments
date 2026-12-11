"""Dependency-free checker for the three tree document schemas in developing.md."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from strahler._frontier import check_skips, host_options


def natural(value):
    assert type(value) is int and value >= 0, value


def ids(value):
    assert isinstance(value, list)
    for vertex in value:
        natural(vertex)
    assert value == sorted(set(value)), value


def pair(value, check):
    assert isinstance(value, list) and len(value) == 2
    for item in value:
        check(item)


def decomposition(node):
    if node is None:
        return
    assert list(node) == ['h', 'H', 'T', 'S', 'children'], node
    natural(node['h'])
    for part in 'HTS':
        ids(node[part])
    assert isinstance(node['children'], list)
    for child in node['children']:
        assert child is not None
        decomposition(child)


def result(value):
    assert type(value['complete']) is bool
    pair(value['regions'], ids)
    ids(value['unresolved'])
    pair(value['trees'], decomposition)
    assert isinstance(value['shaves'], list)
    for shave in value['shaves']:
        assert list(shave) == ['certified', 'attracted']
        assert list(shave['certified']) == ['complete', 'regions', 'unresolved', 'trees', 'shaves']
        result(shave['certified'])
        pair(shave['attracted'], ids)


def prefix(node, measures=False):
    if node is None:
        return
    assert list(node) == (['priority', 'vertices', 'children'] if measures else ['children'])
    assert isinstance(node['children'], list)
    if measures:
        if node['children']:
            natural(node['priority'])
            assert node['vertices'] is None
        else:
            assert node['priority'] is None
            ids(node['vertices'])
    for branch in node['children']:
        assert list(branch) == ['label', 'node']
        assert isinstance(branch['label'], str) and set(branch['label']) <= set('01')
        assert branch['node'] is not None
        prefix(branch['node'], measures)


def metrics(value):
    assert list(value) == ['trees', 'shaves']
    def check(item):
        if item is None:
            return
        assert list(item) == ['nodes', 'leaves', 'internal_nodes', 'height', 'width',
                              'max_arity', 'mean_internal_arity', 'branching_nodes',
                              'min_leaf_depth', 'mean_leaf_depth', 'strahler']
        for name, number in item.items():
            if name.startswith('mean_'):
                assert type(number) in (int, float) and number >= 0
            else:
                natural(number)
    pair(value['trees'], check)
    for shave in value['shaves']:
        metrics(shave)


def frontier_history(value, options):
    skips, rounds = value.get('frontier_skips', []), value['round_pairs']
    assert isinstance(skips, list)
    for skip in skips:
        assert set(skip) == {'pair', 'after'}
        pair(skip['pair'], natural)
        natural(skip['after'])
    shaving = '--iter-shave' in options
    if shaving:
        assert 'frontier_attempts' not in value
        results = [s['certified'] for s in value['shaves']]
        if len(results) < len(rounds):
            results.append(value)
        assert len(results) == len(rounds)
        attempts = [(*host, *map(bool, r['regions'])) for host, r in zip(rounds, results)]
    else:
        attempts = value.get('frontier_attempts', [])
        assert isinstance(attempts, list)
    if not (attempts or skips):
        assert 'scc_decision' not in value
        return
    n = value['game']['vertices'] - sum(map(len, value['initial_won']))
    heights = [p['H'] for p in value['parameters']]
    try:
        check_skips(attempts, skips, heights, n.bit_length() - 1, options, shaving=shaving,
                    decision=value.get('scc_decision'))
    except ValueError as error:
        raise AssertionError(str(error)) from error
    terminal_skip = skips and skips[-1]['after'] == len(attempts)
    assert not (terminal_skip and value['complete'])
    if not shaving:
        terminal = skips[-1]['pair'] if terminal_skip else attempts[-1][:2]
        assert rounds == [terminal]


def document(value):
    try:
        _check_document(value)
    except KeyError as error:
        raise AssertionError(f'Missing required JSON field {error.args[0]!r}') from error


def _check_document(value):
    assert isinstance(value, dict)
    assert list(value)[:4] == ['schema', 'version', 'algorithm', 'options']
    assert isinstance(value['version'], str) and value['version']
    assert isinstance(value['algorithm'], str) and value['algorithm']
    assert isinstance(value['options'], list) and all(isinstance(x, str) for x in value['options'])
    if 'game' in value:
        assert list(value['game']) == ['vertices', 'edges', 'priorities']
        natural(value['game']['vertices'])
        natural(value['game']['edges'])
        ids(value['game']['priorities'])
    if value['schema'] == 'strahler-decomp/1':
        fields = ['game', 'initial_won', 'complete', 'regions', 'unresolved', 'trees',
                  'shaves', 'metrics', 'parameters', 'budget_exhausted']
        options = value['options']
        if '--' in options:
            options = options[:options.index('--')]
        if '--failed-frontier' in options:
            if 'frontier_attempts' in value:
                fields.insert(-1, 'frontier_attempts')
            fields.insert(-1, 'frontier_skips')
        if ('--failed-frontier' in options or host_options(options).get('--search') == 'skip-chain-scc-attractor'
                or 'scc_decision' in value):
            frontier_history(value, options)
        if 'round_pairs' in value:
            fields.insert(-1, 'round_pairs')
            assert isinstance(value['round_pairs'], list)
            for attempt in value['round_pairs']:
                pair(attempt, natural)
                assert attempt[0] >= 1
        if 'scc_decision' in value:
            assert isinstance(value['scc_decision'], dict)
            fields.insert(-1, 'scc_decision')
        assert list(value)[4:] == fields
        pair(value['initial_won'], ids)
        result(value)
        metrics(value['metrics'])
        def parameters(item):
            assert isinstance(item, dict)
            assert set(item) <= {'H', 'K', 't', 'arity'}
            for number in item.values():
                natural(number)
        pair(value['parameters'], parameters)
        assert type(value['budget_exhausted']) is bool
    elif value['schema'] == 'strahler-tree/1':
        assert list(value)[4:] == ['parameters', 'tree']
        assert list(value['parameters']) == ['k', 'h', 't']
        for number in value['parameters'].values():
            natural(number)
        assert 1 <= value['parameters']['k'] <= value['parameters']['h']
        assert value['tree'] is not None
        prefix(value['tree'])
    else:
        assert value['schema'] == 'strahler-pm/1'
        if 'game' not in value:
            assert list(value)[4:] == ['tree'] and value['tree'] is not None
            prefix(value['tree'])
        else:
            fields = ['game', 'rounds']
            options = host_options(value['options'])
            probe_order = options.get('--search') == 'skip-chain-scc-attractor'
            assert '--salvage-gate' not in options or probe_order
            rounds = value['rounds']
            recorded = '--failed-frontier' in options or (probe_order and options.get('--player', 'both') != 'both')
            if recorded or probe_order:
                trees = rounds[0]['trees']
                active = (value['game']['vertices'] - sum(len(tree['shaved']) for tree in trees)
                          if all(trees) else None)
                if recorded:
                    fields += ['schedule_bounds', 'frontier_attempts', 'frontier_skips', 'certified_empty_passes',
                               'frontier_skipped_pairs', 'frontier_skipped_player_passes', 'known_empty_passes']
                    even, t, odd = value['schedule_bounds']
                    skips, attempts = value['frontier_skips'], value['frontier_attempts']
                    assert value['frontier_skipped_pairs'] == len(skips)
                    assert value['frontier_skipped_player_passes'] == 2 * len(skips)
                else:
                    # An unpruned two-player run already records every effective host and outcome.
                    even, odd = (tree['parameters']['depth'] + 1 for tree in trees)
                    t = max(0, active.bit_length() - 1)
                    skips = []
                    attempts = [[max(tree['parameters']['k'] for tree in row['trees']),
                                 row['trees'][0]['parameters']['t'], *(bool(tree['tree']) for tree in row['trees'])]
                                for row in rounds]
                assert even >= 1 and odd in (even, even + 1)
                assert rounds and all(1 <= row['round'] <= len(attempts) for row in rounds)
                if '--iter-shave' in value['options']:
                    assert [row['round'] for row in rounds] == list(range(1, len(attempts) + 1))
                for row in rounds:
                    k, budget, *won = attempts[row['round'] - 1]
                    for p, tree in enumerate(row['trees']):
                        if tree is None:  # Single-player presentation.
                            continue
                        params = tree['parameters']
                        assert [even, odd][p] == params['depth'] + 1
                        assert (params['k'], params['t']) == (min(k, params['depth'] + 1), budget)
                        assert bool(tree['tree']) == won[p]
                if active is not None:
                    assert t == max(0, active.bit_length() - 1)
                # When a player is hidden, the first complete, empty pair also
                # identifies a residual solved entirely by preprocessing.
                empty = rounds[0]['complete'] and rounds[0]['round'] == 1 and not any(attempts[0][2:])
                if active == 0 or empty:
                    assert t == 0
                    assert 'scc_decision' not in value
                    assert not skips and len(attempts) == 1 and attempts[0][2:] == [False, False]
                    counts = (0, 0)
                else:
                    counts = check_skips(attempts, skips, (even, odd), t, value['options'], pm=True,
                                         shaving='--iter-shave' in value['options'], complete=rounds[-1]['complete'],
                                         decision=value.get('scc_decision'))
                if recorded:
                    for key, count in zip(('certified_empty_passes', 'known_empty_passes'), counts):
                        assert type(value[key]) is int and value[key] == count
            if 'scc_decision' in value:
                assert probe_order and isinstance(value['scc_decision'], dict)
                fields += ['scc_decision']
            assert list(value)[4:] == fields
            assert isinstance(value['rounds'], list) and value['rounds']
            previous = 0
            for round_ in value['rounds']:
                assert list(round_) == ['round', 'complete', 'unresolved', 'trees']
                natural(round_['round'])
                assert round_['round'] > previous
                previous = round_['round']
                assert type(round_['complete']) is bool
                ids(round_['unresolved'])
                assert round_['complete'] == (not round_['unresolved'])
                def player(tree):
                    if tree is None:
                        return
                    assert list(tree) == ['parameters', 'tree', 'shaved', 'attracted']
                    assert list(tree['parameters']) == ['k', 't', 'bits', 'depth']
                    for number in tree['parameters'].values():
                        natural(number)
                    prefix(tree['tree'], True)
                    ids(tree['shaved'])
                    ids(tree['attracted'])
                pair(round_['trees'], player)
