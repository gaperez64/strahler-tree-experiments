#include "scc_rank.h"

#include <stdlib.h>

typedef struct {
  size_t priority;
  size_t parent;
  union {
    size_t edge;      /* Next edge during forward DFS. */
    size_t remaining; /* Internal outgoing edges still outside the attractor. */
  };
} Vertex;

typedef struct {
  size_t parent;
  int max_child;
  int rank;
} Component;

typedef struct {
  Vertex *vertices;
  unsigned char *state;
  size_t *stack;
  size_t *order;
  Component *components;
} Workspace;

enum { INACTIVE, ACTIVE, FINISHED };

/* Radix-sort just the present priorities, including sparse 64-bit inputs.
 * The two index buffers become DFS scratch after compression. */
static void compress(PGGame const *game, PGSet const *domain, Vertex *vertices,
                     size_t *order, size_t *scratch) {
  size_t count = 0;
  uint64_t priority_bits = 0;
  for (size_t v = pg_set_next(domain, 0); v != SIZE_MAX;
       v = pg_set_next(domain, v + 1)) {
    order[count++] = v;
    priority_bits |= game->vertices[v].priority;
  }
  for (unsigned shift = 0; priority_bits != 0;
       priority_bits >>= 8, shift += 8) {
    size_t offsets[256] = {0};
    for (size_t i = 0; i < count; ++i) {
      offsets[(game->vertices[order[i]].priority >> shift) & 255]++;
    }
    size_t end = 0;
    for (size_t i = 0; i < 256; ++i) {
      size_t const start = end;
      end += offsets[i];
      offsets[i] = start;
    }
    for (size_t i = 0; i < count; ++i) {
      size_t const v = order[i];
      scratch[offsets[(game->vertices[v].priority >> shift) & 255]++] = v;
    }
    size_t *swap = order;
    order = scratch;
    scratch = swap;
  }
  size_t group = 0;
  for (size_t i = 0; i < count; ++i) {
    size_t const v = order[i];
    if (i && (game->vertices[v].priority % 2 !=
              game->vertices[order[i - 1]].priority % 2)) {
      group++;
    }
    vertices[v].priority = group;
  }
}

/* Kosaraju forward pass. Resume each vertex at its next outgoing edge. */
static size_t finish_order(PGGame const *game, unsigned char *state,
                           Vertex *vertices, size_t *stack, size_t *order) {
  size_t count = 0;
  for (size_t root = 0; root < game->vertex_count; root++) {
    if (state[root] != ACTIVE) {
      continue;
    }
    state[root] = FINISHED;
    vertices[root].edge = game->succ_offsets[root];
    stack[0] = root;
    size_t depth = 1;
    while (depth) {
      size_t const v = stack[depth - 1];
      if (vertices[v].edge == game->succ_offsets[v + 1]) {
        order[count++] = v;
        depth--;
        continue;
      }
      size_t const to = game->successors[vertices[v].edge++];
      if (state[to] == ACTIVE) {
        state[to] = FINISHED;
        vertices[to].edge = game->succ_offsets[to];
        stack[depth++] = to;
      }
    }
  }
  return count;
}

/* All members have parent id. The raw cut already marked the targets
 * inactive. Compact them into the front of members to start the queue. */
static void peel_attractor(PGGame const *game, Workspace *work, size_t count,
                           size_t id, PGPlayer player) {
  size_t *queue = work->stack;
  size_t tail = 0;
  for (size_t i = 0; i < count; ++i) {
    size_t const v = queue[i];
    if (work->state[v] == INACTIVE) {
      queue[tail++] = v;
    } else if (game->vertices[v].owner != player) {
      /* Ignore exits from this SCC. Count duplicate internal edges once per
       * occurrence, matching the predecessor lists below. */
      size_t remaining = 0;
      for (size_t e = game->succ_offsets[v]; e < game->succ_offsets[v + 1];
           ++e) {
        remaining += work->vertices[game->successors[e]].parent == id;
      }
      work->vertices[v].remaining = remaining;
    }
  }
  for (size_t head = 0; head < tail; ++head) {
    size_t const v = queue[head];
    for (size_t e = game->pred_offsets[v]; e < game->pred_offsets[v + 1]; ++e) {
      size_t const from = game->predecessors[e];
      if (work->state[from] == ACTIVE && work->vertices[from].parent == id &&
          (game->vertices[from].owner == player ||
           --work->vertices[from].remaining == 0)) {
        work->state[from] = INACTIVE;
        queue[tail++] = from;
      }
    }
  }
}

