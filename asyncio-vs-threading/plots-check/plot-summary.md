# Plot Summary

## Sleep

| Model | Concurrency | Throughput (ops/s) | P95 (ms) | Peak RSS (MB) | CPU (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| asyncio | 10 | 99.62 | 100.65 | 42.23 | 2.49 |
| asyncio | 100 | 986.68 | 100.70 | 42.54 | 9.87 |
| threading | 10 | 99.63 | 100.20 | 46.48 | 2.49 |
| threading | 100 | 853.61 | 100.13 | 71.25 | 21.34 |
