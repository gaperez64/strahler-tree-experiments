# Handoff 2 results: data/skip-chain-tab-full

Ran on 2026-12-10 on the same machine as the first handoff: Intel Core i7-11850H (16 logical CPUs), 15.3 GiB RAM, Fedora Linux 44, GCC 16.2.1. Every job ran in a capped `systemd-run --user --scope`. Solvers use 2 GiB unless noted, and builds ran serially (`-j1`, 3 GiB scope).

## Branch

Based on `main` (106aae8), plus:

- the `--knor-sha256` collector option from `data/extra-backends`. This machine's knor build differs from the pinned digest; it converts every game to the same PG as `syntcomp.jsonl`;
- `scripts/nester_compact_fixed.py`, with a new `--order` option for searches (step 3b);
- compact Nester-8 with its provenance, and the notebook fixture test that expects it.

Apart from `--knor-sha256`, the collector is main's `scripts/kt_heatmap.py`.

| Build | Source | pg2adot | pg2pmdot |
| --- | --- | --- | --- |
| `.cache/sct/build-main` | 106aae8 | `87fe869f…` | `897f34a8…` |
| `.cache/sct/build-p2` | b733791 (proposal 2) | `ed47090b…` | `202d02ab…` |

Both builds are clean snapshots with an empty patch. Each journal header records the full digests.

## 1. Full-set skip-chain-tab heat maps (build-main)

The settings were 60 s, 2 jobs, and a 6 GiB outer scope per collection. The two collections ran one after the other.

| Journal | Validator | Wall time |
| --- | --- | --- |
| `jupyter-examples/data/kt-heatmap/keiren-skip-chain-tab.jsonl` | coverage complete, 2,074 of 2,074 outcomes, 0 completions excluded by winner checks | 1 h 31 min |
| `jupyter-examples/data/kt-heatmap/syntcomp-skip-chain-tab.jsonl` | coverage complete, 968 of 968 outcomes, 0 completions excluded by winner checks | 2 h 31 min |

```
Keiren
Backend	Recorded	Solver runs	Solved	Partial	Timeout	Failed	Conversion	Memory	Crash	Other failures	Missing
AD skip-chain-tab + iter	1037	902	864	0	26	147	0	26	0	121	0
PM skip-chain-tab + iter	1037	1017	981	0	15	41	0	35	0	6	0

SYNTCOMP 2026
Backend	Recorded	Solver runs	Solved	Partial	Timeout	Failed	Conversion	Memory	Crash	Other failures	Missing
AD skip-chain-tab + iter	484	413	365	0	48	71	13	0	0	58	0
PM skip-chain-tab + iter	484	471	444	0	27	13	13	0	0	0	0
```

Every PG hash that both this journal and the published one have matches `keiren.jsonl` / `syntcomp.jsonl`. On Keiren, "other failures" are the 115 priority-depth skips plus the 6 known invalid inputs. One SYNTCOMP input differs: `parity/jgame_90_500.ehoa` hit the 2 GiB knor limit during conversion in `syntcomp.jsonl` and `syntcomp-extra.jsonl`, but converted here in 3.6 s. It sits on the memory boundary, so this run has 13 conversion failures instead of 14.

## 2. Proposal 2 A/B (build-p2), A/B evidence only

`keiren-skip-chain-tab-p2.jsonl` and `syntcomp-skip-chain-tab-p2.jsonl` are A/B evidence for proposal 2 (b733791). They are not the reference heat maps. They ran straight after step 1, with the same settings and nothing else heavy on the machine. Both validate with complete coverage and 0 winner contradictions. Keiren took 1 h 29 min and SYNTCOMP 2 h 23 min. Inputs are identical to step 1: same PG hashes and same preparation outcomes.

Compared with step 1 (times are the collector's per-game `seconds`; ratio = p2 / main):

| Set | Backend | Solves lost | Solves gained | Winner disagreements | Total time on games both solve | Median per-game ratio | > 10 % and > 0.5 s slower |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Keiren | AD skip-chain-tab + iter | 0 | 3 | 0 | 905.7 s → 806.5 s (0.890×) | 0.999 | 0 |
| Keiren | PM skip-chain-tab + iter | 0 | 0 | 0 | 740.1 s → 714.9 s (0.966×) | 1.000 | 0 |
| SYNTCOMP | AD skip-chain-tab + iter | 0 | 3 | 0 | 601.1 s → 439.8 s (0.732×) | 0.999 | 0 |
| SYNTCOMP | PM skip-chain-tab + iter | 0 | 8 | 0 | 1,174.0 s → 862.8 s (0.735×) | 0.999 | 0 |

Gained solves, all timeouts on main:

- Keiren AD: `jurdzinskigame(100,_200)`, `jurdzinskigame(50,_500)`, `jurdzinskigame(500,_50)`.
- SYNTCOMP AD: `jgame_50_100`, `jgame_65_100`, `jgame_75_100`.
- SYNTCOMP PM: `rladdergame_430`, `450`, `460`, `470`, `490`, `520`, `550`, `580`.

On every game both builds solve, the search endpoint is the same. No game was more than 10 % slower and more than 0.5 s slower, so no reruns were needed.

## 3. Compact Nester follow-ups

**a.** Compact Nester-8, AD-sym and AD-sym+iter at fixed (5,4): already measured on `data/extra-backends` as `jupyter-examples/nester/fixed-ad-sym-compact-n8-5-4-6gib-3600s.json`, with a 6 GiB cap (counted as 3a). Both solved in about 774 s with a 5.05 GiB peak, matching the Zielonka reference.

**b.** PM and PM+iter with the skip-chain-tab search, 3600 s, 2 GiB, build-main. Plain PM cannot run this order: `pg2pmdot` rejects it with "skip-chain searches require --iter-shave". So only PM+iter was run.

| Game | Recording | Zielonka reference | PM+iter skip-chain-tab |
| --- | --- | --- | --- |
| compact Nester-7 | `jupyter-examples/nester/pm-iter-skip-chain-tab-compact-n7-3600s.json` | solved in 7.7 s; bitset `e74c014d…` (the committed one) | solved in 428.9 s, endpoint (6,4), 19 rounds, 143 MiB peak; winners match the reference |
| compact Nester-8 | `jupyter-examples/nester/pm-iter-skip-chain-tab-compact-n8-3600s.json` | solved in 85.5 s; bitset `76103416…` (same as on `data/extra-backends`) | timeout after 3600 s, still in the native solve |

2 GiB held both inputs, so no 8 GiB rerun was needed. A timeout rules nothing out. Each recording stores the machine, the caps (`memory_gib`, `timeout_seconds`, `RLIMIT_AS` on the worker, 3 GiB outer scope) and the build provenance with binary digests.
