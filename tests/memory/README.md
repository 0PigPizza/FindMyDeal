# FindMyDeal memory benchmark

Run from the repository on a Linux Docker host with cgroup v2, Compose with support for `!override`, Python 3, and the `mariadb:11.4` image loaded. The benchmark starts the packaged Compose services on an internal network with disposable volumes and sample credentials. It reads the container cgroups from the Docker host.

```sh
git worktree add --detach /tmp/findmydeal-memory-baseline v1.11.4
docker build -t findmydeal:memory-baseline /tmp/findmydeal-memory-baseline
docker build -t findmydeal:memory-candidate .

python3 tests/memory/benchmark.py findmydeal:memory-baseline \
  --compose /tmp/findmydeal-memory-baseline/compose.yaml
python3 tests/memory/benchmark.py findmydeal:memory-candidate
python3 tests/memory/benchmark.py findmydeal:memory-candidate --monitor-jobs 2
```

Each run seeds 1,500 unique listings and 4,500 reviewed monitor matches. It samples warm idle, a single-marketplace Instant Search, three due background checks alongside an Items export and listing counts, an Instant Search across all three marketplaces, and a drained interval. The local pages run in real Firefox sessions. The fixture supplies listing and thumbnail data and deterministic AI responses.

Use `stack_anon_mib` for the sum of anonymous memory charged to both services at each sample. The benchmark reports the median for idle and drained intervals and the maximum for active workloads. It also reports file cache, swap, approximate Firefox RSS, result counts, and monitor start times. Compare runs on the same Docker host and allow each run to finish before starting another. Results reflect the fixtures and database size used here. Firefox RSS can count shared pages more than once.
