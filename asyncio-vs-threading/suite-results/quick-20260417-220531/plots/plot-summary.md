# Plot Summary

## Cpu

| Model | Concurrency | Throughput (ops/s) | P95 (ms) | Peak RSS (MB) | CPU (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| asyncio | 10 | 291.44 | 4.42 | 43.59 | 103.95 |
| asyncio | 100 | 298.10 | 4.31 | 44.14 | 103.34 |
| threading | 10 | 297.39 | 109.08 | 46.10 | 105.08 |
| threading | 100 | 295.60 | 67.91 | 54.38 | 104.45 |

## Local Http

| Model | Concurrency | Throughput (ops/s) | P95 (ms) | Peak RSS (MB) | CPU (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| asyncio | 10 | 186.01 | 55.16 | 44.38 | 6.51 |
| asyncio | 100 | 1035.19 | 126.14 | 45.73 | 31.06 |
| threading | 10 | 183.31 | 58.66 | 46.56 | 22.00 |
| threading | 100 | 815.74 | 77.95 | 70.12 | 106.05 |

## Mixed Http

| Model | Concurrency | Throughput (ops/s) | P95 (ms) | Peak RSS (MB) | CPU (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| asyncio | 10 | 154.43 | 65.49 | 44.60 | 24.71 |
| asyncio | 100 | 484.69 | 177.06 | 46.05 | 72.70 |
| threading | 10 | 166.01 | 65.87 | 48.83 | 38.18 |
| threading | 100 | 452.97 | 163.02 | 70.46 | 110.98 |

## Sleep

| Model | Concurrency | Throughput (ops/s) | P95 (ms) | Peak RSS (MB) | CPU (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| asyncio | 10 | 99.59 | 100.53 | 45.27 | 1.49 |
| asyncio | 100 | 985.09 | 100.73 | 45.31 | 4.93 |
| threading | 10 | 99.65 | 100.18 | 47.27 | 2.99 |
| threading | 100 | 895.85 | 100.13 | 73.77 | 17.92 |
