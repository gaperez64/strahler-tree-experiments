"""Compare certified skips with the complete baseline certificates they replace."""
import gzip
import json
import os
from pathlib import Path
import re
import subprocess
import time

import pytest

from json_check import document
from trace_replay import Replay
from strahler._frontier import FailedFrontier

ROOT = Path(__file__).resolve().parents[1]
GAMES = ROOT / 'tests/games'
BINARY = Path(os.environ.get('STRAHLER_BUILD_DIR', ROOT / 'build')) / 'pg2adot'
ORDERS = ('lexicographic', 'ratio', 'table', 'monotone-tab', 'skip-chain',
          'skip-chain-tab', 'skip-chain-scc', 'skip-chain-scc-attractor')


def solve(game, options):
    return subprocess.run([BINARY, '--algorithm=lifting', '--format=json', *options, game],
                          text=True, capture_output=True, timeout=30)


def test_plain_raw_scc_output_matches_845598c(tmp_path):
    golden = ROOT / 'tests/golden'
    flags = ['--search=skip-chain-scc', '--iter-shave', '--format=json', '--stats', '--trace=raw-scc.jsonl']
    run = subprocess.run([BINARY, *flags], input=(GAMES / 'disagree_lifting_strahler.pg').read_bytes(),
                         cwd=tmp_path, capture_output=True, check=True)
    expected = (golden / 'raw-scc.json').read_bytes()
    version = json.dumps(json.loads(run.stdout)['version']).encode()
    baseline = json.dumps(json.loads(expected)['version']).encode()
    assert run.stdout.replace(version, baseline, 1) == expected
    assert run.stderr == (golden / 'raw-scc.stats').read_bytes()
    trace = (tmp_path / 'raw-scc.jsonl').read_bytes()
    assert trace.replace(version, baseline, 1) == gzip.decompress((golden / 'raw-scc.jsonl.gz').read_bytes())


def differential(game, order, *extra):
    options = ['--iter-shave', '--search=' + order, *extra]
    if order == 'lexicographic':
        options.append('--start-k=1')  # Ask the baseline for its k history.
    old, new = (solve(game, options + flags) for flags in ([], ['--failed-frontier']))
    assert old.returncode == new.returncode, (game, options, new.stderr)
    if old.returncode:
        assert game.name == 'incomplete.pg' and old.stderr == new.stderr
        return None
    old, new = json.loads(old.stdout), json.loads(new.stdout)
    document(new)
    rounds = list(new['round_pairs'])
    omitted = []
    for i, skip in enumerate(new['frontier_skips']):
        index = skip['after'] + i
        rounds.insert(index, skip['pair'])
        omitted.append(index)
        shave = old['shaves'][index]
        assert shave['certified']['regions'] == shave['attracted'] == [[], []]
        assert shave['certified']['trees'] == [None, None]
    assert rounds == old['round_pairs']
    for key in ('initial_won', 'regions', 'unresolved', 'trees', 'complete', 'budget_exhausted'):
        assert new[key] == old[key]
    assert new['shaves'] == [r for i, r in enumerate(old['shaves']) if i not in omitted]
    assert new['metrics']['shaves'] == [m for i, m in enumerate(old['metrics']['shaves'])
                                        if i not in omitted]
    assert new['metrics']['trees'] == old['metrics']['trees']
    return new


@pytest.mark.parametrize('order', ORDERS)
def test_all_game_certificates_and_rounds(order):
    for game in sorted(GAMES.iterdir()):
        if game.suffix in ('.pg', '.gm'):
            differential(game, order)


def test_partial_scc_probe_and_leaf_budget(tmp_path):
    game = GAMES / 'shave_strahler_three.pg'
    trace = tmp_path / 'trace.jsonl'
    result = differential(game, 'skip-chain-scc', '--tree-k=2', '--trace=' + str(trace))
    assert not result['complete']
    assert [s['pair'] for s in result['frontier_skips']] == [[2, 1]]
    replay = Replay()
    for line in trace.read_text().splitlines():
        replay.apply(json.loads(line))
    assert replay.frontier_skips == [(2, 1)]
    limited = differential(game, 'skip-chain-scc', '--max-host-leaves=9')
    assert limited['budget_exhausted'] and limited['frontier_skips'] == []


