# Proposal 5c · AD-sym attractor cache

At `9ffb0c0`, AD-sym can reuse the vertex set returned by an exact scalar attractor
query. The key must include the player, active subgame, safe set and target.

## Which search runs

`--algorithm=lifting-sym --iter-shave --search=skip-chain-tab` builds two finite hosts
for each admitted pair and runs Algorithm 9 **once** on the current residual. The two
`run_on_host` calls install the hosts. `run_symmetric` invokes a single player-swapping
recursion, then short lifts finish each player's recursive labels. The asymmetric
solver's `pg_accumulate_wins` and empty-pass shortcut are outside this path.
[CLI option handling](../src/pg2adot_command.c#L505) ·
[Host search and shaving](../src/ad_lift_solve.c#L386) ·
[Symmetric recursion](../src/ad_sym.c#L457)

The monotone table starts at the unary host (1,0) and skips later unary pairs. Host
sizes use the original domain for this search. An over-budget pair can be skipped before
either solver runs. With iterative shaving, `run_exhaustive` returns after a real pair.
A partial result with two empty regions records a zero-removal history entry and
advances the table. A productive partial result removes both attractors and keeps the
same pair for the next residual. Coverage or exhaustion ends the search. Thus multiple
pairs on one *unchanged residual* span successive outer-loop iterations. The printed
round count includes these stalled attempts.
[Parameter queue](../src/parameter_queue.h#L216) ·
[Outer loop in `solve_with_options`](../src/ad_lift_solve.c#L797)

`--search=skip-chain-scc` with `lifting-sym` exits with status 2 and
`skip-chain-scc requires non-symmetric lifting` before input parsing. The library also
rejects `scc_probe && symmetric`. This combination executes zero attractors on every
input. Its hit fraction and time share are undefined. The SCC probe available to
asymmetric lifting would measure a different solver.
[CLI dispatch](../src/pg2adot_command.c#L597) ·
[Library validation](../src/ad_lift_solve.c#L597)

## Attractor inventory

Write **A(p,D,S,T)** for player p reaching target T through safe set S in the subgame
induced by D. An ordinary attractor uses S = D. Edges from S to D ∖ S can prevent an
opponent vertex from entering the attractor. The ordinary entry point checks totality,
then delegates to `pg_attractor_through`. Count that delegation once.
[Attractor implementation](../src/pg_attractor.c#L28)

| Site | Inputs and when the computation runs |
| --- | --- |
| Preprocessing | Initial-shave rules, if selected, attract each discovered dominion in the current active set. The requested flags select none. Default verification still makes four ordinary calls on the full game, to each player's initial won set for that player and its complement for the opponent. [Preprocessing](../src/pg_preprocess.c#L330) |
| Recursive validity | At entry, `solve_impl` checks the lower player, then the higher player if needed. For a visited lazy fibre at label ℓ, `is_ad_scalar` uses D = this call's domain, S = {v in D with label ≤ ℓ}, T = {v in D with label < ℓ}. It visits each checked fibre once per check and can fail early. Regular labels use direct edge tests. The initial move at the higher root consumes an already-empty set. [Symmetric recursion](../src/ad_sym.c#L457) |
| Recursive child loop | On the current residual D, (1) the lower player p attracts the vertices of the node's priority, (2) p attracts D ∖ U, where U is the higher child's candidate core after the top-set update, (3) after recursion the higher player attracts the **returned** separator in D, even when it is empty. The second call closes the child to a trap. The third result is removed before the next sibling. Algorithm 9 exhausts the supplied children or the domain. The extra post-child validity test belongs to Algorithm 8. [Child loop](../src/ad_sym.c#L503) · [Trap closure proof](symmetric.md) |
| Certification | For each player in Even/Odd order, `ad_lift_continue_trace` finishes the flattened labels on the whole residual. Its scalar invalidity pass computes A for each occupied non-TOP lazy position with the same ≤ and < split. Changing any relevant fibre can change the inputs. `ad_lift_verify` independently reconstructs these sets for the final labels. Materialization reads the sorted labels into certificate sets. [Lifting, verification and materialization](../src/ad_lift.c#L474) |
| Batched validity and certification | On an untraced total recursive domain of at least 64 vertices, the default `rank_view` tries a fused `ADReach` snapshot. Certification also tries `ADReach` on untraced runs with its automatic backend. A snapshot evaluates regular and lazy conditions together. The callers replay validity checks or count occupied lazy groups for public statistics. These are logical attractor tests already served by a batch. No individual `pg_attractor_through` result is materialized for them. Trace, a scalar request or construction fallback can take the scalar path. Assertion-enabled small-game runs also have an independent ordinary lift as a debug check. [Recursive dispatch](../src/ad_sym.c#L251) · [Certification dispatch](../src/ad_lift.c#L368) · [Rank kernels](../src/ad_reach.c#L532) |
| Classic certificate verification | `ad_result_verify_partial` calls `ad_tree_verify` for each nonempty dominion. At each node it attracts the vertices of the node's bound inside the node domain. For each child it verifies the subtree on the trap and attracts that trap in the parent's residual after preceding removals. A host attempt checks its result inside the symmetric solver and again in the shave driver. [Result and tree verification](../src/ad_tree.c#L671) |
| Shaving and final replay | Each recorded partial attempt computes one ordinary attractor per player to its certified region, both on the **same pre-cut D**, including empty targets. The final CLI verifier walks the recorded history in order, rechecks each certificate, recomputes both shave attractors and finally checks the residual result. Its tree-relative checks on nonempty shaved trees attract the highest vertices in the node core and the whole core in the outer domain. Selecting a tree-relative output view also checks the surviving trees that way. [Shave loop](../src/ad_lift_solve.c#L921) · [Final verifier](../src/ad_tree.c#L696) · [CLI verification](../src/pg2adot_command.c#L909) |

The last certification sweep stops with no invalid vertex and no further lift. The
following label verifier therefore asks the same mathematical lazy-fibre questions for
the same player and final labels. In the scalar case these are exact repeats. A fused
sweep supplies a goodness bit per vertex for its own label, so it leaves no complete
safe-attractor set to cache at this boundary. Caching a whole snapshot would
additionally require the active vertices' ranks, kinds and regular-node thresholds. The
reported `lifting-sym: attractors` includes logical tests and describes the last
attempt. It cannot supply a whole-command hit rate.
[Certification loop](../src/ad_lift.c#L381) ·
[Statistics output](../src/pg2adot_command.c#L235)

### Where exact repeats come from

* **Even versus Odd.** Exchanging the player always changes the key, even if D, S, T and
  the result coincide. The halves do share work indirectly when recursion, subsequent
  certification, or a verifier calls again for the *same* player on the same sets.
  Flattened host position numbers alone establish no such equality.
* **Next pair, same residual.** The cold restart retains D and the two root levels. The
  lower root gets the same priority-compatible entry labels, so scalar lazy tests
  reached in that entry check repeat. If the root child loop is entered on both
  attempts, its first ordinary top query has exactly the same priority-defined target
  and player. The first closure repeats when the upper root's initial move selects a
  child of the same level on both attempts. The initial upper labels, first child core
  and top-set exclusion then give the same U. The returned separator and later child
  queries require equality of the evolving sets. Lazy queries require equality of both
  label cuts as well. Consecutive stalled attempts also repeat the two empty-region
  shaving queries. Building a larger host alone proves no equality of separators, fibres
  or dominions.
* **Next residual after a strict cut.** Whole-residual calls change D even if they reuse
  the same pair and target. A recursive domain that lies entirely among the survivors
  may still match an earlier recursive call. An unchanged count of vertices or edges
  cannot prove identity. The final verifier deliberately reconstructs *old* domains and
  targets, including the exact two shave calls from every history entry. Rechecking an
  unchanged certificate also repeats its classic tree queries in the same child order.

## Exact cache and proof

Own the cache within one invocation on one immutable, densely indexed game. Start empty.
Key by player, bit length n and the three vertex sets (D,S,T) in that game's index
order. Use the existing packed 64-bit `PGSet` words with zero tail padding. Represent S
= D once, whether the sets share storage or just compare equal. A fingerprint selects
candidate entries. A hit requires equality of all key words, lengths and player. Reading
or comparing packed sets costs O(⌈n/64⌉) in the worst case. Addresses, cardinalities,
host coordinates and hash equality alone cannot identify a query. The target and safe
set already encode everything the attractor uses from labels or priorities.
[Set representation](../src/pg_set.h#L8) · [Set operations](../src/pg_set.c)

Store only successful completed results, as immutable owned words. Copy the answer into
caller-owned storage with the usual replacement semantics. The recursive caller
intersects `escaping` in place, for example. Bypass caching if the output aliases an
input, so replacing it cannot overwrite a key under construction. Keep the public
functions' validation and ordinary totality check on their existing paths. Changing the
indexed game or its edges or owners ends the cache's lifetime. A real shave invalidates
any shortcut based on “current residual”. Exact entries remain valid for their original
D, including a verifier replay of that D. For this design, flush the solver cache on a
strict cut, keep it across a zero-removal attempt and bypass it in all verifier calls.
This preserves independent verification and bounds the lifetime of stale entries. A
nested domain matching across a cut is a deliberate miss.

For a concrete safe-set collision, let Even own v with its only edge to a self-loop x.
Take D = {v,x} and T = {x}. With S = D the answer contains v. With S = {x} the answer is
{x}. Omitting S gives a false hit even with identical D, T and player.

### Memory bound

Bound the optional cache by **8 MiB total**, including index, LRU links, alignment and
owned result words. A fixed-size arena with fixed slots makes the bound checkable.
Reserve room per slot for four arrays of W = ⌈n/64⌉ words and fixed metadata m. With b
bytes for buckets and arena bookkeeping, at most ⌊(8 MiB − b)/(32W + m)⌋ slots fit. Skip
a zero-slot cache and evict before inserting. On CABP a four-array slot costs 437,664
bytes before metadata. Charge the arena *within* the 2 GiB process limit. Limit it to
headroom above the solver's required working space, or reclaim it before a normal
allocation would fail or select a fallback backend. If neither condition can be
guaranteed, use zero slots. Check allocation arithmetic, bypass oversized entries, and
publish an entry only after a successful miss and successful copies.

### Soundness and observable behavior

For any admissible query, begin with W₀ = T. Obtain Wᵢ₊₁ by retaining Wᵢ. Add a p-owned
vertex in S if it has a D-successor in Wᵢ, and an opponent-owned vertex in S if all its
D-successors are in Wᵢ. This is an increasing sequence on a finite set. Every insertion
by the queue satisfies the rule. Conversely, every vertex enabled by an iteration is
found by the initial successor scan or by processing newly reached predecessors.
Opponent counters include exits from S that remain in D. Duplicate edges enter and leave
the counters with the same multiplicity. Thus the queue returns exactly the least fixed
point. Equality of the game and complete key gives equality of Wᵢ by induction,
including W₀, and hence equality of the answer. An empty target in a total domain and a
target equal to S are covered by the same argument.
[Queue and successor counters](../src/pg_attractor.c#L85)

Substitute the returned bitset wherever the solver consumes a scalar attractor. Induct
on the sequence of solver operations. The next comparison sees the same bit, so the same
vertex, child, fibre, host pair and residual are visited. Moves, Sets, lifts and early
returns have identical operands. The induction reaches the same two exact labellings,
materialized certificates, shave history and winners. Leave all caller-side counter
increments and trace emission in place, including the target, safe set, path and result
at the current call. Fused snapshots still run and still count their logical fibre
tests. Cache probes, hits, misses, physical queue executions, allocations, resident
bytes and timing can change. All existing solver counters, including certification
lifts, retain their meanings and values for a successful run under the same options.

## Restricting an old answer to the survivors

Even on a legitimate shave, intersection can omit newly attracted vertices. Take three
vertices x, z, v. Give x and z even-priority self-loops only, and let Odd own v with
successors x and z. For Even's target {x}, the full attractor is {x}, since Odd can
choose z. Shave the certified Even dominion {z}. Its Even attractor is exactly {z},
since Odd can choose x at v. Both games are total. In the residual {x,v}, Odd must move
to x, so the new Even attractor is {x,v}. The target survived intact.

For arbitrary induced total subgames the discrepancy can also go the other way. Let x
loop, z go only to x, and let Even own v with successors v and z. Even can reach x from
all three vertices. Delete z. In {x,v}, v has only its self-loop, so the restricted old
answer contains v while the new answer excludes it.

There is a narrower one-sided fact for an actual dominion shave with a fixed, wholly
surviving target T. A surviving p-vertex has no edge into the deleted p-attractor. The
opponent can stay in its own deleted attractor, by decreasing attraction rank and then
staying in its certified dominion. Thus that region is disjoint from the old p-attractor
to T. Every surviving p-vertex of positive old attraction rank retains a lower-ranked
witness. At surviving opponent vertices, deleting successors preserves the
all-successors condition. Induction on the old rank proves that the surviving part of
the old answer is a lower bound. The first example makes the inclusion strict. Changing
a host's target or safe set removes even the premise of this argument. The proposed
lookup uses exact equality and needs no seed from a prior residual.

A separate enumeration over all total three-vertex edge sets and ownerships checked the
one-sided inclusion for disjoint candidate dominions with the required stay strategies,
nonempty cuts and nonempty surviving targets. All 11,820 cases satisfied the inclusion
and 162 were strict.

## Measurement

The command was
`pg2adot --algorithm=lifting-sym --iter-shave --search=skip-chain-tab --format=stats GAME`,
with default verification, host limit and AD backend. All builds and solver runs used
`CC=/usr/bin/gcc CXX=/usr/bin/g++ ~/.local/bin/capped -m 3G -t 64`, one job. GCC 15.3.1
built the Meson release configuration with `-O3 -DNDEBUG`. The two large inputs were
`examples/cabp_swp.ehoa.pg` and `~/scratch/strahler/p4/games/n5.pg`. The fixture row
sums one independent solve per valid file in `tests/games`, including the `.gm` file.
The malformed `incomplete.pg` exited 3 at parsing, with zero solver calls.

A throwaway observer tagged every scalar call by site, host attempt and strict cut. It
interned the actual words of D, S and T using exact byte comparisons on hash matches,
then compared the three set IDs and player within one game. All calls still ran to
completion. The first occurrence is a miss. “All repeats” allows unlimited history
across the entire verified command, including the final verifier. “Solver repeats”
permits only earlier solving, certification-lift and shaving calls on the same residual
and excludes verifier calls at both ends. Per-query timings bracket the scalar
`pg_attractor_through` body, including its set and queue operations. The ordinary entry
point's totality test and caller work to construct D, S and T fall outside the bracket.

The fixture timer totals 200 fresh invocations per game after the key census, with a
monotonic-clock bracket corrected for the minimum back-to-back clock-read cost. An
independent build of the command ran each fixture 2,048 times for the CPU denominator
and the pooled gprof histogram. These small-game times include parsing and verification
in a warm process. CABP used thread CPU time per query and an independent one-run
command CPU denominator. Hashing, comparison of observed keys and logging are outside
the timed kernel. On n5, the same full run recorded keys, thread CPU intervals and the
gprof histogram. It used 5,636.49 CPU seconds, including 11.48 s measured in key
collection and logging. The table uses the resulting 5,625.01 s estimate. Using the
uncorrected denominator also gives 1.02% for exact repeats. No filename, family, source
formula or recorded outcome participates in equality or supplies an initial entry. The
gprof builds added `-pg` at link time only. Flat self percentages use samples in the
executable image, with 10 ms ticks. The bracket includes callees, and its denominator is
whole-command CPU.

| Input | Calls | Exact repeats (all) | Command CPU | All attractor time | Time in exact repeats (% of command) | gprof kernel self |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 31 valid test games, pooled | 3,118 | 2,155 (69.1%) | 2.838 ms | 0.615 ms | 0.414 ms (14.6%) | 16.0% |
| CABP | 300 | 151 (50.3%) | 16.53 s | 0.909 s | 0.326 s (1.97%) | 5.4% |
| n5 | 620,277 | 617,466 (99.55%) | ≈5,625.01 s | 57.486 s | 57.286 s (1.02%) | 1.04% |

Flat self samples in `ad_reach_compute`, `lift_block_avx2` and `fused` together
accounted for 63.5% on CABP and 94.9% on n5. An exact-set cache cannot skip these
snapshots. Multiplying the overall hit fraction by total AD reachability time would
charge the cache for work it never sees.

For the solver-only counts below, classify a repeated key by its most recent solver-side
occurrence. “Same attempt” includes recursion at different depths. “Across pairs” means
an earlier attempt with the same residual. “Across cut” requires an intervening strict
shrink and would miss with the proposed flush. A player swap contributes zero direct
matches in every row.

| Input | Solver calls | Same attempt | Across pairs on unchanged residual | Across a strict cut | Time in bounded solver hits (% of command) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 31 valid test games | 1,637 | 811 | 71 | 163 | 0.222 ms (7.83%) |
| CABP | 65 | 0 | 0 | 0 | 0 s (0%) |
| n5 | 619,344 | 609,848 | 6,947 | 0 | 52.069 s (0.93%) |

The last column replays an 8 MiB LRU with 4 KiB of index space, 96 bytes of metadata per
slot and the four word arrays above. It retains 882 hits on the fixtures, zero on CABP
and 513,823 on n5. Those times are the cost of the original computations on the retained
hits, before paying for hashing, comparisons, copies, insertion or eviction. Even
unlimited solver history on n5 reaches only 57.250 s. The identical-input counts include
queries with empty or full targets.

On the test games, `disagree_lifting_leaves.pg` supplies an across-pair example. A
child-closure query in one attempt reappears as a scalar validity query for the same
player on the next host. In `disagree_lifting_strahler.pg` such a nested query even
reappears after a strict cut. On CABP all 14 attempts used (1,0). Of its 151
whole-command repeats, 107 occur during final verification. The one solver-side call
matching an earlier query matches preprocessing verification. There are no
solver-to-solver hits on CABP.

## Go/no-go

**No-go. Drop 5c before the opt-in prototype.** The fixture pool clears the 5%
threshold, but the proposed cache could save at most 0.222 ms across 31 small games. On
the two large games, even sharing every exact scalar answer across verification and all
shaves covers only 1.97% and 1.02% of command CPU. Keeping verification independent
leaves zero on CABP and about 0.93% on n5 with the bounded design. The high call hit
rate on n5 offers too little time to justify lookup and copy costs.
