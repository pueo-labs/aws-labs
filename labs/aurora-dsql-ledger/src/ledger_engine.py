"""Aurora DSQL double-entry ledger with OCC SQLSTATE 40001 retry & idempotency proofs."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "transfers.json"


class OccSerializationConflict(RuntimeError):
    sqlstate = "40001"


class LocalDsqlLedger:
    """In-memory SQLite double-entry ledger simulating Aurora DSQL OCC retries."""

    def __init__(self, *, inject_occ_conflicts: int = 0) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("CREATE TABLE accounts (account_id TEXT PRIMARY KEY, balance_cents INTEGER NOT NULL)")
        self.conn.execute(
            "CREATE TABLE journal (idempotency_key TEXT PRIMARY KEY, from_account TEXT, to_account TEXT, amount_cents INTEGER)"
        )
        self._remaining_conflicts = inject_occ_conflicts
        self.occ_retries = 0

    def seed(self, accounts: list[dict[str, Any]]) -> None:
        for a in accounts:
            self.conn.execute(
                "INSERT INTO accounts (account_id, balance_cents) VALUES (?, ?)",
                (a["account_id"], int(a["balance_cents"])),
            )
        self.conn.commit()

    def total_system_balance(self) -> int:
        row = self.conn.execute("SELECT SUM(balance_cents) FROM accounts").fetchone()
        return int(row[0] or 0)

    def balance_of(self, account_id: str) -> int:
        row = self.conn.execute("SELECT balance_cents FROM accounts WHERE account_id = ?", (account_id,)).fetchone()
        return int(row[0])

    def transfer_with_occ_retry(
        self,
        *,
        idempotency_key: str,
        from_account: str,
        to_account: str,
        amount_cents: int,
        max_retries: int = 3,
    ) -> dict[str, Any]:
        if amount_cents <= 0:
            return {"status": "REJECTED", "reason": "non_positive_amount"}

        for attempt in range(max_retries + 1):
            try:
                if self._remaining_conflicts > 0:
                    self._remaining_conflicts -= 1
                    raise OccSerializationConflict("OC000: mutation conflicts with another transaction (40001)")

                existing = self.conn.execute(
                    "SELECT amount_cents FROM journal WHERE idempotency_key = ?", (idempotency_key,)
                ).fetchone()
                if existing:
                    return {"status": "IDEMPOTENT_REPLAY", "idempotency_key": idempotency_key, "retries": self.occ_retries}

                bal = self.balance_of(from_account)
                if bal < amount_cents:
                    return {
                        "status": "REJECTED_INSUFFICIENT_FUNDS",
                        "available_cents": bal,
                        "requested_cents": amount_cents,
                    }

                self.conn.execute(
                    "UPDATE accounts SET balance_cents = balance_cents - ? WHERE account_id = ?",
                    (amount_cents, from_account),
                )
                self.conn.execute(
                    "UPDATE accounts SET balance_cents = balance_cents + ? WHERE account_id = ?",
                    (amount_cents, to_account),
                )
                self.conn.execute(
                    "INSERT INTO journal (idempotency_key, from_account, to_account, amount_cents) VALUES (?, ?, ?, ?)",
                    (idempotency_key, from_account, to_account, amount_cents),
                )
                self.conn.commit()
                return {
                    "status": "COMMITTED",
                    "idempotency_key": idempotency_key,
                    "attempts": attempt + 1,
                    "retries": self.occ_retries,
                }
            except OccSerializationConflict:
                self.conn.rollback()
                self.occ_retries += 1
                if attempt >= max_retries:
                    return {"status": "FAILED_OCC_EXHAUSTED", "retries": self.occ_retries}
        return {"status": "FAILED_OCC_EXHAUSTED"}


def run_fixture_scenario() -> dict[str, Any]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    ledger = LocalDsqlLedger(inject_occ_conflicts=2)
    ledger.seed(data["accounts"])
    initial_total = ledger.total_system_balance()
    results = [ledger.transfer_with_occ_retry(**tx) for tx in data["transfers"]]
    return {
        "initial_total_cents": initial_total,
        "final_total_cents": ledger.total_system_balance(),
        "occ_retries_handled": ledger.occ_retries,
        "balances": {
            "BANK-A-SETTLE": ledger.balance_of("BANK-A-SETTLE"),
            "BANK-B-SETTLE": ledger.balance_of("BANK-B-SETTLE"),
        },
        "results": results,
    }


def lambda_handler(_event: dict[str, Any], _context: Any) -> dict[str, Any]:
    return run_fixture_scenario()
