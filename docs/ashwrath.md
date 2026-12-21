# AshWrath review for QuantEdge

The project uses the private [AshWrath registry](https://github.com/Shaurya-S0603/AshWrath-Skills/tree/83b8983e38a5d361c973e03039ac0ebacd1cc9b8) at version 1.0. Its candidate workflows provide review checklists. This public project contains independently written rules and code. No upstream source was copied, installed or executed as part of the review. The upstream test files below were inspected, not run. Adoption is limited to the patterns below. No upstream repository or private registry entry was globally approved.

## Evidence and decisions

Each link pins the source tree used for README, license, implementation and test inspection.

| Source and license | Implementation and tests | Local decision and limit |
|---|---|---|
| [Lean](https://github.com/QuantConnect/Lean/tree/7c3aa6c6085586b729ed7cdd8c334fe692973ce0) · Apache-2.0 | Common/Orders/Fills/EquityFillModel.cs and Tests/Common/Orders/Fills/EquityFillModelTests.cs | Preserve event order and stress fill costs in symbol-replay.mjs. Daily next-shared-open proxies cannot model queues or certify stale tick handling. |
| [Qlib](https://github.com/microsoft/qlib/tree/8a165037314818e6d6b93dc165841e5582063a74) · MIT | qlib/data/dataset/handler.py and tests/data_mid_layer_tests/test_handler.py | Separate fitting from transformation and scoring in walk_forward.py and risk_review.py. No model dependency or claim of point-in-time vendor history. |
| [PyPortfolioOpt](https://github.com/robertmartin8/PyPortfolioOpt/tree/a6638d2e06dae6f444fd022cfd4b3c528902a85b) · MIT | pypfopt/risk_models.py and tests/test_risk_models.py | Use explicit shrinkage. QuantEdge keeps individual variances and shrinks cross-covariance toward zero, differing from the scaled identity example. Two sleeves permit a closed form. |
| [Google Benchmark](https://github.com/google/benchmark/tree/7a233d1c4d1525c91e81ec05b0928694b146585a) · Apache-2.0 | src/benchmark_runner.cc and test/repetitions_test.cc | Warm up and repeat equivalent inputs. Python wall time and traced allocation are local measurements. No C++ integration. |
| [uv](https://github.com/astral-sh/uv/tree/a70406241d221042b4f84ef646a2614639cf9aef) · MIT option | crates/uv-pip-commands/src/sync.rs and crates/uv/tests/pip/pip_sync.rs | Retain isolated Colab installation and required hashes. This pattern review is independent of the installed version. |
| [pytest](https://github.com/pytest-dev/pytest/tree/d1be9125e96cf00b919825f2a764d5de7f2ca8e0) · MIT | src/_pytest/python.py and testing/python/metafunc.py | Parameterize market and invalid date cases. Test future shocks and optimizer constraints. Simulated inputs cannot establish vendor entitlement. |

## What changed

The existing walk-forward engine already refits on preceding observations. Its training candidates trade on next opens and pay the configured 5 bps fee and 10 bps slippage. The additional risk analysis reads rounded, published net strategy and fixed-basket paths. It never changes positions in that ledger.

For each November 2018–2023 boundary, use the previous 252 paired daily returns. With sample variances a and b and shrunk covariance c equal to 0.8 times the sample covariance, minimize variance at trend weight (b − c) / (a + b − 2c). Clip to 20–80% and fall back to half in a flat case. Compare the following year's annualized sample volatility to the same 50/50 mix. Constant weights assume frictionless rebalancing between already costed sleeves. This is a risk diagnostic. There is no claim of executable excess return. VaR is the smallest loss among the worst ceiling of 5% of net observations. Expected shortfall averages those losses.

The CSV tester reruns the entire next-open ledger at the chosen cost plus 15 bps per side. It scales purchases for cash available after charges. Traded value is cumulative absolute filled notional divided by starting capital. Fractional units, flat costs and no impact are exploratory assumptions. The original exposure and execution rules are unchanged.

## Reproduce

With the locked environment and src on PYTHONPATH, run `python -m quantedge_research.risk_review --benchmark`. The [local measurement](../research/risk-benchmark.json) compares scalar sample standard deviation against a sliding NumPy view of the same 63-return windows. Both use 252 sessions per year, one warm-up, eleven timed runs and a separate tracemalloc pass. Equality is checked at relative tolerance 1e-12 and absolute tolerance 1e-14. The vectorized path trades higher temporary allocation for lower median latency. Traced peak is not process RSS. Runtime varies with hardware. CI verifies correctness and the input fingerprint.
