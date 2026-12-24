# Local performance report

> **December 22 archive.** For the December 23 build, see [pricing, route results and changes](PRICING_AND_ROUTES.md). New measurements are in `evidence/current`. The following report describes the earlier build.

**The 50-client batch completed 100 of 100 requests after correction, up from 90.** Median latency fell from 1,507 ms to 853 ms. The system remains CPU-limited at this scale. At 25 clients the median increased while the long tail and failure rate improved.

## Conditions and workload

CPython 3.12.16, Linux 6.18.64 x86-64, Intel Xeon Platinum 8573C, nine logical CPUs reported, 10.45 GB physical memory visible. Effective compute quotas and shared-host contention can vary. Client and server ran as distinct processes on the same host over loopback. A new HTTP connection was used for each POST. JSON decoding is included. The wall-clock client used a fixed thread pool with no think time. Concurrency is an upper bound. The developer service stayed private.

Ten sequential requests warmed the service. Each batch then repeated the five inputs below 20 times, in order, on the same server. Only one benchmark suite ran at a time. All requests used December 22, 2026, five rows per group, ordinary default event handling, tips enabled and the default sort.

| Origin | Arrival | Minutes | Drive limit |
| --- | --- | ---: | ---: |
| Rogers Arena | 10:00 | 120 | 1.5 km |
| Burrard & Robson | 17:30 | 60 | 1 km |
| Canada Place | 22:00 | 90 | 1.5 km |
| English Bay | 12:15 | 45 | 2 km |
| Vancouver Aquarium | 09:00 | 120 | 1 km |

## End-to-end results

Each row covers 100 attempts. Latency is in milliseconds. Median averages the two central values. P95 and P99 use nearest ranks. P99 is one upper-tail observation and unstable at n = 100. Times, sizes and attempts per second include failures. A reset has a zero-byte payload, which lowers the original high-load mean size. CPU is server user plus system seconds divided by batch wall time as a percentage of one core. Peak resident memory is sampled at approximately 10 ms intervals, in decimal MB.

| Build | Clients | Mean | Median | P95 | P99 | Max | Attempts/s | Error % | CPU % | Peak MB | Mean bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 1 | 48.7 | 42.1 | 96.9 | 132.0 | 159.1 | 20.5 | 0.0 | 91.8 | 82.9 | 39015.0 |
| Revised | 1 | 17.3 | 15.1 | 39.0 | 63.2 | 86.5 | 57.5 | 0.0 | 81.0 | 85.7 | 42179.0 |
| Original | 5 | 220.6 | 208.4 | 456.7 | 549.7 | 570.4 | 22.4 | 0.0 | 101.3 | 93.2 | 39015.0 |
| Revised | 5 | 93.5 | 86.5 | 217.1 | 268.0 | 268.9 | 52.7 | 0.0 | 101.1 | 93.4 | 42179.0 |
| Original | 10 | 449.4 | 396.1 | 717.5 | 1579.7 | 2039.1 | 21.1 | 0.0 | 100.5 | 95.9 | 39015.0 |
| Revised | 10 | 197.0 | 190.5 | 296.9 | 377.0 | 436.5 | 49.5 | 0.0 | 100.5 | 96.0 | 42179.0 |
| Original | 25 | 924.1 | 411.0 | 3302.7 | 3879.6 | 4117.2 | 23.1 | 1.0 | 100.0 | 96.0 | 38853.2 |
| Revised | 25 | 445.3 | 466.7 | 597.9 | 649.3 | 697.0 | 50.4 | 0.0 | 101.3 | 96.1 | 42179.0 |
| Original | 50 | 1751.5 | 1507.3 | 3625.3 | 4530.0 | 4561.3 | 21.4 | 10.0 | 99.6 | 96.9 | 35490.2 |
| Revised | 50 | 713.7 | 853.3 | 1082.6 | 1124.5 | 1167.7 | 51.8 | 0.0 | 101.1 | 96.9 | 42179.0 |

## Startup and component timings

