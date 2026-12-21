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

The [NSE audit](nse-reconciliation.json) records the original comparisons and the results after unit checks. The sample includes all 25 NSE symbols on August 30, September 30 and October 28–31, 2024, plus four Nifty BeES observations in December 2019. Compare Yahoo Open, High, Low and Close against the official EQ rows. Require all four fields to agree within INR 0.01. The December 18, 2019 exchange quote is expressed in post-split units for comparison.

| Outcome | Instrument-days |
| --- | ---: |
| Matched on the comparison basis | 126 |
| Matched after a notice-backed unit conversion | 20 |
| Previously reviewed Nifty BeES corrections | 2 |
| ITC calibration | 1 |
| ITC matches on separate dates | 5 |

**The eight October 30–31 discrepancies.** Multiply the vendor OHLC by the factors below to check each field against the exchange archive. The archive is authoritative for the original daily prices. The factors describe the historical vendor snapshot. The audit stores both statuses and never rewrites the source series.

| Instrument | Factor | Evidence |
| --- | ---: | --- |
| BAJFINANCE | 10 | [NSE split and bonus notice](https://nsearchives.nseindia.com/content/circulars/FAOP68462.pdf) |
| HDFCBANK | 2 | [NSE bonus notice](https://nsearchives.nseindia.com/content/circulars/FAOP69840.pdf) |
| WIPRO | 2 | [NSE bonus notice](https://nsearchives.nseindia.com/content/circulars/FAOP65352.pdf) |
| ITC | 1.038512980955086 | Ratio of NSE close to Yahoo Close on August 30, 2024 |

The single ITC factor reconciled every OHLC field on September 30 and October 28–31. This resolves the sampled price discrepancy empirically. The [ITC demerger notice](https://niftyindices.com/Press_Release/ind_prs30122024.pdf) documents the event but leaves Yahoo's exact adjustment method unverified. The extended sample also checks the [Reliance bonus adjustment](https://nsearchives.nseindia.com/content/circulars/FAOP64621.pdf) for the two dates before October 28. Post-development notices are audit metadata only. The research engine receives no new trading inputs from these conversions.

### US opening-price checks

The [US audit](us-reconciliation.json) compares all 25 US instruments on October 3 and 4, 2022 with [NYSE Daily TAQ administrative samples](https://ftp.nyse.com/Historical%20Data%20Samples/DAILY%20TAQ/). Each file must have a matching session trailer. For each symbol, use the earliest positive A update between 09:30 inclusive and 10:00 exclusive, Eastern time. CTA updates can repeat. Verify distinct tape membership, and use subsequent splits within the development history to express Yahoo opens in contemporaneous units. The original benchmark hashes bind both reports to the same Yahoo inputs.

All 50 observations fell within the published bands. The median absolute difference from the band midpoint was 3.23 basis points, the maximum was 36.39, and 34 observations were within ten basis points. The [Limit Up–Limit Down plan](https://www.luldplan.com/) allows multiple reference-price mechanisms. Band containment is a plausibility check. The daily reconciliation below tests the same observations at finer precision.

### US development history

The [audit and input fingerprints](us-history.json) cover November 1, 2016 through October 31, 2024. The denominator is 25 fixed US listings times 2,013 NYSE calendar sessions. This is a selected universe subject to survivorship bias. Each comparison uses the same pinned Yahoo snapshot as the two-day study. No research bars were replaced.

| Yahoo comparison | FT/LSEG | Nasdaq historical site |
|---|---:|---:|
| Returned | 50,325 | 43,225 |
| Missing | 0 | 7,100 |
| Unresolved adjustment basis | 1,261 | 977 |
| Invalid reference range | 0 | 5 |
| Comparable | 49,064 | 42,243 |
| All four prices agree at cents | 48,398 | 41,832 |
| Volume exact in shares | 406 | 2,491 |
| Volume consistent with rounding only | 40,028 | 24,943 |
| Other volume differences | 8,630 | 14,809 |
| Prices at cents and volume exact | 400 | 2,466 |

The [Nasdaq historical endpoint](https://www.nasdaq.com/market-activity/stocks/aapl/historical) returned no sessions before December 18, 2017 in this vintage. The gap is 284 sessions per symbol. CVX, JNJ, JPM, WMT and XOM had opens outside Nasdaq's reported range on June 5, 2023. Exclude these five observations from the Nasdaq comparison. Quarantine IBM before November 4, 2021 on each available source because Yahoo's 1.046 adjustment cannot be treated as an integer share split. The two exclusion counts for IBM overlap.

Apply the two-day study's nominal-cent normalization and volume diagnostics below with the cumulative product of integer splits strictly after each session. Round the Nasdaq reference to split-adjusted cents half up. This tests displayed prices only. These retrospective factors are for data comparison and must never enter decision features.

On 42,243 common observations, all three sources agree on 168,467 of 168,972 price fields. All three report identical volume 275 times. FT and Nasdaq alone agree 17,215 times. All three volumes differ 22,471 times. Source overlap, adjustment methods, trade eligibility and correction cutoffs may affect these results. Agreement cannot establish trade eligibility or prove which source is correct.

**Modeling remains blocked.** No consolidated trade bars have been certified. The [public NYSE sample directory](https://ftp.nyse.com/Historical%20Data%20Samples/DAILY%20TAQ/) does not supply the development-period trade archive. Completing verification requires historical CTA and UTP consolidated trades or documented equivalent official aggregates covering the full period. Establish session boundaries, qualifying sale conditions, auction treatment, cancellations and corrections, and verify IBM's price and share bases separately before accepting a canonical series.

With the original private Yahoo snapshots and locked environment, run from the repository root with src on PYTHONPATH.

```sh
python -m quantedge_research.us_history .data/scale .data/full --fetch
python -m quantedge_research.us_history .data/scale .data/full
```

The first run retrieves missing responses with curl. Use a fresh cache directory for a new vintage. Both commands compare the complete report against the committed version, including response hashes and the digest of the private differences.csv. The CSV records Yahoo minus reference and explicit exclusions for each pair. Treat this diagnostic file as unverified if the command fails. Use --candidate to inspect changed evidence without approving it. A provider can revise or retire past sessions. Offline reproduction requires the original response files.

### US daily price and volume reconciliation

The [field-by-field report](us-daily-reconciliation.json) compares the original 25-symbol Yahoo snapshots on October 3 and 4, 2022 with [Financial Times historical data supplied by LSEG](https://markets.ft.com/data/equities/tearsheet/historical?s=AAPL:NSQ). The [source manifest](us-daily-sources.json) records listing codes, FT issue IDs and original response hashes. The report links the dated queries. Listing codes identify the FT instruments at retrieval time. The TAQ report identifies the historical tapes.

| Check | Result |
| --- | ---: |
| Open, high, low and close at common cent precision | 200 of 200 fields |
| Volume equal to the share | 1 of 50 observations |
| Volume consistent with round-lot reporting, excluding exact matches | 48 of 50 |
| Volume outside the rounding range | 1 of 50 |
| All five fields equal at the tested precision | 1 of 50 |

Use Yahoo Close for comparison. Adjusted Close includes distributions and would mix price bases. To suppress binary float noise, first restore the nominal cents using the TAQ study's split factors (10 for NVIDIA, 3 for Walmart, 1 otherwise), then convert back to split-adjusted units and round half up to LSEG's displayed cents. This cannot verify sub-cent precision after a split. For example, NVIDIA's October 3 low of 12.104999542236328 represents 121.05 before the split and rounds to 12.11 on the comparison basis.

Volume deltas are Yahoo minus LSEG in split-adjusted shares. Classify a nonzero difference as rounding-consistent only when Yahoo is an exact multiple of 100 times the split factor and the difference is at most half that increment. This is a diagnostic hypothesis. It does not prove Yahoo's processing method. DUK on October 3 matched exactly. For WM on October 3, Yahoo reported 1,615,000 and LSEG reported 1,615,144. [StatMuse](https://www.statmuse.com/money/ask/wm-stock-price-in-october-2022) also shows 1,615,144. Its upstream source may overlap. The reason for Yahoo's 144-share shortfall remains unknown.

The private export uses LSEG whole-share volume for all 50 rows, preserves the original Yahoo volume and comparison status, and keeps Yahoo price precision. The audit fails on missing dates, duplicates or changed fingerprints. It refuses to export a partial price match. This sample is a vendor cross-check. See the development history above for extended coverage and remaining gaps. The export is separate from strategy inputs and model training.

#### Reproduce the daily audit

Use the original Yahoo snapshots with the hashes in the TAQ report, the locked environment, and curl. Later provider revisions can change the inputs. Keep the private snapshots outside Git.

```bash
python -m quantedge_research.us_daily .data/scale .data/ft --fetch --export
```

Omit `--fetch` for an offline rerun. Compare the printed report with the committed JSON and verify the hash of `.data/ft/reconciled-us.csv` against `reconciled_csv_sha256`. The two-day sample cannot establish data quality for the rest of the development window.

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

Save the ten original NSE ZIPs under `.data/nse/` and the four NYSE GZIPs under `.data/taq/` using the exact filenames and URLs in the reports. Verify the downloaded SHA-256 fingerprints before comparing results. Run the following commands.

```bash
python -m quantedge_research.benchmark .data/scale --repetitions 20
python -m quantedge_research.reconcile .data/scale .data/nse --expanded
python -m quantedge_research.us_reconcile .data/scale .data/taq
```
