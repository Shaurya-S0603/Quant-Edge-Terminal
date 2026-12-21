"""Reconstruct a raw-price return history using only available event revisions."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite

import pandas as pd

from .data import total_return_index


@dataclass(frozen=True)
class ActionRevision:
    instrument_id: str
    event_id: str
    available_at: datetime
    ex_date: date
    source: str
    split_ratio: float = 1.0
    cash_dividend: float = 0.0
    cancelled: bool = False

    def __post_init__(self) -> None:
        if self.available_at.utcoffset() is None or not all(
            value.strip() for value in (self.source, self.event_id, self.instrument_id)
        ):
            raise ValueError("Events need a source, stable IDs and timezone-aware availability.")
        if (not isfinite(self.split_ratio) or self.split_ratio <= 0
                or not isfinite(self.cash_dividend) or self.cash_dividend < 0):
            raise ValueError("Invalid split or cash dividend.")


def as_of_returns(bars: pd.DataFrame, revisions: Iterable[ActionRevision], as_of: datetime) -> pd.DataFrame:
    """Build one decision-time vintage. Dividends use post-split units on ex-date."""
    if as_of.utcoffset() is None:
        raise ValueError("Use an aware decision timestamp.")
    available = bars["close_available_at"]
    if not isinstance(available.dtype, pd.DatetimeTZDtype) or available.isna().any():
        raise ValueError("Supply a timezone-aware availability time for each close.")
    visible = bars.loc[available <= as_of].copy()
    if visible.empty:
        raise ValueError("No closes available at this decision.")
    days = pd.to_datetime(visible["session"]).dt.date
    if any(day > stamp.date() for day, stamp in zip(days, visible["close_available_at"], strict=True)):
        raise ValueError("A future session cannot have an available close.")
    if not visible["close"].map(lambda price: isfinite(price) and price > 0).all():
        raise ValueError("Raw closes must be finite and positive.")
    instrument = visible["instrument_id"].iloc[0]
    latest: dict[str, ActionRevision] = {}
    seen: dict[tuple[str, datetime], ActionRevision] = {}
    for revision in revisions:
        if revision.instrument_id != instrument or revision.available_at > as_of:
            continue
        key = (revision.event_id, revision.available_at)
        if seen.setdefault(key, revision) != revision:
            raise ValueError("Conflicting event revisions at the same availability time.")
        previous = latest.get(revision.event_id)
        if previous is None or previous.available_at < revision.available_at:
            latest[revision.event_id] = revision
    # Never inherit retrospectively populated action fields from a vendor bar.
    visible["split_ratio"] = 1.0
    visible["cash_dividend"] = 0.0
    for revision in latest.values():
        if revision.cancelled or not days.min() <= revision.ex_date <= days.max():
            continue
        matches = days.eq(revision.ex_date)
        if not matches.any():
            raise ValueError("Missing raw session for an effective corporate action.")
        visible.loc[matches, "split_ratio"] *= revision.split_ratio
        visible.loc[matches, "cash_dividend"] += revision.cash_dividend
    visible["total_return_index"] = total_return_index(visible)
    return visible
