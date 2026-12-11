#ifndef FAILED_FRONTIER_H
#define FAILED_FRONTIER_H 1

#include <stdlib.h>
#include <string.h>

#include "pg_game.h"

/* One residual game, with fixed heights and the original domain's t_full. */
typedef struct {
  uint64_t *failed[2];
  size_t k_max[2];
  size_t t_full;
} FailedHostFrontier;

static inline void failed_frontier_destroy(FailedHostFrontier *frontier) {
  free(frontier->failed[0]);
  free(frontier->failed[1]);
  *frontier = (FailedHostFrontier){0};
}

[[nodiscard]] static inline bool
failed_frontier_init(FailedHostFrontier *frontier, size_t even_k, size_t odd_k,
                     size_t t_full) {
  *frontier = (FailedHostFrontier){.k_max = {even_k, odd_k}, .t_full = t_full};
  if (t_full >= 64 || even_k > t_full + 1 || odd_k > t_full + 1) {
    return false;
  }
  for (size_t p = 0; p < 2; p++) {
    frontier->failed[p] = calloc(frontier->k_max[p] + 1, sizeof(uint64_t));
    if (frontier->failed[p] == nullptr) {
      failed_frontier_destroy(frontier);
      return false;
    }
  }
  return true;
}

static inline void failed_frontier_reset(FailedHostFrontier *frontier) {
  for (size_t p = 0; p < 2; p++) {
    memset(frontier->failed[p], 0, (frontier->k_max[p] + 1) * sizeof(uint64_t));
  }
}

static inline uint64_t frontier_prefix(size_t t) {
  return UINT64_MAX >> (63 - t);
}

/* Both k arguments (record and lookup) are actual, height-clamped ranks.
 * universal means the host is universal for certificates of this rank on
 * the original host domain. See docs/failed-frontier.md. */
static inline void failed_frontier_record_empty(FailedHostFrontier *frontier,
                                                PGPlayer p, size_t target_k,
                                                size_t target_t,
                                                bool universal) {
  for (size_t k = 1; k <= frontier->k_max[p]; k++) {
    size_t t = 0; /* Every zero-budget host is a chain. */
    if (k == 1 ||
        (universal && target_t == frontier->t_full && k <= target_k)) {
      t = frontier->t_full;
    } else if (k == target_k) {
      t = target_t;
    } else if (k < target_k && target_t >= k - 1) {
      t = target_t - (k - 1);
    }
    frontier->failed[p][k] |= frontier_prefix(t);
  }
}

static inline bool failed_frontier_contains(FailedHostFrontier const *frontier,
                                            PGPlayer p, size_t k, size_t t) {
  return (frontier->failed[p][k] & (UINT64_C(1) << t)) != 0;
}

#endif