The first observed run of the documented command took 2.597 s originally and 0.895 s after correction. Resident memory at readiness was 80.22 and 83.29 MB. The original observation preceded the test suite. Both runs started fresh interpreters. Filesystem caches were uncontrolled. A true disk-cold comparison is unverified. Three additional independent launches per version gave the following results.

| Build | Process 1 s | Repeat 1 s | Repeat 2 s | Mean repeat s |
| --- | ---: | ---: | ---: | ---: |
| Original | 1.822 | 1.468 | 1.326 | 1.397 |
| Revised | 1.652 | 1.697 | 1.421 | 1.559 |

Repeated launch time increased in this small sample. Component probes separately timed direct Python calls with warm files. The CSV probe parses the ten tables without building the indexes. Engine initialization includes integrity checks, graph, name indexes, parking points and all joins. The fixed-origin tree and search probes use Rogers Arena and a 1.5 km cutoff, except the wide search at 12 km.

| Operation | Samples per build | Before median ms | After median ms | Before p95 ms | After p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Decode runtime CSVs | 5 | 69.13 | 59.393 | 88.366 | 67.39 |
| Build directed graph and grid | 3 | 245.49 | 203.55 | 267.69 | 204.12 |
| Initialize full engine | 3 | 1421.7 | 745.33 | 2140.9 | 772.05 |
| Resolve exact name | 1000 | 0.003151 | 0.003226 | 0.003404 | 0.003398 |
| Suggest 605 Expo | 30 | 8.4483 | 7.9392 | 10.187 | 8.828 |
| Origin match | 200 | 0.10102 | 0.11234 | 0.1294 | 0.14254 |
| Shortest path tree | 40 | 4.2543 | 3.8476 | 5.6511 | 5.1195 |
| Single uncached meter estimate | 1000 | 0.025915 | 0.015562 | 0.034413 | 0.017533 |
| Single uncached garage estimate | 500 | 0.034508 | 0.031426 | 0.058616 | 0.041393 |
| Complete in-process search | 30 | 19.944 | 8.0697 | 23.365 | 10.755 |
| City graph at 12 km | 5 | 202.45 | 187.07 | 332.07 | 218.75 |

For fewer than 20 samples the nearest-rank p95 is effectively a maximum. Do not interpret it as a population percentile. A small increase in matching time is consistent with a more complete metric search. Median aggregation hides host variation.

## Bottlenecks and changes

The baseline 15-search cProfile run attributed 0.346 of 0.928 profiled seconds to meter estimates, 0.198 to routing and 0.141 to record description, including URL construction. These cumulative times overlap. Load profiling also found 13,345 repeated polygon tests. Matching and calendar helpers now use bounded caches. Each engine retains up to 4,096 tariff estimates keyed by location, stay and station. The address grid and latitude bands avoid full civic and polygon scans. The map is serialized once. The server queue increased from 5 to 128 and a semaphore limits handlers to 12. Mutable charge details are detached from cached values before delivery.

The revised in-process component and profile workload recorded 10,961 tariff hits and 1,566 misses, an 87.5% hit ratio. This figure is specific to repeated inputs. The baseline had no complete tariff cache. The corrected profile spent about 0.220 of 0.495 profiled seconds in routing. The tree now deserves first attention if more speed is needed. There is no permanent cache of user locations. Graph traversal still runs per search. A 12 km request can traverse much of the network. Cache pressure with many distinct times, process memory under prolonged heavy use and cross-host capacity remain unmeasured.

## Reproduce and interpret

Run the commands in the root README with `--benchmark`, using separate new output paths and an idle host. Each run stores `performance.json`, one `http_N.json` per concurrency level and `profile.txt`. Each raw triple contains request milliseconds, HTTP status or exception class and bytes. The 11 original failures were connection resets, one at 25 and ten at 50. Error-free throughput at 50 was about 19.3 successful responses per second originally and 51.8 after revision.

A repeated local burst favors a cache. It does not measure cold unique traffic, mobile networks, TLS, proxies or sustained production demand. Repeat over many runs with randomized times and legs, record confidence intervals and observe process saturation before choosing service objectives. Backlog and concurrency caps alone cannot make a Python development server a production deployment.
