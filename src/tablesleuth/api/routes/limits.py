"""Endpoints for the limits that findings use."""

from fastapi import APIRouter, HTTPException, status

from tablesleuth.api.dependencies import Session
from tablesleuth.schemas.limits import LimitChanges, LimitInfo
from tablesleuth.services import findings

router = APIRouter(prefix="/limits", tags=["findings"])


def _describe(limits: findings.Limits) -> list[LimitInfo]:
    defaults = findings.Limits()
    return [
        LimitInfo(
            name=name,
            rule=findings.RULES[kind.rule].title,
            label=kind.label,
            unit=kind.unit,
            levels=list(kind.levels),
            values=findings.values_of(limits, name),
            defaults=findings.values_of(defaults, name),
        )
        for name, kind in findings.KINDS.items()
    ]


@router.get("")
async def get_limits(session: Session) -> list[LimitInfo]:
    """List from when on something counts as a problem, for all tables."""
    return _describe(await findings.load_limits(session))


@router.put("")
async def set_limits(session: Session, changes: LimitChanges) -> list[LimitInfo]:
    """Replace the limits. The next inspection of each table uses them."""
    try:
        return _describe(await findings.save_limits(session, changes.limits))
    except findings.LimitError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
