# Can a larger host start from the previous labelling?

An embedding gives an **upper bound** on the least labelling of the larger
host. Copying that bound into an upward lift can leave winning vertices at TOP.
This already happens on a single residual game for both AD and Strahler PM.

## Certificate transfer

Fix a player P, a total active subgame, and the priorities used by both passes.
Let H1 = U(k,t,h) and H2 = U(K,T,h) be that player's hosts. A rooted,
level- and sibling-order-preserving embedding exists when K = k and T >= t,
or when k < K <= h and T >= t+k-1. A chain source (k = 1 or t = 0)
embeds in any host of the same height. These sufficient conditions apply to
the actual hosts of each player. [Host monotonicity](host-monotonicity.md)

For AD, let r be the smallest priority of P's parity at least as large as
the maximum priority in the initial host domain. Then h = (r-P)/2 + 1 and
the search uses min(requested k, h, floor(log2 n)+1), where n is the
initial host-domain size. For PM, with normalized game maximum d, the depth
is floor((d+1)/2) for Even and floor(d/2)+1 for Odd. The host has h = depth+1
levels, and PM clamps the search pair's k to h. The table search already
caps k at floor(log2 n)+1. Apply the same clamps to K. In particular, a
change in the global pair can leave one player's host identical.
[AD host selection](../src/ad_lift_solve.c) · [PM search](../src/pm_solve.c) ·
[PM host selection](../src/pm_lift.c)

**Lemma.** Let e be such an embedding, extended by e(TOP) = TOP. For AD
lifting or Strahler PM for P, write μ1 and μ2 for the respective cold least
fixed points on this subgame. Then μ2(v) ≤ e(μ1(v)) at every active vertex v.

**Proof.** In AD, map each regular node, its minus position and each child's
plus position to their counterparts. This preserves order, levels, priority
compatibility and the after boundary of each mapped regular node. A successor
passes a regular edge test before embedding exactly when it passes afterwards.
At a mapped lazy position the sets of vertices strictly below and at or below
it are identical in the two labellings. The same strategy reaches the former
inside the latter. In PM, the tree embedding preserves equality and strict
order of leaf prefixes at each priority cutoff. Every required strict or
nonstrict comparison along an edge still holds. In both cases the same
successors witness existential tests, and every universal test still holds.
Thus e(μ1) is valid on H2. Leastness of μ2 gives the inequality.
[AD validity and lifting](incremental-t.md) · [Strahler PM certificate transfer](host-monotonicity.md#how-certificates-transfer)

An upward iteration from a compatible seed σ can reach μ2 only if σ ≤ μ2.
This condition also suffices. Monotonicity keeps every iterate below μ2,
and the finite ascending iteration ends at a fixed point, hence at μ2.
Starting at e(μ1) leaves it fixed since every vertex there is already valid.
The proposed lower bound would therefore require equality everywhere.

## A stalled pass on four vertices

Every vertex belongs to Odd. The priorities are already compact.

| Vertex | Priority | Successors |
| --- | ---: | --- |
| a | 0 | a, r |
| x | 1 | a |
| b | 0 | b, x |
| r | 2 | b |

Even wins from every vertex. A cycle visiting x passes through r, and each
cycle avoiding r and x is a priority-0 self-loop. The game is strongly
connected and Odd owns every edge choice, so a nonempty Even dominion must
contain all four vertices.

For Even, both engines have h = 2. Compare (k,t) = (1,0) with (K,T) = (2,1).
The old host has one child and the new host has three ordered children.

* **AD.** In a finite labelling the opponent-controlled self-loops at a and b
  force both onto regular level-0 children. Vertex x must have a lazy label
  above a to reach a lower label (a can stay on its self-loop). On the chain
  this puts x at or above the only child's after boundary. The edge b → x
  fails the regular test. In the larger host, label r at the root, a at the
  first child, x at that child's plus position and b at the second child.
  All four labels are valid.
* **PM.** On the chain, the strict priority-1 comparison on x → a fails for
  the sole finite leaf. In the larger host assign the first leaf to r and a
  and the second to b and x. The edge x → a decreases strictly, priority 0
  requires a nonstrict comparison at full depth, and priority 2 compares
  empty prefixes. This is a finite measure. The lift at x also shows where
  commutation fails. Map the chain leaf to the first leaf and initialize all
  vertices there. Lifting x on the chain gives TOP. Lifting x after embedding
  gives the second leaf, strictly below the image of the old lift.

Hence Even's old least labelling is everywhere TOP and its new least
labelling is everywhere finite. Every TOP-preserving embedding fails the
proposed inequality, regardless of which child receives the chain. Odd can
certify nothing, so the first pair stalls without shaving a vertex. Seeding
both players from this pass would retain an empty result on the larger host.
In depth-first position order, the cold AD pass takes five short lifts and
settles at (2,4,5,0) on (a,x,b,r). Starting at the image (11,11,11,11)
takes zero lifts and certifies zero vertices.
[Explicit host test](../tests/test_research.py)

The same obstruction occurs at fixed k with positive t. Replace a and b
by four priority-0 self-loops in a row. From each loop except the first,
add a path through a priority-1 vertex to the preceding loop. The first
loop has an edge to r, and r points to the last. For AD each path needs a
plus position between the two regular children. For PM the priority-1 edge
forces a strict decrease between the two leaves. Four ordered children
suffice in both cases. U(2,1,2) has three and U(2,2,2) has seven, so
increasing t alone also takes every Even label from TOP to finite.

## Shaving and certified TOP

Adjoin an isolated Even-owned priority-0 self-loop. The chain can now certify
and shave that vertex. Its removal leaves the four vertices above, with the
same edges, priorities and Even host height. Restricting the first labelling
to the survivors still gives four TOPs. Repeating the chain pass after the
shave gives the same four TOPs before advancing. The regression fixture
numbers a, x, b and r from 0 to 3 and the isolated vertex 4.
[Five-vertex game](../tests/games/reverse_seed_stall.pg)

In fact, each shaving round removes every vertex with a finite label for
either player. On a stall the old labellings are already all TOP on the
active game. In both cases the proposed image assigns TOP to every survivor.
Any later pass that certifies even one survivor disproves the lower bound on
that coordinate. Certificate restriction preserves a witness for vertices
already certified. [Certificate transfer after shaving](host-monotonicity.md#how-certificates-transfer)

PR #55 seeds TOP only for certified opponent wins. Such a vertex must be
TOP in every valid labelling for P because finite vertices form a P dominion.
In an AD shaving round Odd can use Even's certificate on the shared residual.
PM shaves Even's attractor before Odd lifts and uses its certified-opponent
seed on searches without shaving. A pointwise maximum preserves a lower
bound when both operands are lower bounds. Here the maximum retains all four
erroneous TOPs. The example excludes the proposed seed for AD lifting and
Strahler PM. The single-player lemma also gives no initialization rule for
the coupled AD-sym algorithm.
[Certified-opponent seeding](incremental-t.md#projections-and-a-useful-lower-seed)

On CABP SWP both AD search orders finish in 14 rounds on the chain, so a
larger-host seed would never be used. On plain Nester-5 the chain stalls
with 27,416 vertices left. AD's SCC probe then certifies all 27,416 for
Even at (3,2). Copying the previous labelling would miss the whole residual.
