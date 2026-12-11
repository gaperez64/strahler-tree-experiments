#define _POSIX_C_SOURCE 200809L

#include <errno.h>
#include <getopt.h>
#include <inttypes.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>

#include "cli_commands.h"
#include "cli_version.h"
#include "failed_frontier.h"
#include "json_utils.h"
#include "pg_preprocess.h"
#include "pm_tree_dot.h"
#include "strahler_tree_version.h"
#include "utils.h"

enum { EXIT_GAME = 3, EXIT_SOLVER = 4, EXIT_IO = 5 };

typedef struct {
  CLIIO *io;
  PGGame const *game;
  PGPreprocessResult const *preprocessed;
  ADDotPlayer player;
  ADDotLabels labels;
  size_t max_items;
  bool original;
  bool leaves;
  bool json;
  bool wrote_round;
  bool stats;
  bool stats_only;
  bool incremental;
  bool log_frontier;
  SCCProbe probe;
  FrontierCounts counts;
  size_t event_count, event_capacity;
  PMFrontierEvent *events;
  char const *start_winner;
} Output;

static void report_probe(void *context, SCCProbe const *probe) {
  Output *output = context;
  output->probe = *probe;
  if (output->stats)
    scc_probe_stats(output->io->err, probe);
}

static bool report_frontier(void *context, PMFrontierEvent const *event) {
  Output *output = context;
  if (output->json && output->log_frontier) {
    PUSH_OR(output->events, output->event_count, output->event_capacity, *event,
            return false);
  }
  output->counts.known_empty += event->known_empty[0] + event->known_empty[1];
  output->counts.certified_empty +=
      event->certified_empty[0] + event->certified_empty[1];
  if (event->skipped) {
    ++output->counts.skipped_pairs;
    if (output->stats)
      fprintf(output->io->err,
              "failed-frontier: skipped k=%zu t=%zu after=%zu\n", event->pair.k,
              event->pair.t, event->after);
  }
  return true;
}

static void frontier_json(FILE *out, Output const *output) {
  fputs(",\"frontier_attempts\":[", out);
  size_t attempts = 0, skips = 0;
  for (size_t i = 0; i < output->event_count; i++) {
    PMFrontierEvent const *e = output->events + i;
    if (!e->skipped)
      fprintf(out, "%s[%zu,%zu,%s,%s]", attempts++ ? "," : "", e->pair.k,
              e->pair.t, e->won[0] ? "true" : "false",
              e->won[1] ? "true" : "false");
  }
  fputs("],\"frontier_skips\":[", out);
  for (size_t i = 0; i < output->event_count; i++) {
    PMFrontierEvent const *e = output->events + i;
    if (e->skipped)
      fprintf(out, "%s{\"pair\":[%zu,%zu],\"after\":%zu}", skips++ ? "," : "",
              e->pair.k, e->pair.t, e->after);
  }
  fputs("],", out);
  frontier_counts_json(out, output->counts);
}

static void usage(FILE *out, char *argv[]) {
  cli_usage(out, argv[0], " [FILE]");
  fputs("  --algorithm=strahler|succinct               default: strahler\n"
        "  --format=dot|leaves|json|stats              default: dot\n"
        "    stats verifies the result and prints only statistics to stderr\n"
        "  --player=both|even|odd                      default: both\n"
        "  --labels=counts|sets|none                   default: counts\n"
        "  --max-set-items=N                           default: 32\n"
        "  --priority-mode=original|compact            default: original\n"
        "  --initial-shave=single,loops,wcwc|all|none  default: none\n"
        "  --compress                                  Merge same-parity "
        "priorities (default: off)\n"
        "  --k=K                                       Fixed Strahler "
        "parameter; requires --t\n"
        "  --t=T                                       Fixed leaf-budget "
        "exponent; requires --k\n"
        "  --bits=B                                    Fixed succinct bit "
        "budget; may be partial\n"
        "  --iter-shave                                Remove dominions "
        "between runs (default: off)\n"
        "  --repeat-fixed                              Repeat fixed STRPM "
        "hosts until shaving stalls; requires --k, --t, --iter-shave\n"
        "  --search=lexicographic|ratio|table|monotone-tab|skip-chain|"
        "skip-chain-tab|skip-chain-scc-attractor\n"
        "      All skip-chain orders require --iter-shave.\n"
        "  --failed-frontier                           Skip certified-empty "
        "Strahler search pairs\n"
        "  --salvage-gate                              Require a probe with "
        "positive salvage credit\n"

        "  --start-k=K --start-t=T                      First lexicographic "
        "pair (default: 1,0)\n"
        "  --stats                                     Print statistics to "
        "stderr (default: off)\n"
        "  --no-verify                                 Skip verification "
        "(default: verify)\n"
        "Default parameters guarantee a complete result. FILE defaults to "
        "stdin; - reads stdin.\n",
        out);
}