/* The reverse pass collects a whole SCC in members. Surviving vertices
 * remember this component for the next cut. */
static void cut_component(PGGame const *game, size_t root, Workspace *work,
                          size_t *component_count, bool frontier,
                          bool attractor) {
  unsigned char *state = work->state;
  Vertex *vertices = work->vertices;
  size_t *members = work->stack;
  size_t count = 1;
  members[0] = root;
  state[root] = INACTIVE;
  size_t top = root;
  bool self_loop = false;
  for (size_t i = 0; i < count; ++i) {
    size_t const v = members[i];
    if (vertices[v].priority > vertices[top].priority) {
      top = v;
    }
    for (size_t edge = game->pred_offsets[v]; edge < game->pred_offsets[v + 1];
         ++edge) {
      size_t const from = game->predecessors[edge];
      self_loop |= from == v;
      if (state[from] == FINISHED) {
        state[from] = INACTIVE;
        members[count++] = from;
      }
    }
  }
  if (count == 1 && !self_loop) {
    return;
  }
  size_t const id = (*component_count)++;
  work->components[id] =
      (Component){.parent = vertices[root].parent, .rank = 1};
  if (frontier) {
    return;
  }
  for (size_t i = 0; i < count; ++i) {
    size_t const v = members[i];
    vertices[v].parent = id;
    if (vertices[v].priority < vertices[top].priority) {
      state[v] = ACTIVE;
    }
  }
  if (attractor) {
    /* Group zero may be odd. Only the original priority gives the player. */
    peel_attractor(game, work, count, id, game->vertices[top].priority % 2);
  }
}

static int rank_cuts(PGGame const *game, PGSet const *domain, Workspace *work,
                     bool attractor, bool *truncated) {
  for (size_t v = 0; v < game->vertex_count; ++v) {
    work->state[v] = pg_set_contains(domain, v) ? ACTIVE : INACTIVE;
    work->vertices[v].parent = SIZE_MAX;
  }
  size_t count = 0;
  /* Deletions can split an SCC but never merge two parents. One SCC pass
   * finds the children of all parents at this depth. */
  for (unsigned cut = 0; cut <= SCC_CUT_BUDGET; ++cut) {
    size_t finished = finish_order(game, work->state, work->vertices,
                                   work->stack, work->order);
    if (!finished) {
      break;
    }
    size_t const before = count;
    while (finished) {
      size_t const root = work->order[--finished];
      if (work->state[root] == FINISHED) {
        cut_component(game, root, work, &count, cut == SCC_CUT_BUDGET,
                      attractor);
      }
    }
    if (cut == SCC_CUT_BUDGET) {
      *truncated = count != before;
    }
  }
  int rank = 0;
  while (count) {
    Component const child = work->components[--count];
    if (child.parent == SIZE_MAX) {
      if (child.rank > rank) {
        rank = child.rank;
      }
    } else {
      Component *parent = &work->components[child.parent];
      if (child.rank > parent->max_child) {
        parent->max_child = child.rank;
        parent->rank = child.rank;
      } else if (child.rank == parent->max_child) {
        parent->rank = child.rank + 1;
      }
    }
  }
  return rank;
}

SCCRankEstimate pg_scc_rank_estimate(PGGame const *game, PGSet const *domain) {
  if (pg_set_empty(domain)) {
    return (SCCRankEstimate){0};
  }
  size_t const n = game->vertex_count;
  Workspace work = {
      .vertices = calloc(n, sizeof(*work.vertices)),
      .state = calloc(n, sizeof(*work.state)),
      .stack = calloc(n, sizeof(*work.stack)),
      .order = calloc(n, sizeof(*work.order)),
      /* Each component accounts for a distinct vertex in its highest group. */
      .components = calloc(n, sizeof(*work.components)),
  };
  SCCRankEstimate estimate = {.raw_rank = -1, .attractor_rank = -1};
  if (work.vertices && work.state && work.stack && work.order &&
      work.components) {
    compress(game, domain, work.vertices, work.order, work.stack);
    estimate.raw_rank =
        rank_cuts(game, domain, &work, false, &estimate.raw_truncated);
    estimate.attractor_rank =
        rank_cuts(game, domain, &work, true, &estimate.attractor_truncated);
  }
  free(work.components);
  free(work.order);
  free(work.stack);
  free(work.state);
  free(work.vertices);
  return estimate;
}

int pg_scc_rank(PGGame const *game, PGSet const *domain) {
  return pg_scc_rank_estimate(game, domain).raw_rank;
}
