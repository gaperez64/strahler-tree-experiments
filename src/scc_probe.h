#ifndef SCC_PROBE_H
#define SCC_PROBE_H

#include "failed_frontier.h"
#include "parameter_queue.h"
#include "scc_rank.h"

bool scc_probe_prepare(SCCProbe *probe, ParameterQueue const *queue,
                       PGGame const *game, PGSet const *domain, bool attractor);
void scc_probe_credit(SCCProbe *probe, ParameterQueue const *queue,
                      FailedHostFrontier const *frontier);
void scc_probe_schedule(SCCProbe *probe, ParameterQueue *queue);
#endif
