"""Shared reimbursement-statistics helpers.

Used by both the per-user stats router and the admin section router, so they
live outside any single router module. All amounts stay ``Decimal`` until the
response boundary, where ``to_float`` converts them for charting.

The ``aggregate_by_*`` functions take a plain ``list[Match]`` (already scoped
by the caller — per owner or per section) and return primitive dicts, so
per-match data and ``notes`` can never leak into a response by construction.
"""

from collections import defaultdict
from decimal import Decimal

from backend.app.models import Match, MatchStatus, ReimbursementState


def reimbursement_state(match: Match) -> ReimbursementState:
    """Derive the reimbursement state (not stored on the model)."""
    if match.status != MatchStatus.PLAYED or match.declared_amount is None:
        return ReimbursementState.NOT_APPLICABLE
    if match.reimbursement_received:
        return ReimbursementState.RECEIVED
    return ReimbursementState.PENDING


def received_value(match: Match) -> Decimal:
    """Amount actually cashed in: received_amount overrides declared_amount."""
    if not match.reimbursement_received:
        return Decimal(0)
    if match.received_amount is not None:
        return match.received_amount
    return match.declared_amount or Decimal(0)


def to_float(value: Decimal | None) -> float:
    return float(value or 0)


def aggregate_by_status(matches: list[Match]) -> list[dict]:
    counts: dict[str, int] = defaultdict(int)
    for m in matches:
        counts[reimbursement_state(m).value] += 1
    return [{"state": state, "count": count} for state, count in counts.items()]


def aggregate_by_category(matches: list[Match]) -> list[dict]:
    count: dict[str, int] = defaultdict(int)
    expected: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    for m in matches:
        count[m.category] += 1
        expected[m.category] += m.declared_amount or Decimal(0)
    return [
        {"category": cat, "count": count[cat], "expected_total": to_float(expected[cat])}
        for cat in sorted(count, key=lambda c: count[c], reverse=True)
    ]


def aggregate_by_role(matches: list[Match]) -> list[dict]:
    count: dict[str, int] = defaultdict(int)
    expected: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    applicable_count: dict[str, int] = defaultdict(int)
    for m in matches:
        count[m.role.value] += 1
        if reimbursement_state(m) != ReimbursementState.NOT_APPLICABLE:
            expected[m.role.value] += m.declared_amount or Decimal(0)
            applicable_count[m.role.value] += 1
    result = []
    for role_value in sorted(count):
        n = applicable_count[role_value]
        result.append(
            {
                "role": role_value,
                "count": count[role_value],
                "expected_total": to_float(expected[role_value]),
                "avg_amount": to_float(expected[role_value] / n) if n else 0.0,
            }
        )
    return result


def aggregate_by_month(matches: list[Match]) -> list[dict]:
    count: dict[str, int] = defaultdict(int)
    expected: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    received: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    for m in matches:
        key = m.match_date.strftime("%Y-%m")
        count[key] += 1
        if reimbursement_state(m) != ReimbursementState.NOT_APPLICABLE:
            expected[key] += m.declared_amount or Decimal(0)
            received[key] += received_value(m)
    return [
        {
            "month": month,
            "count": count[month],
            "expected_total": to_float(expected[month]),
            "received_total": to_float(received[month]),
        }
        for month in sorted(count)
    ]
