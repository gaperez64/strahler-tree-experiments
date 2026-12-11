#ifndef SCC_RANK_H
#define SCC_RANK_H 1

#include "pg_game.h"
#include "pg_set.h"

enum { SCC_CUT_BUDGET = 6 };

typedef struct {
  int raw_rank;
  int attractor_rank;
  bool raw_truncated;
  bool attractor_truncated;
} SCCRankEstimate;

typedef struct {
  SCCRankEstimate estimate;
  size_t k; /* Zero when the stall yields no probe. */
  size_t t;
} SCCProbe;

/* Both ranks are zero on an acyclic domain and -1 on allocation failure.
 * A truncated traversal found a cyclic SCC after the sixth cut. */
[[nodiscard]] SCCRankEstimate pg_scc_rank_estimate(PGGame const *game,
                                                   PGSet const *domain);

/* Rank of the cyclic SCCs after at most six priority cuts on each path.
 * An acyclic domain has rank zero. Returns -1 on allocation failure. */
[[nodiscard]] int pg_scc_rank(PGGame const *game, PGSet const *domain);

#endif
