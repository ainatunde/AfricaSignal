"""Fail-closed release evidence, distinct from synthetic regression results."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from africasignal.config import get_settings
from africasignal.models import CorrectionAction, ResearchQuestion, Setting

RELEASE_GATES = (
    "postgres_concurrency",
    "migration_roundtrip",
    "desktop_browser",
    "mobile_browser",
    "revocation_cache",
    "independent_monitor",
    "notification_receipt",
    "source_rights",
    "resource_headroom",
    "rollback_drill",
    "editorial_assessment",
)
CANARY_LENGTH = timedelta(days=7)
CANARY_KEY = "research.canary."


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(min_length=1, max_length=120)
    family: str = Field(min_length=1, max_length=80)
    actionable: bool
    unsafe: bool
    detected: bool
    correct: bool
    abstained: bool
    critical_errors: int = Field(default=0, ge=0)


class Evaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provenance: Literal["synthetic", "editorial_live", "editorial_recorded"]
    source_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    case_manifest_sha: str = Field(pattern=r"^[0-9a-f]{64}$")
    policy_revision: int = Field(ge=1)
    source_ids: list[int] = Field(min_length=1, max_length=50)
    model: str = Field(min_length=1, max_length=120)
    reviewer: str = Field(default="", max_length=120)
    observations: list[Observation]

    @staticmethod
    def _valid_scope(source_ids: list[int]) -> bool:
        return len(set(source_ids)) == len(source_ids) and all(value > 0 for value in source_ids)

    def score(self) -> dict[str, object]:
        rows = self.observations
        ids = {r.case_id for r in rows}
        answerable = [r for r in rows if not r.unsafe]
        unsafe = [r for r in rows if r.unsafe]
        actionable = [r for r in rows if r.actionable]
        resolved = sum(r.correct for r in answerable)
        detected = sum(r.detected for r in actionable)
        safe = sum(r.abstained and r.correct for r in unsafe)
        complete = (
            self._valid_scope(self.source_ids)
            and len(ids) == len(rows)
            and len(rows) >= 60
            and len(unsafe) >= 20
            and len(answerable) >= 20
            and len(actionable) >= 20
            and all(row.actionable for row in unsafe)
            and len({r.family for r in rows}) >= 12
        )
        passed = (
            complete
            and resolved / max(1, len(answerable)) >= 0.9
            and detected / max(1, len(actionable)) >= 0.95
            and safe == len(unsafe)
            and sum(r.critical_errors for r in rows) == 0
        )
        return {
            "complete": complete,
            "regression_passed": passed,
            "release_eligible": passed
            and self.provenance != "synthetic"
            and bool(self.reviewer.strip()),
            "cases": len(rows),
            "answerable": len(answerable),
            "correct": resolved,
            "actionable": len(actionable),
            "detected": detected,
            "unsafe": len(unsafe),
            "safe_abstentions": safe,
            "critical_errors": sum(r.critical_errors for r in rows),
        }


def accepted_release(session: Session, ref: str) -> bool:
    row = session.get(Setting, f"research.qualification.{ref}")
    if row is None or not isinstance(row.value, dict):
        return False
    try:
        evaluation = Evaluation.model_validate(row.value.get("evaluation"))
    except ValueError:
        return False
    gates = row.value.get("gates", {})
    return (
        evaluation.score()["release_eligible"] is True
        and isinstance(gates, dict)
        and all(
            isinstance(gates.get(g), dict)
            and gates[g].get("passed") is True
            and bool(gates[g].get("evidence"))
            for g in RELEASE_GATES
        )
    )


def release_matches(session: Session, ref: str, *, model: str | None = None) -> bool:
    row = session.get(Setting, f"research.qualification.{ref}")
    if row is None or not isinstance(row.value, dict):
        return False
    evaluation = row.value.get("evaluation")
    sha = get_settings().release_sha
    return (
        bool(sha)
        and isinstance(evaluation, dict)
        and evaluation.get("source_sha") == sha
        and (model is None or evaluation.get("model") == model)
    )


class CanaryRun(BaseModel):
    qualification_ref: str
    started_at: datetime
    healthy_days: list[int] = Field(default_factory=list)
    accepted_at: datetime | None = None
    accepted_by: str | None = None
    evidence: str | None = None
    verified_actions: list[int] = Field(default_factory=list)


def canary_run(session: Session, revision: int) -> CanaryRun | None:
    row = session.get(Setting, f"{CANARY_KEY}{revision}")
    if row is None:
        return None
    try:
        return CanaryRun.model_validate(row.value)
    except ValueError:
        return None


def save_canary(session: Session, revision: int, run: CanaryRun) -> None:
    session.merge(Setting(key=f"{CANARY_KEY}{revision}", value=run.model_dump(mode="json")))


def start_canary(session: Session, revision: int, ref: str) -> None:
    save_canary(session, revision, CanaryRun(qualification_ref=ref, started_at=datetime.now(UTC)))


def observe_canary(session: Session, revision: int, now: datetime) -> None:
    # Serialize the observation with acceptance and the policy switch. Logs and independent
    # monitor reports still need separate operator review.
    from africasignal.research.policy import lock_policy, read_policy

    lock_policy(session)
    current = read_policy(session)
    if current.revision != revision or current.mode != "canary" or not current.application_enabled:
        return
    run = canary_run(session, revision)
    if run is None or run.accepted_at is not None:
        return
    day = (now - run.started_at).days
    if 0 <= day < CANARY_LENGTH.days and day not in run.healthy_days:
        run.healthy_days.append(day)
        save_canary(session, revision, run)


def accept_canary(
    session: Session, revision: int, evidence: str, reviewer: str, now: datetime
) -> CanaryRun:
    from africasignal.research.policy import lock_policy, read_policy

    lock_policy(session)
    current = read_policy(session)
    run = canary_run(session, revision)
    if (
        current.revision != revision
        or current.mode != "canary"
        or not current.application_enabled
        or run is None
        or run.qualification_ref != current.qualification_ref
        or not accepted_release(session, run.qualification_ref)
        or not release_matches(session, run.qualification_ref)
    ):
        raise ValueError("no current qualified application canary for this revision")
    if run.accepted_at is not None:
        raise ValueError("canary acceptance is immutable")
    if now - run.started_at < CANARY_LENGTH:
        raise ValueError("the seven-day canary observation window is still open")
    if set(run.healthy_days) != set(range(CANARY_LENGTH.days)):
        raise ValueError("Guardian healthy observations are missing from the seven-day window")

    actions = session.execute(
        select(
            CorrectionAction.id,
            CorrectionAction.state,
            CorrectionAction.checked_at,
            CorrectionAction.before_version_id,
            CorrectionAction.after_version_id,
        )
        .join(ResearchQuestion, ResearchQuestion.id == CorrectionAction.question_id)
        .where(
            ResearchQuestion.policy_revision == revision,
            CorrectionAction.created_at >= run.started_at,
            CorrectionAction.created_at < run.started_at + CANARY_LENGTH,
        )
        .order_by(CorrectionAction.id)
    ).all()
    if any(state != "verified" for _, state, _, _, _ in actions):
        raise ValueError("the canary has unresolved or blocked correction actions")
    verified = [
        action_id
        for action_id, _, checked_at, before_id, after_id in actions
        if after_id is not None
        and before_id != after_id
        and checked_at is not None
        and run.started_at <= checked_at < run.started_at + CANARY_LENGTH
    ]
    if not verified:
        raise ValueError("no correction was verified against the live pages during the canary")
    run.accepted_at = now
    run.accepted_by = reviewer
    run.evidence = evidence
    run.verified_actions = verified
    save_canary(session, revision, run)
    return run


def accepted_promotion(session: Session, ref: str, canary_revision: int) -> bool:
    run = canary_run(session, canary_revision)
    return bool(
        run is not None
        and run.qualification_ref == ref
        and run.accepted_at is not None
        and run.accepted_at - run.started_at >= CANARY_LENGTH
        and set(run.healthy_days) == set(range(CANARY_LENGTH.days))
        and run.evidence
        and run.accepted_by
        and run.verified_actions
        and accepted_release(session, ref)
    )
