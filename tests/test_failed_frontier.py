"""Compare certified skips with the complete baseline certificates they replace."""
import json
import os
from pathlib import Path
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
          'skip-chain-tab', 'skip-chain-scc')


def solve(game, options):
    return subprocess.run([BINARY, '--algorithm=lifting', '--format=json', *options, game],
                          text=True, capture_output=True, timeout=30)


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
