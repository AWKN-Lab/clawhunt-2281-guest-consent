"""Injectable "today" for S5-IP-005 tests (never depends on the wall clock)."""
from __future__ import annotations

from datetime import date


class FakeToday:
    def __init__(self, today: date):
        self._today = today

    def today(self) -> date:
        return self._today

    def set(self, today: date):
        self._today = today
