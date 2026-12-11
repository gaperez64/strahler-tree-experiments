# Certified empty hosts in AD search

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
