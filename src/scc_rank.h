#ifndef SCC_RANK_H
#define SCC_RANK_H 1

#include "parameter_pair.h"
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
  ParameterPair candidate;
  char const *rejection;
  size_t credit[2];
  bool credit_computed;
  double seconds;
  size_t k; /* Zero when the stall yields no probe. */
  size_t t;
} SCCProbe;

typedef void (*SCCProbeReport)(void *context, SCCProbe const *probe);
void scc_probe_json(FILE *out, SCCProbe const *probe);
void scc_probe_stats(void *stream, SCCProbe const *probe);

/* Both ranks are zero on an acyclic domain and -1 on allocation failure.
 * A truncated traversal found a cyclic SCC after the sixth cut. */
[[nodiscard]] SCCRankEstimate pg_scc_rank_estimate(PGGame const *game,
                                                   PGSet const *domain);

/* Rank of the cyclic SCCs after at most six priority cuts on each path.
 * An acyclic domain has rank zero. Returns -1 on allocation failure. */
[[nodiscard]] int pg_scc_rank(PGGame const *game, PGSet const *domain);

#endif
