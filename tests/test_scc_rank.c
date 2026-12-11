#include <assert.h>

#include "ad_lift_solve.h"
#include "scc_rank.h"
#include "zielonka.h"

static PGGame read_game(FILE *stream) {
  assert(stream);
  PGGame game = {0};
  PGParseError error = {0};
  assert(pg_game_read(stream, &game, &error));
  assert(fclose(stream) == 0);
  return game;
}

static PGGame parse(char const *text) {
  FILE *stream = tmpfile();
  assert(stream);
  assert(fputs(text, stream) >= 0);
  assert(fseek(stream, 0, SEEK_SET) == 0);
  return read_game(stream);
}

static PGSet full_domain(PGGame const *game) {
  PGSet domain = {0};
  assert(pg_set_init(&domain, game->vertex_count));
  pg_set_fill(&domain);
  return domain;
}

static void check_ranks(PGGame const *game, PGSet const *domain, int raw,
                        int attractor, bool raw_truncated,
                        bool attractor_truncated) {
  SCCRankEstimate const estimate = pg_scc_rank_estimate(game, domain);
  assert(estimate.raw_rank == raw);
  assert(estimate.attractor_rank == attractor);
  assert(estimate.raw_truncated == raw_truncated);
  assert(estimate.attractor_truncated == attractor_truncated);
  assert(pg_scc_rank(game, domain) == raw);
}

static void check_text(char const *text, size_t exclude, int raw, int attractor,
                       bool raw_truncated, bool attractor_truncated) {
  PGGame game = parse(text);
  PGSet domain = full_domain(&game);
  if (exclude != SIZE_MAX) {
    pg_set_remove(&domain, exclude);
  }
  check_ranks(&game, &domain, raw, attractor, raw_truncated,
              attractor_truncated);
  pg_set_destroy(&domain);
  pg_game_destroy(&game);
}

static size_t even_dominion(PGGame const *game, PGSet const *domain, size_t k,
                            size_t t) {
  ADLiftOptions const options = {.mode = AD_LIFT_HOST_STRAHLER,
                                 .k = k,
                                 .t = t,
                                 .fixed_t = true,
                                 .verify = true,
                                 .max_host_leaves = 1000};
  ADResult result = {0};
  ADLiftError error = {0};
  assert(ad_lift_solve(game, domain, &options, &result, nullptr, &error));
  size_t const count = pg_set_count(&result.region[PG_EVEN]);
  ad_result_destroy(&result);
  return count;
}

static void test_counterexamples(void) {
  PGGame game =
      read_game(fopen("tests/games/scc_attractor_underestimate.pg", "r"));
  PGSet domain = full_domain(&game);
  check_ranks(&game, &domain, 2, 1, false, false);
  ADResult truth = {0};
  ZielonkaError error = {0};
  assert(zielonka_decompose(&game, &domain, game.max_priority, &truth, &error));
  assert(game.vertex_count == 8 &&
         pg_set_equal(&truth.region[PG_EVEN], &domain));
  ad_result_destroy(&truth);
  assert(even_dominion(&game, &domain, 1, 3) == 2);
  assert(even_dominion(&game, &domain, 2, 1) == 8);
  pg_set_destroy(&domain);
  pg_game_destroy(&game);

  /* Raw peeling leaves two loops. Even can always return to priority 2. */
  game = parse("0 2 0 1,2;1 1 0 0,1;2 0 0 0,2;");
  domain = full_domain(&game);
  check_ranks(&game, &domain, 2, 1, false, false);
  assert(even_dominion(&game, &domain, 1, 0) == 3);
  pg_set_destroy(&domain);
  pg_game_destroy(&game);
}

static void test_cuts(void) {
  /* A chain, with and without its terminal loop, and an empty domain. */
  char const *chain = "0 2 0 1;1 1 0 2;2 0 0 2;";
  check_text(chain, SIZE_MAX, 1, 1, false, false);
  check_text(chain, 2, 0, 0, false, false);
  check_text("0 1 1 0;", 0, 0, 0, false, false);
  check_text("0 0 1 1;1 1 0 0,2;2 2 1 1;", SIZE_MAX, 1, 1, false, false);
  check_text("0 1 1 0;1 0 0 1;", SIZE_MAX, 1, 1, false, false);

  /* The odd priority separates the two even priority groups on the full
   * domain. Once it is shaved the three even vertices fall in a single cut. */
  char const *branch =
      "0 0 1 0,2;1 0 1 1,2;2 18446744073709551614 0 0,1;3 1 0 3;";
  check_text(branch, SIZE_MAX, 2, 2, false, false);
  check_text(branch, 3, 1, 1, false, false);

  /* The fork at vertex 2 is visible after six cuts, but not seven. */
  char const *deep = "0 0 0 0,2;1 0 0 1,2;2 2 0 0,1,3;3 3 0 2,4;"
                     "4 4 0 3,5;5 5 0 4,6;6 6 0 5,7;7 7 0 6,8;8 8 0 7;9 1 0 9;";
  check_text(deep, SIZE_MAX, 1, 1, true, false);
  check_text(deep, 8, 2, 1, true, false);

  /* Six cuts expose vertex 0 alone. Its self-loop decides truncation. */
  char const *loop =
      "0 0 0 0,1;1 1 1 0,2;2 2 0 1,3;3 3 1 2,4;4 4 0 3,5;5 5 1 4,6;6 6 0 5;";
  char const *path =
      "0 0 0 1;1 1 1 0,2;2 2 0 1,3;3 3 1 2,4;4 4 0 3,5;5 5 1 4,6;6 6 0 5;";
  check_text(loop, SIZE_MAX, 1, 1, true, true);
  check_text(path, SIZE_MAX, 1, 1, false, false);
}

static void test_local_attractor(void) {
  /* Priority 3 is in group 2. Odd attracts 4, then 3 via its two edges
   * to 4 (the exit to 5 is ignored), then 1. Only the loop at 2 survives. */
  check_text("0 3 0 1,2;1 1 1 1,3;2 1 0 2,0;3 1 0 4,4,5;4 1 1 4,0;5 2 0 5;",
             SIZE_MAX, 2, 1, false, false);
  /* Give 3 an internal escape to 2. Both loops at 1 and 2 now survive. */
  check_text("0 3 0 1,2;1 1 1 1,3;2 1 0 2,0;3 1 0 4,4,5,2;4 1 1 4,0;5 2 0 5;",
             SIZE_MAX, 2, 2, false, false);
}

static void test_many_components(void) {
  /* A chain of 50,000 two-vertex SCCs exercises the shared per-depth
   * workspace. A whole-graph scan per component would take billions of visits.
   */
  FILE *stream = tmpfile();
  assert(stream);
  size_t const n = 100000;
  for (size_t v = 0; v < n; v += 2) {
    assert(fprintf(stream, "%zu 1 1 %zu; %zu 0 0 %zu,%zu;\n", v, v + 1, v + 1,
                   v, v + 2 < n ? v + 2 : v) > 0);
  }
  assert(fseek(stream, 0, SEEK_SET) == 0);
  PGGame game = read_game(stream);
  PGSet domain = full_domain(&game);
  check_ranks(&game, &domain, 1, 1, false, false);
  pg_set_destroy(&domain);
  pg_game_destroy(&game);
}

int main(void) {
  test_counterexamples();
  test_cuts();
  test_local_attractor();
  test_many_components();
}