@pytest.mark.parametrize('order', ['lexicographic', 'ratio', 'table', 'monotone-tab'])
def test_fixed_residual_search(order, tmp_path):
    game = GAMES / 'frontier_failed_probe.pg'
    options = ['--search=' + order, '--tree-k=2']
    def history(path):
        visits = []
        replay = Replay()
        for line in path.read_text().splitlines():
            e = json.loads(line)
            replay.apply(e)
            if e.get('phase') == 'k_raised':
                k = e['value']
            elif e.get('phase') == 't_raised':
                visits.append((k, e['value']))
            elif e.get('phase') == 'frontier_skipped':
                visits.append(tuple(e['round_pair']))
        return visits, replay.frontier_skips

    trace = tmp_path / 'trace.jsonl'
    options.append('--trace=' + str(trace))
    old = json.loads(solve(game, options).stdout)
    visits, _ = history(trace)
    new = json.loads(solve(game, [*options, '--failed-frontier']).stdout)
    document(new)
    for field in ('complete', 'regions', 'unresolved', 'trees', 'metrics', 'parameters'):
        assert old[field] == new[field]
    order, skips = history(trace)
    assert order == visits
    assert skips
    assert skips == [tuple(s['pair']) for s in new['frontier_skips']]


def test_interrupted_first_pass_and_retry(tmp_path):
    # The public trace limit stops AD mid-pass. An interrupted attempt supplies
    # neither a result nor a failure certificate, also when the run is retried.
    game = GAMES / 'shave_strahler_three.pg'
    trace = tmp_path / 'interrupted.jsonl'
    options = ['--iter-shave', '--search=lexicographic', '--failed-frontier']
    cut = solve(game, [*options, '--trace=' + str(trace), '--trace-limit=12'])
    events = [json.loads(line) for line in trace.read_text().splitlines()]
    assert cut.returncode != 0 and not cut.stdout
    assert any(e.get('phase') == 'labels_reset' for e in events)
    assert events[-1]['event'] in ('truncated', 'incomplete')
    assert not any(e.get('phase') in ('dominion_certified', 'frontier_skipped') for e in events)
    assert differential(game, 'lexicographic')['frontier_skips']


def test_genuine_shave_clears_the_frontier(tmp_path):
    trace = tmp_path / 'shave.jsonl'
    result = differential(GAMES / 'shave_strahler_three.pg', 'table', '--trace=' + str(trace))
    # Even fails on the original chain and Odd shaves vertex 16. The repeated
    # (1,0) reuses Even's identical host. Both sides must run at (1,1) before
    # another chain is covered by two actual failures on the new residual.
    assert result['round_pairs'][:3] == [[1, 0], [1, 0], [1, 1]]
    assert result['frontier_skips'][0] == {'pair': [1, 2], 'after': 3}
    skip = result['frontier_skips'][0]
    with pytest.raises(AssertionError, match='uncertified frontier skip'):
        document(dict(result, frontier_skips=[dict(skip, after=2)]))
    replay = Replay()
    for line in trace.read_text().splitlines():
        replay.apply(json.loads(line))


def test_wall_clock_timeout_during_first_lift(tmp_path):
    # A long forced path to an Odd sink takes many synchronous Even rounds.
    n = 8192
    game = tmp_path / 'path.pg'
    game.write_text(''.join(f'{v} 0 0 {v + 1};\n' for v in range(n - 1))
                    + f'{n - 1} 1 1 {n - 1};\n')
    trace = tmp_path / 'timeout.jsonl'
    command = [BINARY, '--iter-shave', '--search=table', '--failed-frontier',
               '--format=stats', '--trace=' + str(trace), game]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        try:
            deadline = time.monotonic() + 10
            while not trace.exists() or b'"phase":"labels_reset"' not in trace.read_bytes():
                assert process.poll() is None and time.monotonic() < deadline
                time.sleep(0.002)
            with pytest.raises(subprocess.TimeoutExpired):
                process.wait(timeout=0.005)
        finally:
            process.kill()
            _, stats = process.communicate()
    partial = trace.read_bytes()
    assert b'dominion_certified' not in partial and b'frontier_skipped' not in partial
    assert b'frontier_skipped_pairs=' not in stats


def test_saturated_probe_skips_and_completes(tmp_path):
    # saturated_game((((),) * 4, ((),) * 4)) has two children needing four
    # leaves each. Only one child of the probe U(3,2,3) has enough leaves.
    trace = tmp_path / 'probe.jsonl'
    result = differential(GAMES / 'frontier_failed_probe.pg', 'skip-chain-scc', '--trace=' + str(trace))
    assert result['frontier_skips'] == [{'after': 2, 'pair': [3, 1]}]
    assert result['round_pairs'] == [[1, 0], [3, 2], [3, 3]]
    assert result['regions'] == [list(range(24)), []]
    replay = Replay()
    for line in trace.read_text().splitlines():
        replay.apply(json.loads(line))
    assert replay.frontier_skips == [(3, 1)]


