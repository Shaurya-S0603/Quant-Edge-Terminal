# Local market data engine

The Strategy Lab history API and CSV exporter share a SQLite snapshot per Yahoo ticker, market, currency, development interval and processing version. The first successful download pins the provider CSV and the serialized API response in the same transaction. Later reads verify a SHA-256 checksum over the key and both payloads. Reuse works offline after a restart. A checksum detects accidental changes. It cannot establish provider accuracy.

The API exposes the ingestion time, source, CSV fingerprint and a quality record alongside adjusted rows. It rejects invalid OHLC ranges, nonpositive prices, negative volume, duplicate or unordered dates, off-calendar sessions and any date outside November 2016 through October 2024. It reports gaps within observed history separately from missing leading and trailing sessions. Zero-volume sessions and the two reviewed Nifty BeES scale corrections are listed. Missing prices are never filled. The exported CSV preserves the provider basis while the API applies the documented [adjustments](yahoo-development-replay.md).

The database lives under the ignored directory `.data/research/lab-yahoo-cache/`. Use `python -m quantedge_research.lab export --refresh AAPL` to explicitly replace a pinned version. Failed validation, vendor outages and the loss of any previously stored date preserve the existing valid snapshot. A successful refresh replaces it. Keep separately named CSV exports for historical vintages. Concurrent misses in the same store share a download. Independent processes may fetch concurrently, with SQLite serializing publication.

## Benchmark

The [recorded run](history-benchmark.json) uses four Yahoo histories totaling 7,982 daily bars. Each price series was checked for exact equality of dates, adjusted opens and adjusted closes against the earlier implementation on each iteration.

| Per-symbol operation | Median (ms) | p95 (ms) |
| --- | ---: | ---: |
| Prior cached rows to JSON | 2.291 | 2.909 |
| Verified SQLite read to ready-to-send JSON | 0.735 | 0.999 |
| Prior validation and JSON rebuild from frame | 9.171 | 15.037 |
| New validation, metadata, serialization and first write | 33.871 | 44.705 |

The verified read was 3.1 times as fast as encoding cached Python rows by median latency. Storing both representations increases initial processing time and disk use. The new path serves pre-encoded JSON directly. The old warm comparison times serialization alone, omitting the small lookup overhead.

Each measurement pools 25 sequential passes over four symbols after one warm-up pass on Linux x86-64 with Python 3.12.14. Each pass starts a new database. Reads immediately follow writes through a new connection with a warm OS cache. The benchmark preloads CSVs and calendars and substitutes the loaded frames for the network adapter. It excludes HTTP transfer, provider latency and calendar initialization. These results characterize local processing only. They give no estimate for sustained concurrent load, cold disk reads or a larger universe.

## Reproduction

Use the locked environment and PYTHONPATH from the [setup guide](../README.md). Start with an empty input directory. Compare the input fingerprints before comparing timings because Yahoo may revise history.

```bash
python -m quantedge_research.lab export AAPL MSFT INFY.NS NIFTYBEES.NS --output .data/bench
python -m quantedge_research.benchmark .data/bench --repetitions 25
python -m pytest research/tests/test_history_store.py
```

This store handles exploratory local Yahoo history. The browser CSV importer and the sealed evaluation registry have separate data paths. The registry's holdout authorization and single-use checks apply only to sealed evaluation.
