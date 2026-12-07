"""Quota ledger: hard-stop semantics, refunds, month rollover, persistence."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from free_elevenlabs.quota import QuotaLedger, current_month


def test_reserve_within_limit(ledger: QuotaLedger) -> None:
    assert ledger.try_reserve("google-neural2", 1000, 400)
    assert ledger.used("google-neural2") == 400
    assert ledger.remaining("google-neural2", 1000) == 600


def test_hard_stop_at_limit(ledger: QuotaLedger) -> None:
    assert ledger.try_reserve("azure", 500, 500)
    assert not ledger.try_reserve("azure", 500, 1)
    assert ledger.used("azure") == 500


def test_reserve_crossing_limit_reserves_nothing(ledger: QuotaLedger) -> None:
    assert ledger.try_reserve("azure", 500, 400)
    assert not ledger.try_reserve("azure", 500, 200)
    assert ledger.used("azure") == 400


def test_unlimited_bucket_always_reserves(ledger: QuotaLedger) -> None:
    assert ledger.try_reserve("kokoro", None, 10**9)
    assert ledger.remaining("kokoro", None) is None


def test_refund_restores_quota(ledger: QuotaLedger) -> None:
    assert ledger.try_reserve("google-standard", 100, 100)
    ledger.refund("google-standard", 40)
    assert ledger.used("google-standard") == 60
    assert ledger.try_reserve("google-standard", 100, 40)


def test_refund_never_negative(ledger: QuotaLedger) -> None:
    ledger.refund("azure", 10)
    assert ledger.used("azure") == 0


def test_persistence_across_instances(tmp_path: Path) -> None:
    path = tmp_path / "quota.json"
    first = QuotaLedger(path)
    assert first.try_reserve("azure", 500_000, 1234)
    second = QuotaLedger(path)
    assert second.used("azure") == 1234


def test_month_rollover_is_separate_bucket(ledger: QuotaLedger) -> None:
    assert ledger.try_reserve("azure", 100, 100)
    last_month = "2026-11"
    assert ledger.used("azure", month=last_month) == 0
    assert ledger.used("azure", month=current_month()) == 100


def test_current_month_format() -> None:
    assert current_month(datetime(2026, 12, 8, tzinfo=timezone.utc)) == "2026-12"


def test_negative_reservation_rejected(ledger: QuotaLedger) -> None:
    with pytest.raises(ValueError):
        ledger.try_reserve("azure", 100, -1)


def test_corrupt_file_starts_fresh(tmp_path: Path) -> None:
    path = tmp_path / "quota.json"
    path.write_text("not json{{{", encoding="utf-8")
    ledger = QuotaLedger(path)
    assert ledger.used("azure") == 0
    assert ledger.try_reserve("azure", 10, 5)
