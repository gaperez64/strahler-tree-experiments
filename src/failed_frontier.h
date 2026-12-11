#ifndef FAILED_FRONTIER_H
#define FAILED_FRONTIER_H 1

#include <stdlib.h>
#include <string.h>

#include "pg_game.h"

typedef struct {
  size_t certified_empty;
  size_t known_empty;
  size_t skipped_pairs;
} FrontierCounts;

static inline void frontier_counts_json(FILE *out, FrontierCounts counts) {
  fprintf(out,
          "\"certified_empty_passes\":%zu,\"frontier_skipped_pairs\":%zu,"
          "\"frontier_skipped_player_passes\":%zu,\"known_empty_passes\":%zu",
          counts.certified_empty, counts.skipped_pairs,
          2 * counts.skipped_pairs, counts.known_empty);
}

static inline void frontier_counts_stats(FILE *out, FrontierCounts counts) {
  fprintf(
      out,
      "failed-frontier: certified_empty_passes=%zu frontier_skipped_pairs=%zu "
      "frontier_skipped_player_passes=%zu known_empty_passes=%zu\n",
      counts.certified_empty, counts.skipped_pairs, 2 * counts.skipped_pairs,
      counts.known_empty);
}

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
  if (t_full >= 64 || even_k > t_full + 2 || odd_k > t_full + 2) {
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

static inline uint64_t failed_frontier_mask(size_t k, size_t target_k,
                                            size_t target_t, size_t t_full,
                                            bool universal) {
  size_t t = 0; /* Every zero-budget host is a chain. */
  if (k == 1 || (universal && target_t == t_full && k <= target_k)) {
    t = t_full;
  } else if (k == target_k) {
    t = target_t;
  } else if (k < target_k && target_t >= k - 1) {
    t = target_t - (k - 1);
  }
  return frontier_prefix(t);
}

static inline size_t frontier_effective_k(FailedHostFrontier const *frontier,
                                          size_t p, size_t k) {
  return k < frontier->k_max[p] ? k : frontier->k_max[p];
}

/* Both k arguments (record and lookup) are actual, height-clamped ranks.
 * universal means the host is universal for certificates of this rank on
 * the original host domain. See docs/failed-frontier.md. */
static inline void failed_frontier_record_empty(FailedHostFrontier *frontier,
                                                PGPlayer p, size_t target_k,
                                                size_t target_t,
                                                bool universal) {
  for (size_t k = 1; k <= frontier->k_max[p]; k++) {
    frontier->failed[p][k] |= failed_frontier_mask(k, target_k, target_t,
                                                   frontier->t_full, universal);
  }
}

static inline bool failed_frontier_contains(FailedHostFrontier const *frontier,
                                            PGPlayer p, size_t k, size_t t) {
  return (frontier->failed[p][k] & (UINT64_C(1) << t)) != 0;
}

#endif
