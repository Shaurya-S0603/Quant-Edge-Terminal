# QuantEdge development agreement

Apply AshWrath Skills for every QuantEdge change. Begin with [the project review](docs/ashwrath.md). Where authorized, read the private registry and project prompt at the pinned revision and select the relevant workflows. Use the documented rules here when private access is unavailable, and disclose any missing verification. Preserve private source material and credentials. Never make the runtime or public CI depend on the private repository.

## Before changing architecture

1. Inspect the affected implementation, callers, data contracts and regression tests. Reproduce a failure or measure the existing workload first.
2. Use Lean for execution review, Qlib for training and data boundaries, PyPortfolioOpt for allocation and risk, Google Benchmark for performance, uv for dependencies and pytest for every change. Consult only relevant workflows. For new patterns inspect upstream README, license, implementation and tests at a pinned SHA. Record evidence, compatibility and limitations in the review before adoption. Treat unaudited workflows as candidates.
3. Explain the smallest justified plan. Preserve strategy APIs, registry invariants, lab, portable HTML, notebook and existing behavior. Avoid implicit deployment or external side effects.

## Quantitative gates

- Use historical development dates from 2016-11-01 through 2024-10-31 only. Forbid access to the single-use holdout without explicit separate approval and the authoritative durable registry. Never reset, duplicate or bypass it. Predictive modeling remains paused pending consolidated verification.
- Require exchange calendars, ordered unique sessions, explicit currencies, point-in-time identifiers and corporate actions. Preserve original data hashes, quarantine discrepancies and report missing coverage. Keep private raw data and credentials outside source, outputs and logs.
- Fit transformations, risk matrices, optimization inputs and selection on strictly prior data. Record trial counts and timing. Use chronological folds, purge overlapping labels and embargo where needed. Add future-perturbation tests. Never tune using the final test.
- Preserve close decisions and next eligible open fills. Reject impossible fills. Account for available cash, turnover, commissions and slippage per side. Stress costs. Explicitly model liquidity, impact and borrow before making capacity or short-sale claims. Report gross and net results, benchmark, drawdown and uncertainty. Distinguish diagnostics from executable portfolios.
- Check covariance conditioning, concentration, bounds and infeasibility. Compare optimized risk to an equal allocation out of sample within development. Reject unsupported performance claims.
- Compare identical workloads and numeric outputs before optimization. Pin input hash and environment, warm up, repeat, report median, p95 and memory, and verify concurrency correctness when changing parallel execution. Do not gate CI on hardware-specific timings.

## Delivery

Run the locked Python 3.12 tests and Node replay tests from README. Run the risk benchmark for engine changes. Exercise market switching, simulation, CSV replay and standalone mode for interface changes. Refresh the notebook engine pin after an engine commit and test a clean setup. Keep the notebook output-free and private downloads opt-in. Report the tests actually run and remaining limits.
