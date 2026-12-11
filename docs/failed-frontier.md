# Certified empty hosts in AD and Strahler PM search

`pg2adot --algorithm=lifting --search=ORDER --failed-frontier` can skip a
pair when both players' hosts have certified empty dominions on the current
residual game. It works with lexicographic, ratio and table orders, including
the monotone and skip-chain variants. The skip-chain orders require
`--iter-shave` as usual.

**Lemma A.** Fix a residual game, player and height. Write `D(U)` for the
vertices below TOP in the player's least valid labelling on host `U`. If
`U` embeds in `V` and `D(V)` is empty, then `D(U)` is empty.

**Proof.** Extend the rooted, level- and sibling-order-preserving embedding
to the leafy positions, mapping TOP to TOP. The image of the least valid
labelling on `U` is valid on `V`. The least valid labelling on `V` lies
pointwise below this image, so every vertex finite on `U` is finite on
`V`. Native AD computes this least labelling, including when seeded with
certified opponent wins. [Certificate transfer, lines 54–61 and
73–74](host-monotonicity.md#how-certificates-transfer).
[AD embedding lemma, lines 43–55](incremental-t.md#what-an-embedding-proves-and-what-it-does-not).

For a failure on `U(K,T,h)`, the embedded sources `U(k,t,h)` include
`k = K, t <= T` and `k < K <= h, t + k - 1 <= T`. Every host with `k = 1`
or `t = 0` is a chain of the same height and also embeds. The solver uses
`min(global k, h_p, t_full + 1)` for **each** occurrence of a rank in these
inequalities. Even and Odd can therefore cover different parts of the grid.
[Embedding conditions, lines 3–12](host-monotonicity.md#when-larger-host-parameters-preserve-a-certificate).

**Universality at the full budget.** Let `n` count vertices in the original
host domain and `t_full = floor(log2 n)`. If `T = t_full` and the target
host is universal for decompositions of rank at most `K` at this player's
height, its failure rules out all source ranks `k <= K`, for every budget.

**Proof.** A nonempty source labelling gives a certificate on the occupied
part of its host. Each occupied leaf accounts for at least one distinct
vertex, hence there are at most `n` leaves. Pruning empty children preserves
the order and can only decrease the Strahler number. In the U/V construction
all children except possibly the middle U child have rank at most `k-1`,
and that middle child has rank at most `k`, by induction. Chains have rank
one. Thus the occupied tree has rank at most `k`. Unary padding to the
player's height preserves both bounds. Universality embeds this certificate
in the target, and Lemma A's labelling argument gives a nonempty dominion
there. The theorem concerns the occupied certificate. Whole-host inclusion
at a common budget across ranks would be stronger and can fail.
[Certificate-size bound, lines 90–94](host-monotonicity.md#how-certificates-transfer).
[U/V child lists](../scripts/incremental_t.py#L22-L39).
[Universality for bounded rank](../src/ad_lift_solve.h#L17-L23).
[Sharpness, lines 96–113](host-monotonicity.md#the-height-independent-bound-is-sharp).

**One player and both players.** A player with an empty winning region fails
even on a universal host. Their failure alone gives no lower bound for
solving the game. A pair skip requires both lookups to succeed on the same
residual. If both players fail at full budget and at their respective rank
bounds, every candidate whose effective ranks lie within both bounds fails
on that residual. For each skipped pair, the baseline round would have
returned two empty dominions, removed zero vertices and advanced to the same
successor. Induction over the search order preserves every productive
round, its certificates and the result
within the original leaf and parameter caps. An external time limit can
interrupt the two runs at different points.

The solver records completed lifts after both passes of the pair succeed.
A genuine shave clears both bitsets. The existing identical-host
`known_empty` shortcut keeps its own state. A budget rejection, an
interrupted pass and a reused empty outcome supply no new frontier bits.
Stats list each skipped pair after the number of completed pair attempts.
JSON carries the same positions in `frontier_skips`. A trace emits
`frontier_skipped` in place of all lifting and shaving events for that pair.

**Validator limits.** Replay checks whether a recorded history follows the
solver rules. Establishing that the solver produced that history requires
separate evidence. Raw SCC traces that omit the probe decision carry no rank,
so replay needs the companion stats to check which probe the rank implies.

## Why Lemma A applies to Strahler PM

Fix the player and the active subgame of one pass. A finite measure is a
leaf of the canonical host of height `depth + 1`. Its progress constraint
compares prefixes at the vertex priority. The player's vertices take the
minimum over active successors, and opponent vertices take the maximum.
At a strict priority, `strpm_successor` chooses the first leaf with a
strictly greater prefix, or TOP if there is none. At a nonstrict priority,
`strpm_truncate` fills the retained prefix with its first canonical suffix.
This last step matters when the host has several leaves with the same prefix.
[Scalar successor and truncation](../src/strpm.c#L41-L100).
[Edge progress and vertex lifting](../src/pm_lift.c#L209-L280).

Start at the first leaf everywhere. If the current labelling lies below a
valid labelling, every required successor prefix lies below the corresponding
bound there. Taking the owner's minimum or maximum and choosing the first
admissible completion preserves that inequality. A strict increase therefore
stays below every valid labelling. The finite worklist first sweeps all
active vertices and revisits predecessors of each increase. At an opponent
vertex, only a successor whose measure increased can raise the maximum.
At termination
all constraints hold, which proves leastness. A certified opponent win can
safely start at TOP in a non-shaving pass: a finite measure there would
certify a win for this player. The packed kernel uses the same prefix
comparison, successor and canonical completion. The finite-leaf oracle
checks the scalar and packed results against synchronous least lifting.
[Worklist and seeds](../src/pm_lift.c#L384-L480).
[Packed lifting](../src/strpm_simd.c#L385-L440).
[Independent oracle](../tests/test_bounded_strpm.py).

A level-preserving ordered embedding preserves these prefix comparisons,
including strict ones. Hence each nonempty finite PM certificate transfers
and the target's least labelling finds a finite vertex. This proves Lemma A
for unfixed Strahler PM, including the original PM parameter order.
Succinct PM uses a bit budget and has no `U(k,t,h)` search to prune.
A fixed host has no subsequent candidate. Both modes reject the flag.

PM removes Even's attractor before lifting Odd. After a successful round
the solver applies the two pass outcomes in that order, clearing both
frontiers at each actual removal. Thus an empty Odd pass after an Even
shave can certify hosts on the new residual. The retained identical-host
shortcut supplies no new evidence. Skips advance the queue without a
visitor call or a round of measures. Single-player frontier skips are
deferred: the AD label replay and PM round visitor currently reconstruct
a pair of player results for every real attempt.
[PM pass order and frontier updates](../src/pm_solve.c).

## PM salvage credit

At the first empty chain round, the remaining `skip-chain-tab` candidates
are exactly the positive rectangle with global `k >= 2` and `t >= 1`.
For each player, count the unvisited candidates whose effective host would
gain a frontier bit if the probe failed. Exclude the probe host itself,
including later pairs clamped to that same host: doing its one pass early
saves no extra lift. Existing frontier bits also earn zero. The two
numbers count baseline player passes. Actual pruning still requires both
players to be certified on the same residual.

With `--salvage-gate`, zero total credit rejects the probe. For example,
after a chain stall a failed `(2,1)` cannot eliminate a fresh higher-rank
host. A failed `(4,3)` can eliminate `(3,1)` and `(2,2)`. The gate only
decides whether to try the probe. A zero-credit host can still solve the
game, and the table can still select it later.
[Credit and queue insertion](../src/scc_probe.c).
