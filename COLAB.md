# QuantEdge in Google Colab

**Shaurya Singhal** · Historical market data and backtesting for US and NSE equities

[Open the notebook in Colab](https://colab.research.google.com/github/Shaurya-S0603/Quant-Edge-Terminal/blob/main/QuantEdge.ipynb) · [Download the project ZIP](https://github.com/Shaurya-S0603/Quant-Edge-Terminal/archive/refs/heads/main.zip) · [Alpaca dashboard](https://app.alpaca.markets/)

## First run

1. Sign in to Google and open the notebook above. Choose **File → Save a copy in Drive** and open your copy. Alternatively, extract the ZIP in Windows, visit [Colab](https://colab.research.google.com/), choose **File → Upload notebook**, and select `QuantEdge.ipynb`. Upload only the notebook. It retrieves the matching public source.
2. Choose **Runtime → Change runtime type → Python 3 → CPU**. Click **Connect**. You need internet access. You can leave VS Code closed.
3. Review the notebook before granting permissions. Run section **1** with the play button or Shift+Enter. Wait for **Ready**. The notebook clones the repository into `/content/QuantEdge` at engine revision `c623e43`. It installs uv and creates an isolated Python 3.12 environment with hash-checked dependencies. Editing a local ZIP does not change this pinned source.
4. Before running **2**, decide where to save files. Leave `SAVE_TO_DRIVE` off for a temporary demo. For persistent downloads, turn it on and approve the Drive mount for your own account. A mounted notebook can access your Drive. Use only trusted code. Keep `MyDrive/QuantEdge-Colab/private` unshared. Do not switch storage modes midway through a session.
5. Run **2**. Expect 71 Python tests to pass. If Node 22+ is available, five browser-engine tests also run. Older Node versions skip these optional tests. No provider account is needed.
6. Run **3** to open the frozen Strategy Lab. Switch markets, inspect historical equity and drawdowns, and explore the existing bootstrap simulations. If the iframe is clipped, enable `DOWNLOAD_LAB`, rerun **3**, and open `StrategyLab.html` in Chrome or Edge. The downloaded file includes the charts, replay code and portfolio report. It needs no running server.

7. Run **3B** to reproduce the US and NSE risk tables and compare 1,886 rolling-volatility windows. The JSON file under `.data/risk-*.json` includes hashes and timings. See [the research review](docs/ashwrath.md) for the formulas and limits.

Every optional action defaults to off. Once you enable switches, **Run all** will repeat those actions. Prefer running just the cell you need. On reconnect, rerun **1–3** with the same storage choice. Saving the notebook alone does not save runtime files.

## Alpaca credentials

1. Create or sign in to an [Alpaca](https://app.alpaca.markets/) account. Select **Paper Trading**. Find **API Keys** in the paper account dashboard and generate a dedicated paper key pair. If offered a choice, use historical market data access. Never use live brokerage credentials for this project. Keep the secret in a password manager when first displayed. Regenerating an existing pair can disrupt other apps.
2. In your Colab copy, open the **key icon** in the left sidebar, labeled **Secrets**. Choose **Add new secret** twice. Use the names exactly as printed below. Paste the two values separately without quotes, spaces or the word Bearer.
3. Enable **Notebook access** for both entries for your trusted copy. Approve the access prompt when section **4** runs. No GitHub token, broker URL or .env file is needed.

| Secret name | Value from Alpaca |
|---|---|
| `APCA_API_KEY_ID` | Paper API key ID |
| `APCA_API_SECRET_KEY` | Matching paper API secret |

The notebook reads the pair only when an enabled SIP download runs. The downloader uses authenticated GET requests to `data.alpaca.markets` for historical data. It contains no order submission step. Keep the notebook private, clear outputs before sharing, and revoke or rotate exposed credentials. Never post keys in a chat, screenshot, issue, notebook cell or ZIP.

## Acquire and verify data

| Section | Enable and run | Expected result |
|---|---|---|
| 4 | `CHECK_ACCESS` | 25 raw daily bars on November 1, 2016 followed by a local verification pass |
| 5 | `GET_TRADES` | One WM trade session on October 3, 2022 and an offline check. Change the ticker and date for another pilot |
| 6 | `GET_PANEL` | Nine calendar-year batches covering 25 instruments and 2,013 sessions. Expect 50,325 instrument-days across the annual batches |
| 6 | `VERIFY_ONLY` | Check a previously completed annual panel without credentials or a new provider request |
| 8 | `SAVE_BACKUP` | Download a private ZIP of SIP pages, manifests and any derived replay and risk JSON |

The program prints the first session, last session, instrument-days and record count per batch. Online and offline passes print the same counts. Do not sum them or add the one-day probe to the annual totals. A cached batch verifies existing files, so it cannot confirm newly rotated credentials. Disable `VERIFY_ONLY` before a fresh panel acquisition.

Open the **Files** sidebar and refresh. The private directory is `/content/QuantEdge/.data`. In Drive mode this points to `MyDrive/QuantEdge-Colab/private`. The `sip/bars` and `sip/trades` subfolders each contain request-specific folders. Every complete batch has a `manifest.json` plus compressed JSON pages. Rerun the same request after a disconnect to resume. Use one runtime per cache.

**Research limit.** The panel is raw daily data. Tick downloads are deliberately scoped to single sessions. Print count is not share volume. Trade eligibility, auctions, corrections, split bases and identity changes still require analysis. SIP downloads do not automatically replace the published Yahoo backtest or establish exchange certification. See [SIP methodology](research/sip.md) and [the coverage audit](research/history-engine.md).

## Test symbols and rebuild a report

In **7**, turn on `EXPORT_CSV` and enter `AAPL, MSFT` or `INFY.NS, TCS.NS`. Choose one to five unique symbols from one market per run. Extract `Symbols.zip`. In the section **3** lab, enter the same symbols, select a rule, choose dates and costs, and select all corresponding CSVs together. Click **Run historical test**. The lab also accepts your own ticker-named CSV files with Date or session, Open, Close and Adj Close. Keep every row inside November 1, 2016 through October 31, 2024.

For the approved 16-stock and two-ETF study, enable `REBUILD_REPLAY` separately. This downloads missing Yahoo development files, runs the existing walk-forward replay and bootstrap, saves the derived JSON and downloads `UpdatedLab.html`. Provider revisions can change results. The original frozen report stays in place. Yahoo downloads may be rate limited independently of Alpaca.

## Backup, restore and troubleshoot

- **Restore a backup** by extracting your own private ZIP locally. Upload the extracted `sip` folder and any report JSON directly into an empty `MyDrive/QuantEdge-Colab/private` folder. Keep `private/sip/bars` and `private/sip/trades` at that depth. Run sections 1 and 2 with Drive enabled. Use section 6 verification for the annual panel. The backup excludes API credentials, Yahoo cache files and raw Yahoo replay CSVs. Keep those CSVs separately if you need that vintage.
- **SecretNotFoundError or NotebookAccessError** means the exact names or notebook access toggles need checking. Run the cell again after fixing them.
- **HTTP 401** usually means mismatched or revoked keys. **HTTP 403** can indicate account permissions or historical SIP entitlement. Confirm the requested period and feed with Alpaca. The notebook does not buy data or switch to an alternate feed.
- **Rate limits or expired tokens** may require waiting and rerunning the same cell. For a stale or corrupt cache, preserve the original folder separately, then reacquire into an empty folder. Do not edit manifests to force a pass.
- **Missing modules or a different source revision** means you should back up files first, then select **Runtime → Disconnect and delete runtime**, reconnect and start from section 1. Use the notebook's `run(...)` helper for research modules because the kernel and project interpreters are separate.
- **Yahoo unavailable** leaves the frozen report usable. Import compatible CSVs for custom replay. If Drive has file-locking problems, use a fresh temporary runtime for Yahoo exports.

## Folder map

| File or directory | Purpose |
|---|---|
| `QuantEdge.ipynb` | Colab entry point with eight numbered steps |
| `src/quantedge_research/` | Python data engine, SIP downloader, historical strategy, lab bundler and registry |
| `research/site/` | HTML, CSS, JavaScript, tester and frozen portfolio report |
| `research/tests/` | Offline Python and JavaScript checks |
| `research/requirements-py312.lock` | Pinned dependency versions and hashes |
| `research/` and `docs/` | Strategy specifications, audit results and methodology |
| `.data/` | Created at runtime for private data. Excluded from public source archives |

The project archive contains the current source and derived public reports. Original private vendor snapshots, provider credentials, virtual environments and live registry databases are excluded. Exact vintage audits require the matching private inputs. The notebook never runs a holdout evaluation. A fresh Colab runtime is not a persistent authority for the single-use registry.