@pytest.fixture
def stage2_trace():
    # 43edfc9, frontier_failed_probe.pg, raw SCC with --failed-frontier --tree-k=1.
    golden = ROOT / 'tests/golden'
    stats = (golden / 'raw-scc-frontier-stage2.stats').read_text()
    rank = int(re.search(r'^scc-rank: r=(\d+) ', stats, re.MULTILINE)[1])
    with gzip.open(golden / 'raw-scc-frontier-stage2.jsonl.gz') as stream:
        return rank, list(map(json.loads, stream))


def test_legacy_trace_with_certified_probe_skip(stage2_trace):
    rank, events = stage2_trace
    replay = Replay(legacy_scc_rank=rank)
    for event in events:
        replay.apply(event)
    assert replay.frontier_skips == [(1, 2)]
    forged = Replay(legacy_scc_rank=rank)
    with pytest.raises(AssertionError, match='out of order'):
        for event in events:
            if event.get('phase') == 'frontier_skipped':
                event = dict(event, round_pair=[1, 3])
            forged.apply(event)
    missing_rank = Replay()
    with pytest.raises(AssertionError, match='legacy scc-rank'):
        for event in events:
            missing_rank.apply(event)


def test_legacy_trace_requires_terminal_probe_visit(stage2_trace):
    rank, events = stage2_trace
    *prefix, skip, result = events
    assert skip['phase'] == 'frontier_skipped' and skip['round_pair'] == [1, 2]
    replay = Replay(legacy_scc_rank=rank)
    for event in prefix:
        replay.apply(event)
    with pytest.raises(AssertionError, match='missing SCC probe visit'):
        replay.apply(dict(result, step=skip['step']))


def test_probe_decision_must_agree_with_companion_rank(stage2_trace):
    rank, events = stage2_trace
    *prefix, skip, result = events
    probe = dict(scc_raw_rank=4, scc_attractor_rank=3, scc_raw_truncated=False,
                 scc_attractor_truncated=False, scc_prepass_seconds=0,
                 scc_probe_candidate=[1, 3], scc_probe_selected=[1, 3],
                 scc_probe_rejection_reason=None, scc_probe_salvage_credit=None)
    decision = dict(event='phase', phase='scc_probe', step=skip['step'], player=0,
                    path=[], value=0, vertices=[], probe=probe)
    edited = [*prefix, decision, dict(skip, step=skip['step'] + 1, round_pair=[1, 3]),
              dict(result, step=result['step'] + 1)]
    matching = Replay(legacy_scc_rank=4)
    for event in edited:
        matching.apply(event)
    replay = Replay(legacy_scc_rank=rank)
    with pytest.raises(AssertionError, match='companion rank'):
        for event in edited:
            replay.apply(event)


@pytest.mark.parametrize('options', [[], ['--algorithm=lifting-sym', '--search=table'],
                                     ['--adaptive-t'], ['--algorithm=zielonka']])
def test_flag_requires_independent_ad_search(options):
    rejected = solve(GAMES / 'even_loop.pg', ['--failed-frontier', *options])
    assert rejected.returncode == 2 and '--failed-frontier requires' in rejected.stderr


def test_one_clamped_side_is_insufficient(tmp_path):
    header, *rows = (GAMES / 'frontier_failed_probe.pg').read_text().splitlines()
    dual = tmp_path / 'dual.pg'
    dual.write_text(header + '\n' + ''.join(
        f'{v} {int(p) + 1} {1 - int(owner)} {edges}\n'
        for v, p, owner, edges in (row.split() for row in rows)))
    trace = tmp_path / 'dual.jsonl'
    result = differential(dual, 'skip-chain-scc', '--trace=' + str(trace))
    assert [side['H'] for side in result['parameters']] == [4, 3]
    assert result['frontier_skips'] == []
    assert result['round_pairs'][:3] == [[1, 0], [3, 2], [4, 1]]
    # The probe covers Odd's effective (3,1), and leaves Even's (4,1) open.
    passes = []
    for line in trace.read_text().splitlines():
        event = json.loads(line)
        if event.get('phase') == 'k_raised':
            k = event['value']
        elif event.get('phase') == 't_raised':
            t = event['value']
        elif event.get('phase') == 'dominion_certified' and (k, t) == (4, 1):
            passes.append(event['player'])
    assert passes == [0, 1]


