#include <assert.h>

#include "failed_frontier.h"
#include "ordered_tree.h"
#include "stree.h"

/* Match ordered children greedily. An earlier feasible match leaves all the
 * choices that a later match would have left for the remaining siblings. */
static bool embeds(OrderedTreeNode const *source,
                   OrderedTreeNode const *target) {
  size_t next = 0;
  for (size_t i = 0; i < source->child_count; i++) {
    while (next < target->child_count &&
           !embeds(source->children[i].child, target->children[next].child)) {
      next++;
    }
    if (next == target->child_count) {
      return false;
    }
    next++;
  }
  return true;
}

static void grid(size_t h) {
  enum { T_FULL = 3 };
  OrderedTreeNode *trees[5][T_FULL + 1] = {0};
  FailedHostFrontier frontier = {0};
  assert(failed_frontier_init(&frontier, h, h, T_FULL));
  for (size_t k = 1; k <= h; k++) {
    for (size_t t = 0; t <= T_FULL; t++) {
      char *stream = stree_leaf_stream((int)k, (int)t, (int)h);
      OrderedTreeError error = {0};
      assert(stream &&
             ordered_tree_parse_leaf_stream(stream, &trees[k][t], &error));
      free(stream);
    }
  }
  for (size_t target_k = 1; target_k <= h; target_k++) {
    for (size_t target_t = 0; target_t <= T_FULL; target_t++) {
      for (size_t universal = 0; universal <= 1; universal++) {
        failed_frontier_reset(&frontier);
        failed_frontier_record_empty(&frontier, PG_ODD, target_k, target_t,
                                     universal != 0);
        for (size_t k = 1; k <= h; k++) {
          for (size_t t = 0; t <= T_FULL; t++) {
            bool const embedding = k == 1 || t == 0 ||
                                   (target_k == k && target_t >= t) ||
                                   (k < target_k && target_t >= t + k - 1);
            bool const bounded =
                universal && target_t == T_FULL && k <= target_k;
            assert(failed_frontier_contains(&frontier, PG_ODD, k, t) ==
                   (embedding || bounded));
            assert(!failed_frontier_contains(&frontier, PG_EVEN, k, t));
            if (embedding) {
              assert(embeds(trees[k][t], trees[target_k][target_t]));
            }
          }
        }
      }
    }
  }
  for (size_t k = 1; k <= h; k++) {
    for (size_t t = 0; t <= T_FULL; t++) {
      ordered_tree_destroy(trees[k][t]);
    }
  }
  failed_frontier_destroy(&frontier);
}

int main(void) {
  for (size_t h = 1; h <= 4; h++) {
    grid(h);
  }
  FailedHostFrontier frontier = {0};
  assert(failed_frontier_init(&frontier, 4, 3, 63));
  /* A global (4,3) failure is (3,3) for the shorter Odd host. */
  failed_frontier_record_empty(&frontier, PG_EVEN, 4, 3, false);
  failed_frontier_record_empty(&frontier, PG_ODD, 3, 3, false);
  assert(!failed_frontier_contains(&frontier, PG_EVEN, 3, 2));
  assert(failed_frontier_contains(&frontier, PG_ODD, 3, 2));
  failed_frontier_record_empty(&frontier, PG_EVEN, 4, 63, false);
  assert(failed_frontier_contains(&frontier, PG_EVEN, 4, 63));
  assert(!failed_frontier_contains(&frontier, PG_EVEN, 3, 63));
  failed_frontier_record_empty(&frontier, PG_EVEN, 4, 63, true);
  assert(failed_frontier_contains(&frontier, PG_EVEN, 3, 63));
  failed_frontier_reset(&frontier);
  assert(!failed_frontier_contains(&frontier, PG_EVEN, 3, 63));
  assert(!failed_frontier_contains(&frontier, PG_ODD, 1, 0));
  failed_frontier_destroy(&frontier);
}