static bool parse_size(char const *text, size_t *value) {
  if (text == nullptr || text[0] == '\0' ||
      strspn(text, "0123456789") != strlen(text)) {
    return false;
  }
  errno = 0;
  char *end = nullptr;
  uintmax_t const parsed = strtoumax(text, &end, 10);
  if (errno == ERANGE || *end != '\0' || parsed > INT_MAX) {
    return false;
  }
  *value = (size_t)parsed;
  return true;
}

static bool write_output(PMResult const result[static 2],
                         PGSet const *unresolved, size_t const round,
                         void *context) {
  Output *output = context;
  CLIIO *io = output->io;
  bool const partial = !pg_set_empty(unresolved);
  if (output->stats) {
    if (output->incremental) {
      fprintf(io->err, "iter-shave: rounds=%zu shaved=%zu\n", round,
              pg_set_count(&result[0].region) +
                  pg_set_count(&result[1].region) +
                  pg_set_count(&result[0].attracted) +
                  pg_set_count(&result[1].attracted));
    }
    fprintf(io->err, "%s: round=%zu result=%s unresolved=%zu\n",
            result[0].algorithm == PM_STRAHLER ? "strahler" : "succinct", round,
            partial ? "partial" : "complete", pg_set_count(unresolved));
    for (size_t player = 0; player < 2; player++) {
      PMResult const *current = &result[player];
      size_t const start = output->game->start_vertex;
      if (pg_set_contains(&output->preprocessed->won[player], start) ||
          pg_set_contains(&current->region, start) ||
          pg_set_contains(&current->attracted, start)) {
        output->start_winner = player == PG_EVEN ? "even" : "odd";
      }
      fprintf(io->err, "%s: ", player == PG_EVEN ? "even" : "odd");
      if (current->algorithm == PM_STRAHLER) {
        fprintf(io->err, "k=%zu t=%zu ", current->parameters.k,
                current->parameters.t);
      } else {
        fprintf(io->err, "bits=%zu ", current->parameters.bits);
      }
      fprintf(io->err,
              "depth=%d vertices=%zu lifts=%zu attempts=%zu non_top=%zu "
              "top=%zu attracted=%zu\n",
              current->depth, current->active_count, current->lifts,
              current->attempts, pg_set_count(&current->region),
              current->active_count - pg_set_count(&current->region),
              pg_set_count(&current->attracted));
    }
  }
  if (output->stats_only) {
    return true;
  }
  if (output->json) {
    if (output->wrote_round) {
      fputc(',', io->out);
    }
    output->wrote_round = true;
    return pm_write_json(
        io->out, output->game, result, unresolved, round, output->player,
        output->original ? &output->preprocessed->priority_map : nullptr,
        output->preprocessed->won);
  }
  if (output->leaves) {
    if (output->incremental) {
      if (result[0].algorithm == PM_STRAHLER) {
        if (fprintf(io->out, "# round %zu k=%zu t=%zu\n", round,
                    result[0].parameters.k, result[0].parameters.t) < 0) {
          return false;
        }
      } else if (fprintf(io->out, "# round %zu bits=%zu\n", round,
                         result[0].parameters.bits) < 0) {
        return false;
      }
    }
    for (size_t player = 0; player < 2; player++) {
      if ((output->player == AD_DOT_PLAYER_EVEN && player != PG_EVEN) ||
          (output->player == AD_DOT_PLAYER_ODD && player != PG_ODD)) {
        continue;
      }
      if (fputs(player == PG_EVEN ? "even: " : "odd: ", io->out) < 0 ||
          !pm_write_leaves(io->out, &result[player])) {
        return false;
      }
    }
    return true;
  }
  return pm_write_dot(
      io->out, output->game, result, unresolved, round, output->incremental,
      output->player, output->labels, output->max_items,
      output->original ? &output->preprocessed->priority_map : nullptr,
      output->preprocessed->won);
}

