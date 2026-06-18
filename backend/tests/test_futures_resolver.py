"""Unit tests for the futures resolver — covers windowing without hitting Kite."""
from datetime import date, datetime, timedelta
import pytz

from futures_resolver import (
    Contract, ContractWindow, front_month_windows, coverage_summary,
    reset_cache_for_tests,
)

IST = pytz.timezone("Asia/Kolkata")


def _at(d: date, hh: int = 9, mm: int = 15) -> datetime:
    return IST.localize(datetime(d.year, d.month, d.day, hh, mm))


def _nifty_contracts() -> list[Contract]:
    """Three consecutive monthly NIFTY futures contracts (synthetic)."""
    return [
        Contract("NIFTY", "NFO", "NIFTY26APRFUT", 1001, date(2026, 4, 28), 65),
        Contract("NIFTY", "NFO", "NIFTY26MAYFUT", 1002, date(2026, 5, 26), 65),
        Contract("NIFTY", "NFO", "NIFTY26JUNFUT", 1003, date(2026, 6, 30), 65),
    ]


def test_front_month_windows_basic_chronology():
    contracts = _nifty_contracts()
    from_dt = _at(date(2026, 3, 1))
    to_dt = _at(date(2026, 6, 30), 15, 30)
    out = front_month_windows(contracts, from_dt, to_dt)
    assert len(out) == 3
    assert [w.contract.tradingsymbol for w in out] == [
        "NIFTY26APRFUT", "NIFTY26MAYFUT", "NIFTY26JUNFUT",
    ]
    # Strict chronology: each window ends ≤ next window starts
    for a, b in zip(out, out[1:]):
        assert a.window_end <= b.window_start


def test_front_month_windows_roll_boundary_uses_apr_then_may():
    """Apr 28 → covered by APR contract; Apr 29 → MAY contract takes over."""
    contracts = _nifty_contracts()
    out = front_month_windows(contracts, _at(date(2026, 4, 27)), _at(date(2026, 4, 30), 15, 30))
    syms = [w.contract.tradingsymbol for w in out]
    assert "NIFTY26APRFUT" in syms
    assert "NIFTY26MAYFUT" in syms
    apr = next(w for w in out if w.contract.tradingsymbol == "NIFTY26APRFUT")
    may = next(w for w in out if w.contract.tradingsymbol == "NIFTY26MAYFUT")
    assert apr.window_end.date() == date(2026, 4, 28)
    assert may.window_start.date() == date(2026, 4, 29)


def test_front_month_windows_clamps_to_request_range():
    contracts = _nifty_contracts()
    # ask for a window entirely inside MAY
    from_dt = _at(date(2026, 5, 5))
    to_dt = _at(date(2026, 5, 20), 15, 30)
    out = front_month_windows(contracts, from_dt, to_dt)
    assert len(out) == 1
    assert out[0].contract.tradingsymbol == "NIFTY26MAYFUT"
    assert out[0].window_start == from_dt
    assert out[0].window_end == to_dt


def test_front_month_windows_empty_when_no_contracts():
    assert front_month_windows([], _at(date(2026, 1, 1)), _at(date(2026, 2, 1))) == []


def test_front_month_windows_empty_when_request_outside_coverage():
    # request entirely after all contract expiries → no windows
    contracts = _nifty_contracts()
    out = front_month_windows(contracts,
                              _at(date(2026, 8, 1)), _at(date(2026, 9, 1)))
    assert out == []


def test_coverage_summary_full_coverage():
    contracts = _nifty_contracts()
    from_dt = _at(date(2026, 4, 1))
    to_dt = _at(date(2026, 6, 30), 15, 30)
    windows = front_month_windows(contracts, from_dt, to_dt)
    cov = coverage_summary(windows, from_dt, to_dt)
    assert cov["covered_pct"] > 95.0
    assert cov["contracts"] == [w.contract.tradingsymbol for w in windows]
    assert cov["back_adjusted"] is False


def test_coverage_summary_partial_coverage():
    contracts = _nifty_contracts()
    # request 1 year but contracts only cover ~3 months — coverage should be < 30%
    from_dt = _at(date(2025, 7, 1))
    to_dt = _at(date(2026, 6, 30), 15, 30)
    windows = front_month_windows(contracts, from_dt, to_dt)
    cov = coverage_summary(windows, from_dt, to_dt)
    assert cov["covered_pct"] < 40.0
    assert cov["covered_seconds"] > 0


def teardown_function():
    reset_cache_for_tests()
