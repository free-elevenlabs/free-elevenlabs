"""Monthly quota ledger with a hard stop.

Invariant: the ledger never lets a cloud provider be called past its
published free-tier limit. Google and Azure charge automatically past the
free allowance, so the ledger is the user's bill protection: when the
month's free characters are spent, the router fails over to the next
provider (ultimately to unlimited local voices) instead of spending money.

Usage is stored per provider per UTC calendar month in a small JSON file.
Writes are atomic (write-temp-then-rename) and guarded by a lock so
concurrent requests cannot double-spend the last characters.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast


def current_month(now: datetime | None = None) -> str:
    moment = now or datetime.now(timezone.utc)
    return moment.strftime("%Y-%m")


class QuotaLedger:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._data: dict[str, dict[str, int]] = {}
        self._load()

    def _load(self) -> None:
        try:
            raw: Any = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self._data = {}
            return
        cleaned: dict[str, dict[str, int]] = {}
        if isinstance(raw, dict):
            raw_map = cast("dict[Any, Any]", raw)
            for month_obj, per_provider_obj in raw_map.items():
                if not isinstance(month_obj, str) or not isinstance(per_provider_obj, dict):
                    continue
                per_provider = cast("dict[Any, Any]", per_provider_obj)
                bucket: dict[str, int] = {}
                for key_obj, value_obj in per_provider.items():
                    if isinstance(key_obj, str) and isinstance(value_obj, (int, float)):
                        bucket[key_obj] = int(value_obj)
                cleaned[month_obj] = bucket
        self._data = cleaned

    def _save_locked(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2, sort_keys=True), encoding="utf-8")
        tmp.replace(self._path)

    def used(self, provider: str, month: str | None = None) -> int:
        with self._lock:
            return self._data.get(month or current_month(), {}).get(provider, 0)

    def remaining(self, provider: str, limit: int | None, month: str | None = None) -> int | None:
        if limit is None:
            return None
        return max(0, limit - self.used(provider, month))

    def can_afford(self, provider: str, limit: int | None, chars: int) -> bool:
        """True if spending `chars` keeps the provider within its free limit."""
        if limit is None:
            return True
        return self.used(provider) + chars <= limit

    def try_reserve(self, provider: str, limit: int | None, chars: int) -> bool:
        """Atomically reserve `chars` against the free limit.

        Returns False (reserving nothing) if the reservation would cross
        the limit. Call `refund` if the provider call then fails.
        """
        if chars < 0:
            raise ValueError("chars must be >= 0")
        with self._lock:
            month = current_month()
            used = self._data.get(month, {}).get(provider, 0)
            if limit is not None and used + chars > limit:
                return False
            self._data.setdefault(month, {})[provider] = used + chars
            self._save_locked()
            return True

    def refund(self, provider: str, chars: int) -> None:
        with self._lock:
            month = current_month()
            used = self._data.get(month, {}).get(provider, 0)
            self._data.setdefault(month, {})[provider] = max(0, used - chars)
            self._save_locked()

    def snapshot(self) -> dict[str, dict[str, int]]:
        with self._lock:
            return {m: dict(p) for m, p in self._data.items()}
