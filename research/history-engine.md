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

## Expanded benchmark and independent price checks

The [50-symbol run](universe-benchmark.json) covers 25 US and 25 NSE instruments, including two ETFs, with 99,775 daily bars from November 2016 through October 2024. Input hashes, symbol lists, platform and sample counts are in the JSON. Twenty measured passes followed one warm-up. Each pass compared every output row with the earlier processing path and checked each concurrent response against the bytes written at ingestion. All comparisons passed. The resulting database occupied 18,300,928 bytes.

| Operation | Median ms | p95 ms |
| --- | ---: | ---: |
| Initial local ingestion per instrument | 31.589 | 41.734 |
| Verified read per instrument | 0.731 | 1.213 |
| Previous cached response serialization per instrument | 2.362 | 3.302 |
| Full 50-symbol read with one worker | 59.658 | 88.815 |
| Full 50-symbol read with eight workers | 38.269 | 54.197 |

Full reads use one shared store, new connections and a thread pool per sweep. The single-worker sweep precedes the eight-worker sweep every time. Both follow ingestion with warm filesystem caches. Scheduling and lock contention contribute to these timings. The sample is a systems workload, with no claim of representative portfolio performance or production throughput.

### Exchange reconciliation

The [independent audit](nse-reconciliation.json) records NSE archive URLs, SHA-256 digests and per-symbol outcomes. It compares Yahoo Open, High, Low and Close with official NSE EQ prices across all 25 NSE symbols on October 30 and 31, 2024, plus Nifty BeES on December 18, 19, 20 and 23, 2019. The pre-split December 18 exchange quote is divided by ten solely for comparison with Yahoo's split-adjusted series.

- 44 of 54 instrument-days matched across all four fields within INR 0.01.
- Ten differed in level but matched within two basis points after division by each source's close. This flags a possible unit difference without assuming a cause.
- The two December 19–20 Nifty BeES discrepancies matched after the previously documented tenfold correction. The eight remaining observations cover BAJFINANCE, HDFCBANK, ITC and WIPRO on both October dates. Their original values remain flagged pending independent evidence of the correct basis.

This is a targeted NSE price audit. US records, volume, full-history accuracy and dividend completeness require separate evidence. Reconciliation leaves the source files intact.

### Decision-time corporate actions

[`as_of_returns`](../src/quantedge_research/point_in_time.py) builds one historical vintage per decision from raw closes and sourced event revisions. It selects only available closes and the latest known revision for each instrument and event ID. It applies split ratios and post-split cash dividends on the ex-date, supports cancellations, and rejects conflicting versions or an effective action on a missing interior session. A later correction may change a later vintage. Preserve each decision's own output for historical signals. Dividend recognition here measures total return. Cash settlement and reinvestment on payment dates require a separate ledger.

The four-session exchange replay uses the [NSE notice of December 11, 2019](https://nsearchives.nseindia.com/content/circulars/CML42873.pdf). The notice gives no intraday time, so the run assumes availability December 12 at 00:00 UTC. Each close becomes available 30 minutes after the modeled session close. The 10-for-1 split enters on December 19, producing a +0.732% economic return that day. This demonstration uses a curated event. Missing events cannot be inferred from prices. Interactive Yahoo replays continue to use vendor-adjusted history.

### Repeat the larger run

From the repository root with the locked environment active and PYTHONPATH set to src, run this Python snippet to export the recorded universe. Use an empty directory and compare the resulting fingerprints with the published inputs.

```python
import json
from pathlib import Path
from quantedge_research.lab import export_csv

inputs = json.loads(Path("research/universe-benchmark.json").read_text())["inputs"]
export_csv(list(inputs), Path(".data/scale"))
```

Save the six original NSE ZIP files listed in the audit under `.data/nse/` using the linked filenames. Run the following commands.

```bash
python -m quantedge_research.benchmark .data/scale --repetitions 20
python -m quantedge_research.reconcile .data/scale .data/nse
```
