#define _POSIX_C_SOURCE 200809L
#include "scc_probe.h"
#include <time.h>

bool scc_probe_prepare(SCCProbe *probe, ParameterQueue const *queue,
                       PGGame const *game, PGSet const *domain,
                       bool attractor) {
  struct timespec start, end;
  clock_gettime(CLOCK_MONOTONIC, &start);
  probe->estimate = pg_scc_rank_estimate(game, domain);
  clock_gettime(CLOCK_MONOTONIC, &end);
  probe->seconds = (double)(end.tv_sec - start.tv_sec) +
                   (double)(end.tv_nsec - start.tv_nsec) / 1e9;
  int const rank =
      attractor ? probe->estimate.attractor_rank : probe->estimate.raw_rank;
  if (rank < 0)
    return false;
  if (rank < 2) {
    probe->rejection = "rank_below_two";
  } else {
    size_t const k = (size_t)rank < queue->k_max ? (size_t)rank : queue->k_max;
    size_t const t =
        (size_t)(rank - 1) < queue->t_max ? (size_t)(rank - 1) : queue->t_max;
    probe->candidate = (ParameterPair){.k = k, .t = t};
    if (queue->seen[k * queue->width + t] & 2)
      probe->rejection = "already_tried";
  }
  return true;
}

/* skip-chain-tab eventually visits exactly the positive rectangle k>=2,t>=1
 * after its chain. Exclude each player's probe host, including aliases under
 * its height clamp. */
void scc_probe_credit(SCCProbe *probe, ParameterQueue const *queue,
                      FailedHostFrontier const *frontier) {
  ParameterPair const q = probe->candidate;
  probe->credit_computed = true;
  if (!q.k)
    return;
  for (size_t p = 0; p < 2; ++p) {
    size_t const target = frontier_effective_k(frontier, p, q.k);
    for (size_t k = 2; k <= queue->k_max; ++k) {
      size_t const rank = frontier_effective_k(frontier, p, k);
      uint64_t const fresh =
          failed_frontier_mask(rank, target, q.t, frontier->t_full, true) &
          ~frontier->failed[p][rank];
      for (size_t t = 1; t <= queue->t_max; ++t) {
        if ((rank != target || t != q.t) &&
            !(queue->seen[k * queue->width + t] & 2) &&
            (fresh & (UINT64_C(1) << t)))
          ++probe->credit[p];
      }
    }
  }
}

void scc_probe_schedule(SCCProbe *probe, ParameterQueue *queue) {
  if (probe->rejection != nullptr) {
    parameter_table_advance(queue);
    return;
  }
  queue->ordered = probe->candidate;
  queue->ordered_prefix = false;
  probe->k = queue->ordered.k;
  probe->t = queue->ordered.t;
  queue->seen[probe->k * queue->width + probe->t] |= 2;
}

static void json_pair(FILE *out, size_t k, size_t t) {
  if (k)
    fprintf(out, "[%zu,%zu]", k, t);
  else
    fputs("null", out);
}

void scc_probe_json(FILE *out, SCCProbe const *probe) {
  SCCRankEstimate const e = probe->estimate;
  fprintf(
      out,
      "{\"scc_raw_rank\":%d,\"scc_attractor_rank\":%d,\"scc_raw_truncated\":%s,"
      "\"scc_attractor_truncated\":%s,\"scc_probe_candidate\":",
      e.raw_rank, e.attractor_rank, e.raw_truncated ? "true" : "false",
      e.attractor_truncated ? "true" : "false");
  json_pair(out, probe->candidate.k, probe->candidate.t);
  fputs(",\"scc_probe_selected\":", out);
  json_pair(out, probe->k, probe->t);
  fputs(",\"scc_probe_rejection_reason\":", out);
  if (probe->rejection)
    fprintf(out, "\"%s\"", probe->rejection);
  else
    fputs("null", out);
  fputs(",\"scc_probe_salvage_credit\":", out);
  if (probe->credit_computed)
    fprintf(out, "[%zu,%zu]", probe->credit[0], probe->credit[1]);
  else
    fputs("null", out);
  fprintf(out, ",\"scc_prepass_seconds\":%.9f}", probe->seconds);
}

void scc_probe_stats(void *stream, SCCProbe const *probe) {
  FILE *out = stream;
  SCCRankEstimate const e = probe->estimate;
  fprintf(out, "scc-rank: r=%d probe=", e.raw_rank);
  if (probe->k)
    fprintf(out, "(%zu,%zu)", probe->k, probe->t);
  else
    fputs("none", out);
  fprintf(out, " attractor_rank=%d raw_truncated=%d attractor_truncated=%d\n",
          e.attractor_rank, e.raw_truncated, e.attractor_truncated);
  fputs("scc-decision: ", out);
  scc_probe_json(out, probe);
  fputc('\n', out);
}