int pg2pmdot_command(int argc, char *argv[], CLIIO *io) {
  CLIParser parser = {.index = 1};
  enum {
    OPT_ALGORITHM = 256,
    OPT_FORMAT,
    OPT_PLAYER,
    OPT_LABELS,
    OPT_MAX_ITEMS,
    OPT_PRIORITY,
    OPT_SHAVE,
    OPT_COMPRESS,
    OPT_K,
    OPT_T,
    OPT_BITS,
    OPT_INCREMENTAL,
    OPT_SEARCH,
    OPT_START_K,
    OPT_START_T,
    OPT_REPEAT_FIXED,
    OPT_STATS,
    OPT_FRONTIER,
    OPT_SALVAGE,
    OPT_NO_VERIFY
  };
  static struct option const options[] = {
      {"help", no_argument, nullptr, 'h'},
      {"version", no_argument, nullptr, 'v'},
      {"algorithm", required_argument, nullptr, OPT_ALGORITHM},
      {"format", required_argument, nullptr, OPT_FORMAT},
      {"player", required_argument, nullptr, OPT_PLAYER},
      {"labels", required_argument, nullptr, OPT_LABELS},
      {"max-set-items", required_argument, nullptr, OPT_MAX_ITEMS},
      {"priority-mode", required_argument, nullptr, OPT_PRIORITY},
      {"initial-shave", required_argument, nullptr, OPT_SHAVE},
      {"compress", no_argument, nullptr, OPT_COMPRESS},
      {"k", required_argument, nullptr, OPT_K},
      {"t", required_argument, nullptr, OPT_T},
      {"bits", required_argument, nullptr, OPT_BITS},
      {"iter-shave", no_argument, nullptr, OPT_INCREMENTAL},
      {"repeat-fixed", no_argument, nullptr, OPT_REPEAT_FIXED},
      {"search", required_argument, nullptr, OPT_SEARCH},
      {"start-k", required_argument, nullptr, OPT_START_K},
      {"start-t", required_argument, nullptr, OPT_START_T},
      {"stats", no_argument, nullptr, OPT_STATS},
      {"failed-frontier", no_argument, nullptr, OPT_FRONTIER},
      {"salvage-gate", no_argument, nullptr, OPT_SALVAGE},
      {"no-verify", no_argument, nullptr, OPT_NO_VERIFY},
      {nullptr, 0, nullptr, 0},
  };
  PMOptions solve_options = {.algorithm = PM_STRAHLER, .verify = true};
  PGPreprocessOptions preprocess_options = {0};
  Output output = {.io = io,
                   .player = AD_DOT_PLAYER_BOTH,
                   .labels = AD_DOT_LABEL_COUNTS,
                   .max_items = 32,
                   .original = true,
                   .start_winner = "unresolved"};
  bool k_given = false;
  bool t_given = false;
  bool start_t_given = false;
  bool bits_given = false;
  int option = 0;
  while ((option = cli_next_option(argc, argv, &parser, options)) != -1) {
    switch (option) {
    case 'v':
      return cli_version_to(io->out, argv[0]);
    case 'h':
      usage(io->out, argv);
      return EXIT_SUCCESS;
    case OPT_ALGORITHM:
      if (strcmp(parser.argument, "strahler") == 0) {
        solve_options.algorithm = PM_STRAHLER;
      } else if (strcmp(parser.argument, "succinct") == 0) {
        solve_options.algorithm = PM_SUCCINCT;
      } else {
        goto invalid;
      }
      break;
    case OPT_FORMAT:
      output.json = false;
      output.stats_only = strcmp(parser.argument, "stats") == 0;
      if (output.stats_only || strcmp(parser.argument, "dot") == 0) {
        output.leaves = false;
      } else if (strcmp(parser.argument, "json") == 0) {
        output.json = true;
        output.leaves = false;
      } else if (strcmp(parser.argument, "leaves") == 0) {
        output.leaves = true;
      } else {
        goto invalid;
      }
      break;
    case OPT_PLAYER:
      if (strcmp(parser.argument, "both") == 0) {
        output.player = AD_DOT_PLAYER_BOTH;
      } else if (strcmp(parser.argument, "even") == 0) {
        output.player = AD_DOT_PLAYER_EVEN;
      } else if (strcmp(parser.argument, "odd") == 0) {
        output.player = AD_DOT_PLAYER_ODD;
      } else {
        goto invalid;
      }
      break;
    case OPT_LABELS:
      if (strcmp(parser.argument, "counts") == 0) {
        output.labels = AD_DOT_LABEL_COUNTS;
      } else if (strcmp(parser.argument, "sets") == 0) {
        output.labels = AD_DOT_LABEL_SETS;
      } else if (strcmp(parser.argument, "none") == 0) {
        output.labels = AD_DOT_LABEL_NONE;
      } else {
        goto invalid;
      }
      break;
    case OPT_MAX_ITEMS:
      if (!parse_size(parser.argument, &output.max_items)) {
        goto invalid;
      }
      break;
    case OPT_PRIORITY:
      if (strcmp(parser.argument, "original") == 0) {
        output.original = true;
      } else if (strcmp(parser.argument, "compact") == 0) {
        output.original = false;
      } else {
        goto invalid;
      }
      break;
    case OPT_SHAVE:
    case OPT_COMPRESS:
      if (!pg_preprocess_parse_option(&preprocess_options,
                                      option == OPT_SHAVE ? "initial-shave"
                                                          : "compress",
                                      parser.argument)) {
        goto invalid;
      }
      break;
    case OPT_K:
      k_given = true;
      if (!parse_size(parser.argument, &solve_options.parameters.k) ||
          solve_options.parameters.k == 0) {
        goto invalid;
      }
      break;
    case OPT_T:
      t_given = true;
      if (!parse_size(parser.argument, &solve_options.parameters.t)) {
        goto invalid;
      }
      break;
    case OPT_BITS:
      bits_given = true;
      if (!parse_size(parser.argument, &solve_options.parameters.bits)) {
        goto invalid;
      }
      break;
    case OPT_INCREMENTAL:
      solve_options.incremental = true;
      output.incremental = true;
      break;
    case OPT_REPEAT_FIXED:
      solve_options.repeat_fixed = true;
      break;
    case OPT_START_K:
      if (!parse_size(parser.argument, &solve_options.start_k) ||
          solve_options.start_k == 0) {
        return cli_error_to(io->err, argv[0], "Invalid --start-k value");
      }
      break;
    case OPT_START_T:
      if (!parse_size(parser.argument, &solve_options.start_t)) {
        return cli_error_to(io->err, argv[0], "Invalid --start-t value");
      }
      start_t_given = true;
      break;
    case OPT_SEARCH: {
      bool const skip_chain = strcmp(parser.argument, "skip-chain") == 0;
      bool const skip_chain_tab =
          strcmp(parser.argument, "skip-chain-tab") == 0;
      solve_options.attractor_probe =
          strcmp(parser.argument, "skip-chain-scc-attractor") == 0;
      solve_options.lexicographic =
          skip_chain || strcmp(parser.argument, "lexicographic") == 0;
      solve_options.ratio = strcmp(parser.argument, "ratio") == 0;
      solve_options.monotone_table =
          solve_options.attractor_probe || skip_chain_tab ||
          strcmp(parser.argument, "monotone-tab") == 0;
      solve_options.table =
          solve_options.monotone_table || strcmp(parser.argument, "table") == 0;
      solve_options.skip_chain =
          skip_chain || skip_chain_tab || solve_options.attractor_probe;
      if (!solve_options.lexicographic && !solve_options.ratio &&
          !solve_options.table) {
        return cli_error_to(io->err, argv[0], "Invalid --search value");
      }
      break;
    }
    case OPT_STATS:
      output.stats = true;
      break;
    case OPT_FRONTIER:
      solve_options.failed_frontier = true;
      break;
    case OPT_SALVAGE:
      solve_options.salvage_gate = true;
      break;
    case OPT_NO_VERIFY:
      solve_options.verify = false;
      break;
    default:
      goto invalid;
    }
  }
  if (argc - parser.index > 1 || k_given != t_given ||
      (solve_options.algorithm == PM_STRAHLER && bits_given) ||
      (solve_options.algorithm == PM_SUCCINCT && (k_given || t_given))) {
    goto invalid;
  }
  if (output.stats_only && !solve_options.verify) {
    return cli_error_to(io->err, argv[0],
                        "--format=stats requires verification");
  }
  output.stats = output.stats || output.stats_only;
  solve_options.fixed = k_given || bits_given;
  if (solve_options.failed_frontier &&
      (solve_options.fixed || solve_options.algorithm != PM_STRAHLER))
    return cli_error_to(
        io->err, argv[0],
        "--failed-frontier requires unfixed Strahler parameters");
  if (solve_options.salvage_gate && !solve_options.attractor_probe)
    return cli_error_to(
        io->err, argv[0],
        "--salvage-gate requires --search=skip-chain-scc-attractor");
  if (solve_options.repeat_fixed &&
      (!k_given || !t_given || !solve_options.incremental ||
       solve_options.algorithm != PM_STRAHLER)) {
    return cli_error_to(
        io->err, argv[0],
        "--repeat-fixed requires --k, --t and --iter-shave for Strahler PM");
  }
  if (solve_options.skip_chain && !solve_options.incremental) {
    return cli_error_to(io->err, argv[0],
                        "skip-chain searches require --iter-shave");
  }
  if (solve_options.skip_chain &&
      (solve_options.start_k != 0 || start_t_given)) {
    return cli_error_to(io->err, argv[0], "skip-chain searches start at (1,0)");
  }
  if ((solve_options.lexicographic || solve_options.ratio ||
       solve_options.table) &&
      (solve_options.fixed || solve_options.algorithm != PM_STRAHLER)) {
    return cli_error_to(io->err, argv[0],
                        "--search requires unfixed Strahler parameters");
  }
  if ((solve_options.start_k != 0 || start_t_given) &&
      !solve_options.lexicographic) {
    return cli_error_to(io->err, argv[0],
                        "--start-k/--start-t require lexicographic search");
  }
  PGGame game = {0};
  if (io->game == nullptr) {
    FILE *input = io->in;
    if (parser.index < argc && strcmp(argv[parser.index], "-") != 0) {
      input = fopen(argv[parser.index], "rb");
      if (input == nullptr) {
        fprintf(io->err, "Cannot open %s: %s\n", argv[parser.index],
                strerror(errno));
        return EXIT_IO;
      }
    }
    PGParseError parse_error = {0};
    bool const parsed = pg_game_read(input, &game, &parse_error);
    bool const closed = input == io->in || fclose(input) == 0;
    if (!parsed || !closed) {
      if (!parsed) {
        fprintf(io->err, "%zu:%zu: %s\n", parse_error.line, parse_error.column,
                parse_error.message);
      } else {
        fputs("Failed to close input\n", io->err);
      }
      pg_game_destroy(&game);
      return parsed ? EXIT_IO : EXIT_GAME;
    }
  } else if (!cli_game_copy(io->game, &game)) {
    return EXIT_SOLVER;
  }

  int status = EXIT_SOLVER;
  PGPreprocessResult preprocessed = {0};
  errno = 0;
  if (!pg_preprocess(&game, &preprocess_options, &preprocessed) ||
      (solve_options.verify && !pg_preprocess_verify(&game, &preprocessed))) {
    fputs("Failed to preprocess or verify shaved regions\n", io->err);
    goto cleanup;
  }
  /* Preprocessing may have merged priorities in the caller's game copy. */
  game.priority_order = nullptr;
  output.game = &game;
  output.preprocessed = &preprocessed;
  if (output.stats &&
      (preprocess_options.shave != 0 || preprocess_options.compress)) {
    fprintf(io->err,
            "preprocess: residual=%zu shaved_even=%zu shaved_odd=%zu "
            "single=%zu loops=%zu wcwc=%zu\n",
            pg_set_count(&preprocessed.active),
            pg_set_count(&preprocessed.won[0]),
            pg_set_count(&preprocessed.won[1]),
            preprocessed.shaved[PG_SHAVE_SINGLE][0] +
                preprocessed.shaved[PG_SHAVE_SINGLE][1],
            preprocessed.shaved[PG_SHAVE_LOOPS][0] +
                preprocessed.shaved[PG_SHAVE_LOOPS][1],
            preprocessed.shaved[PG_SHAVE_WCWC][0] +
                preprocessed.shaved[PG_SHAVE_WCWC][1]);
  }
  if (output.json) {
    fputc('{', io->out);
    json_header(io->out, "strahler-pm/1",
                STRAHLER_TREE_VERSION " (git " STRAHLER_TREE_GIT ")",
                solve_options.algorithm == PM_STRAHLER ? "strahler"
                                                       : "succinct",
                argc, argv);
    fputs(",\"game\":", io->out);
    json_game(io->out, &game, &preprocessed.priority_map);
    fputs(",\"rounds\":[", io->out);
  }
  solve_options.search_context = &output;
  solve_options.report_probe = report_probe;
  /* A single-player view omits the other player's probe evidence. */
  output.log_frontier =
      solve_options.failed_frontier ||
      (solve_options.attractor_probe && output.player != AD_DOT_PLAYER_BOTH);
  if (solve_options.failed_frontier || solve_options.attractor_probe)
    solve_options.frontier_visit = report_frontier;
  size_t const n = pg_set_count(&preprocessed.active);
  size_t t_full = 0;
  for (size_t v = n; v > 1; v >>= 1)
    ++t_full;
  size_t const even_height = (size_t)((game.max_priority + 1) / 2 + 1);
  size_t const odd_height = (size_t)(game.max_priority / 2 + 2);
  if (output.stats &&
      (solve_options.failed_frontier || solve_options.attractor_probe))
    fprintf(io->err,
            "strahler: vertices=%zu t_full=%zu height=%zu odd_height=%zu\n", n,
            t_full, even_height, odd_height);
  PMError error = {0};
  if (!pm_solve(&game, &preprocessed.active, &solve_options, write_output,
                &output, &error)) {
    fprintf(io->err, "Solver failed: %s\n", error.message);
    goto cleanup;
  }
  if (output.json) {
    fputc(']', io->out);
    if (output.log_frontier) {
      fprintf(io->out, ",\"schedule_bounds\":[%zu,%zu,%zu]", even_height,
              t_full, odd_height);
      frontier_json(io->out, &output);
    }
    if (output.probe.estimate.raw_rank) {
      fputs(",\"scc_decision\":", io->out);
      scc_probe_json(io->out, &output.probe);
    }
    fputs("}\n", io->out);
  }
  if (output.stats) {
    if (solve_options.failed_frontier || solve_options.attractor_probe) {
      frontier_counts_stats(io->err, output.counts);
    }
    fprintf(io->err, "start: vertex=%" PRIu64 " winner=%s\n", game.start_id,
            output.start_winner);
  }
  status = fflush(io->out) == 0 && fflush(io->err) == 0 && !ferror(io->out) &&
                   !ferror(io->err)
               ? EXIT_SUCCESS
               : EXIT_IO;
cleanup:
  // Boolean solver/output APIs propagate allocation failure through errno.
  if (status != EXIT_SUCCESS && errno == ENOMEM) {
    fputs("Failed to allocate memory\n", io->err);
  }
  free(output.events);
  pg_preprocess_destroy(&preprocessed);
  if (io->game == nullptr) {
    pg_game_destroy(&game);
  } else {
    free(game.vertices);
  }
  return status;
invalid:
  return cli_error_to(io->err, argv[0],
                      "Invalid or incompatible option; use --name=value "
                      "(Strahler requires both --k and --t)");
}
