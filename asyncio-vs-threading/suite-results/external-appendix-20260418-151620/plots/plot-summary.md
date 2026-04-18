# Plot Summary

## External Http

| Model | Concurrency | Throughput (ops/s) | P95 (ms) | Peak RSS (MB) | CPU (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| asyncio | 5 | 7.40 | 804.98 | 53.91 | 4.31 |
| asyncio | 10 | 11.74 | 773.45 | 59.05 | 4.18 |
| threading | 5 | 8.10 | 667.82 | 54.25 | 8.39 |
| threading | 10 | 11.79 | 829.80 | 62.76 | 13.67 |