def test_fixed_residual_ends_on_a_skipped_pair():
    game = GAMES / 'frontier_failed_probe.pg'
    options = ['--search=lexicographic', '--start-k=1', '--tree-k=1', '--stats']
    old = json.loads(solve(game, options).stdout)
    run = solve(game, options + ['--failed-frontier'])
    new = json.loads(run.stdout)
    assert 'terminal=frontier_skipped' in run.stderr
    assert old['round_pairs'] == new['round_pairs'] == [new['frontier_skips'][-1]['pair']]
    assert old['trees'] == new['trees'] == [None, None]
    assert old['unresolved'] == new['unresolved'] == list(range(24))
    document(new)
    for side in ('even', 'odd'):
        summary, = (line for line in run.stderr.splitlines() if line.startswith(f'lifting {side}:'))
        assert f"top={len(new['unresolved'])}" in summary.split()


@pytest.mark.parametrize('bad', [[2, 0], [1, 0], [1, 2]])
def test_validators_reject_wrong_skip(tmp_path, bad):
    trace = tmp_path / 'capped.jsonl'
    run = solve(GAMES / 'frontier_failed_probe.pg',
                ['--search=lexicographic', '--failed-frontier', '--tree-k=1', '--trace=' + str(trace)])
    assert run.returncode == 0
    doc = json.loads(run.stdout)
    doc['frontier_skips'][0]['pair'] = bad
    with pytest.raises(AssertionError):
        document(doc)
    replay = Replay()
    for event in map(json.loads, trace.read_text().splitlines()):
        if event.get('phase') == 'frontier_skipped':
            assert event['round_pair'] == [1, 1]
            with pytest.raises(AssertionError):
                replay.apply(dict(event, round_pair=bad))
            return
        replay.apply(event)
    pytest.fail('missing frontier skip')


def test_full_budget_frontier_still_checks_leaf_limit():
    frontier = FailedFrontier((3, 3), 2, ['--max-host-leaves=17'])
    for player in (0, 1):
        frontier.record(player, 3, 2)
    assert frontier.contains(3, 2)  # 17 leaves
    assert not frontier.contains(2, 2)  # 21 leaves, despite the full-budget certificate


@pytest.mark.parametrize('after', [1, 99])
def test_json_rejects_uncertified_position(after):
    result = differential(GAMES / 'frontier_failed_probe.pg', 'skip-chain-scc')
    result['frontier_skips'][0]['after'] = after
    with pytest.raises(AssertionError, match='frontier skip'):
        document(result)


def pm_run(game, *options):
    return subprocess.run([BINARY.with_name('pg2pmdot'), '--format=json', *options, game],
                          text=True, capture_output=True, timeout=30)


@pytest.mark.parametrize('order,shaving', [(o, shave) for o in (None, *ORDERS) for shave in (False, True)
                                            if o != 'skip-chain-scc' and (shave or not o or not o.startswith('skip-chain'))])
def test_pm_frontier_preserves_certificates(order, shaving):
    flags = ['--iter-shave'] if shaving else []
    if order:
        flags.append('--search=' + order)
    saw_skip = False
    for game in sorted(GAMES.glob('*.pg')) + sorted(GAMES.glob('*.gm')):
        old, new = (pm_run(game, *flags, *extra) for extra in ([], ['--failed-frontier']))
        assert old.returncode == new.returncode, (game, flags, new.stderr)
        if old.returncode:
            assert game.name == 'incomplete.pg' or old.stderr == new.stderr
            continue
        baseline, optimized = json.loads(old.stdout), json.loads(new.stdout)
        if order == 'skip-chain-scc-attractor':
            document(baseline)
        document(optimized)
        skipped = {skip['after'] + i + 1 for i, skip in enumerate(optimized['frontier_skips'])}
        saw_skip |= bool(skipped)
        kept = []
        for row in baseline['rounds']:
            if row['round'] in skipped:
                assert not row['complete']
                assert all(tree['tree'] is None and not tree['attracted'] for tree in row['trees'])
            else:
                number = row['round'] - sum(index < row['round'] for index in skipped)
                kept.append(dict(row, round=number))
        assert optimized['rounds'] == kept, (game, flags)
    if order in ('lexicographic', 'table'):
        assert saw_skip


