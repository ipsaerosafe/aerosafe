"""Business rules management."""

from collections.abc import Sequence

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, require_supervisor
from app.models import Rule, User

router = APIRouter(prefix="/rules", tags=["rules"])


class RuleOut(BaseModel):
    """Business rule with its current threshold and state."""

    code: str
    name: str
    description: str
    threshold: float
    unit: str
    enabled: bool

    model_config = {"from_attributes": True}


class RuleUpdate(BaseModel):
    """Partial update of a rule; omitted fields are left unchanged."""

    threshold: float | None = Field(default=None, gt=0)
    enabled: bool | None = None


@router.get("", response_model=list[RuleOut])
def list_rules(
    db: Session = Depends(get_db), _: User = Depends(get_current_user)
) -> Sequence[Rule]:
    """List all business rules ordered by code.

    Args:
        db: database session.
        _: authenticated user (only checks the token).

    Returns:
        The rules, serialised by `RuleOut`.
    """
    return db.scalars(select(Rule).order_by(Rule.code)).all()


@router.put("/{code}", response_model=RuleOut)
def update_rule(
    code: str,
    payload: RuleUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_supervisor),
) -> Rule:
    """Change the threshold or the enabled state of a rule.

    Args:
        code: rule code (any case).
        payload: fields to update.
        db: database session.
        _: authenticated supervisor (only checks the role).

    Returns:
        The updated rule, serialised by `RuleOut`.

    Raises:
        HTTPException: 404 if the rule does not exist.
    """
    rule = db.get(Rule, code.upper())
    if rule is None:
        raise HTTPException(404, "Règle introuvable")
    if payload.threshold is not None:
        rule.threshold = payload.threshold
    if payload.enabled is not None:
        rule.enabled = payload.enabled
    db.commit()
    return rule
