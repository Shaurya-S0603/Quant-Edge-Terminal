# US consolidated data acquisition

**Status** — No authenticated SIP trades or bars acquired. No sessions certified. The public [NYSE TAQ listing](https://ftp.nyse.com/Historical%20Data%20Samples/DAILY%20TAQ/) lacks development-period trade files. Anonymous historical requests to Alpaca and Massive returned HTTP 401. No subscription or purchase was made.

## Source choice

Alpaca describes [historical SIP](https://docs.alpaca.markets/docs/historical-stock-data-1) as consolidated CTA and UTP data. Its [plan table](https://docs.alpaca.markets/docs/about-market-data-api) lists stock history since 2016 with a latest-15-minute restriction on Basic. Actual account permissions and the earliest accessible session need a credentialed check. Use an account authorized for this research. Keep responses private under the applicable terms. [Massive trades](https://massive.com/docs/flat-files/stocks/trades) are an alternative bulk source requiring separate access.

The [Alpaca FAQ](https://docs.alpaca.markets/docs/market-data-faq) includes an AAPL SIP daily example on September 29, 2023. Its 51,861,083 shares equal the pinned FT/LSEG observation. Yahoo reports 51,861,100 and Nasdaq reports 51,861,080. All four prices agree at cents, although the SIP example has a low of 170.341. The example is a parser fixture and a single observation outside the acquisition counts. It cannot establish aggregate rules or explain WM.

## Windows PowerShell

From the repository root with the locked research environment active, run the following. The prompt hides both values. Alternatively set APCA_API_KEY_ID and APCA_API_SECRET_KEY in a private process environment and omit --prompt. Never commit keys, paste them in chat or include them in command arguments.

```powershell
$env:PYTHONPATH = "src"
python -m quantedge_research.sip bars --day 2016-11-01 --prompt
python -m quantedge_research.sip trades --day 2022-10-03 --symbol WM --prompt
python -m quantedge_research.sip trades --day 2022-10-03 --symbol WM --offline
python -m quantedge_research.sip bars --prompt
python -m quantedge_research.sip bars --offline
```

The first request tests all 25 symbols on the earliest session. The second collects WM prints for the outstanding 144-share difference. Without --symbol the trade command covers the full panel on one date. The final two commands acquire and verify [raw daily bars](https://docs.alpaca.markets/reference/stockbars) in annual batches for 50,325 expected instrument-days. [Trade requests](https://docs.alpaca.markets/reference/stocktrades-1) require one explicit date to bound storage use. Do not launch a full tick archive until the pilot establishes storage needs and account limits.

## Acceptance and limits

The downloader selects SIP explicitly, disables symbol remapping and requests inclusive New York civil days. It retains original response bytes in compressed pages, follows pagination, and validates local sessions, bar ranges and trade fields. Each completed batch has a private manifest with the query, acquisition completion time, counts and SHA-256 digests. Repeating the same command reuses cached pages. Offline mode requires a completed manifest. For changed vintages, rejected pages or expired pagination tokens, move the affected private cache folder aside and start fresh. Use one writer per batch.

A complete page chain and positive trade counts cannot prove every eligible print is present. Reported trade records have no guaranteed complete cancel/correct history. Before certification, independently verify sale-condition rules, reporting delays, auctions, late corrections, extended hours, duplicate identities and historical ticker continuity. Reconcile nominal bars using separate price and share adjustments, especially IBM. No downloader output is connected to trading, model training, or the holdout registry.