def test_pm_salvage_mechanism(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / 'scripts'))
    try:
        from incremental_t import saturated_game
        from find_disagreements import game_text
    finally:
        sys.path.pop(0)
    shape = ()
    game = tmp_path / 'saturated.pg'
    for rank in range(2, 5):
        shape = shape, shape
        if rank == 3:
            continue
        game.write_text(game_text(saturated_game(shape)))
        flags = ['--iter-shave', '--search=skip-chain-scc-attractor', '--salvage-gate']
        result = json.loads(pm_run(game, *flags, '--failed-frontier').stdout)
        document(result)
        decision = result['scc_decision']
        assert decision['scc_probe_candidate'] == [rank, rank-1]
        assert result['frontier_attempts'][0] == [1, 0, False, False]
        if rank == 2:
            assert decision['scc_probe_selected'] is None
            assert decision['scc_probe_rejection_reason'] == 'zero_credit'
            assert decision['scc_probe_salvage_credit'] == [0, 0]
            assert result['frontier_attempts'][1][:2] == [3, 1]
        else:
            assert decision['scc_probe_selected'] == [4, 3]
            assert decision['scc_probe_rejection_reason'] is None
            assert decision['scc_probe_salvage_credit'] == [7, 5]
            assert result['frontier_attempts'][1] == [4, 3, False, False]
            assert result['frontier_attempts'][2][:2] == [5, 1]
        independent = json.loads(pm_run(game, *flags).stdout)
        assert independent['rounds'] == result['rounds']
        for doc in (independent, result):
            document(doc)
            with pytest.raises(ValueError, match='missing SCC decision'):
                document({k: v for k, v in doc.items() if k != 'scc_decision'})
            for field, wrong in [('scc_probe_candidate', [1, 1]), ('scc_probe_selected', [1, 1]),
                                 ('scc_probe_rejection_reason', 'already_tried'),
                                 ('scc_probe_salvage_credit', [1, 0] if rank == 2 else [7, 4])]:
                with pytest.raises(ValueError, match='SCC decision'):
                    document(dict(doc, scc_decision={**doc['scc_decision'], field: wrong}))


def test_pm_frontier_rejects_unsupported_modes():
    for flags in (['--failed-frontier', '--algorithm=succinct'], ['--failed-frontier', '--k=2', '--t=1'],
                  ['--search=skip-chain-scc', '--iter-shave'], ['--search=table', '--salvage-gate'],
                  ['--search=skip-chain-scc-attractor'], ['--search=skip-chain-scc-attractor', '--iter-shave',
                                                           '--start-k=2']):
        assert pm_run(GAMES / 'even_loop.pg', *flags).returncode == 2
    assert solve(GAMES / 'even_loop.pg', ['--salvage-gate']).returncode == 2


@pytest.mark.parametrize('player', ['even', 'odd'])
def test_pm_empty_preprocessed_frontier(player):
    result = pm_run(GAMES / 'even_loop.pg', f'--player={player}', '--initial-shave=all',
                    '--search=ratio', '--failed-frontier')
    document(json.loads(result.stdout))


@pytest.mark.parametrize('player', ['even', 'odd', 'both'])
@pytest.mark.parametrize('pruning', [False, True])
@pytest.mark.parametrize('gate', [False, True])
def test_pm_probe_evidence(player, pruning, gate):
    flags = [f'--player={player}', '--search=skip-chain-scc-attractor', '--iter-shave']
    if pruning:
        flags.append('--failed-frontier')
    if gate:
        flags.append('--salvage-gate')
    probe = json.loads(pm_run(GAMES / 'frontier_failed_probe.pg', *flags).stdout)
    document(probe)
    if pruning or player != 'both':
        with pytest.raises(AssertionError, match='schedule_bounds'):
            document({k: v for k, v in probe.items() if k != 'schedule_bounds'})
    del probe['scc_decision']
    with pytest.raises(ValueError, match='missing SCC decision'):
        document(probe)


def test_pm_shave_and_asymmetric_probe():
    flags = ['--iter-shave', '--failed-frontier']
    table = json.loads(pm_run(GAMES / 'shave_strahler_three.pg', '--search=table', *flags).stdout)
    # Odd's first shave invalidates Even's failure. Reusing the identical
    # Even pass at (1,0) supplies no fresh certificate for (1,1).
    assert table['frontier_attempts'][:3] == [[1, 0, False, True], [1, 0, False, False], [1, 1, False, False]]
    assert table['frontier_skips'][0] == dict(pair=[1, 2], after=3)
    with pytest.raises(AssertionError):
        document(dict(table, certified_empty_passes=table['certified_empty_passes'] + 1))

    probe = json.loads(pm_run(GAMES / 'frontier_failed_probe.pg', '--search=skip-chain-scc-attractor', *flags).stdout)
    assert probe['schedule_bounds'] == [3, 4, 4]
    # At (4,1), Even clamps to (3,1), covered by the failed (3,2).
    # Odd still needs (4,1), so both players appear in the next real round.
    assert probe['frontier_attempts'][1:3] == [[3, 2, False, False], [4, 1, False, False]]
    assert not probe['frontier_skips']
