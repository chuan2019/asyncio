# Plot Summary

## External Http

| Model | Concurrency | Throughput (ops/s) | P95 (ms) | Peak RSS (MB) | CPU (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| asyncio | 5 | 2.93 | 2946.00 | 48.66 | 2.41 |
| asyncio | 10 | 3.56 | 4905.78 | 56.80 | 2.12 |
| threading | 5 | 8.60 | 664.38 | 52.95 | 7.74 |
| threading | 10 | 5.99 | 1444.97 | 59.36 | 7.37 |
