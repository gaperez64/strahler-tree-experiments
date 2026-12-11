# SCC rank estimates

At the first stalled chain pass, the raw and attractor search orders compute two ranks on the
remaining vertices. Both use the same priority groups. Sort the priorities
present in the residual and merge consecutive entries of the same parity.
In each cyclic strongly connected component (SCC), take the vertices in its
highest group as the target. A singleton is cyclic if it has a self-loop.

The raw cut removes the target. The attractor cut also removes every vertex
from which the player of the target's **original priority parity** can force
a visit to the target inside this SCC. Group zero can be odd. Edges leaving
the SCC are ignored. One attracted internal successor suffices at a vertex
owned by that player. At an opponent vertex, all internal successors must
be attracted.

Recurse on the cyclic SCCs left by the cut. A component with no cyclic
children has rank one. Otherwise, take the largest child rank and add one
if at least two children attain it. The game takes the maximum over its
cyclic roots, or zero if it is acyclic. After six cuts, each surviving cyclic
component contributes one and sets the truncation flag for that traversal.
The stats prefix `r=… probe=…` gives the raw rank and the pair selected by the active order.
The attractor order and raw SCC with `--failed-frontier` also report
`attractor_rank`, `raw_truncated`, and `attractor_truncated`.

Compressing 64-bit priorities takes at most eight radix passes. For each rank,
one Kosaraju pass per depth finds the SCCs of all active vertices. Disjoint
SCCs share the DFS stack, which also serves as the attractor queue. Each
opponent vertex starts with a count of its internal outgoing edges, including
duplicates. Each matching predecessor edge decrements that count once while
the vertex is still outside the attractor.
Each component accounts for a distinct vertex in its top group. With
`B = 6`, both ranks together take `O((B+1)(n+m) + 8n)` time and `O(n)`
auxiliary space for a graph with `n` vertices and `m` edges.

## Why the estimate cannot certify a bound

In the eight-vertex fixture, vertices 0 through 5 belong to Odd and each can
move to vertex 6, whose priority is 3. Its local Odd-attractor consumes the
whole SCC. Even owns vertex 6 and can leave for the even sink 7. Raw peeling
exposes the separate loops at 2 and 4 and gives rank 2. Attractor peeling
gives rank 1, with neither traversal truncated. Zielonka finds that Even wins
all eight vertices. A fixed-host Even pass on the chain certifies only 6 and 7.
The host at `(k,t) = (2,1)` certifies all eight. An attractor rank of 1 can
therefore underestimate the host needed to certify the whole game in one
pass. Never use either structural estimate to prune parameter pairs.
[PGSolver fixture](../tests/games/scc_attractor_underestimate.pg)

The three-vertex regression game gives the same ranks, 2 and 1. There
Even owns all vertices and can always return to priority 2. A chain
certifies the whole game. [Solver checks](../tests/test_scc_rank.c)
