"""One revisioned authority record. Pausing never grants permission to send externally."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from africasignal import audit
from africasignal.jobs.policy import WorkloadSchedule
from africasignal.models import Operator, Setting, WorkloadControl

KEY = "research.policy"
REVISION: Literal["as-research-1"] = "as-research-1"
JOB_KINDS = (
    "plan_research",
    "research_question",
    "judge_research",
    "apply_research",
    "verify_research",
)


class ResearchPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    revision: int = Field(default=1, ge=1)
    contract: Literal["as-research-1"] = REVISION
    mode: Literal["off", "shadow", "research", "canary", "active"] = "off"
    decisions_enabled: bool = False
    application_enabled: bool = False
    external_send_enabled: Literal[False] = False
    source_ids: list[int] = Field(default_factory=list, max_length=50)
    engineering_owner: str = Field(default="", max_length=120)
    editorial_owner: str = Field(default="", max_length=120)
    operating_owner: str = Field(default="", max_length=120)
    qualification_ref: str = Field(default="", max_length=200)
    canary_revision: int | None = Field(default=None, ge=1)
    max_questions_per_hour: int = Field(default=10, ge=1, le=10)
    max_fetches_per_hour: int = Field(default=30, ge=1, le=30)
    max_documents: int = Field(default=3, ge=1, le=3)
    max_attempts: int = Field(default=3, ge=1, le=3)
    max_model_calls: int = Field(default=2, ge=1, le=2)
    progress_minutes: int = Field(default=15, ge=5, le=60)

    @model_validator(mode="after")
    def authority(self) -> ResearchPolicy:
        if len(set(self.source_ids)) != len(self.source_ids) or any(
            i <= 0 for i in self.source_ids
        ):
            raise ValueError("source IDs must be unique positive integers")
        if self.application_enabled and (
            self.mode not in ("canary", "active") or not self.decisions_enabled
        ):
            raise ValueError(
                "automatic application requires qualified research and validated decisions"
            )
        if self.mode != "off" and not all(
            x.strip() for x in (self.engineering_owner, self.editorial_owner, self.operating_owner)
        ):
            raise ValueError(
                "enabled research requires named engineering, editorial and operating owners"
            )
        if self.mode in ("canary", "active") and not self.qualification_ref.strip():
            raise ValueError("automatic correction requires an accepted qualification reference")
        if self.mode == "active":
            if not self.application_enabled or self.canary_revision is None:
                raise ValueError("active mode requires a completed application canary")
        elif self.canary_revision is not None:
            raise ValueError("only active mode can reference a completed canary")
        return self


def read_policy(session: Session, *, lock: bool = False) -> ResearchPolicy:
    stmt = select(Setting).where(Setting.key == KEY)
    if lock:
        stmt = stmt.with_for_update(read=True)
    row = session.scalar(stmt)
    return ResearchPolicy.model_validate(row.value) if row else ResearchPolicy()


def lock_policy(session: Session) -> None:
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": KEY})


def configure(session: Session, operator: Operator, policy: ResearchPolicy, expected: int) -> None:
    from africasignal.research.qualification import (
        accepted_promotion,
        accepted_release,
        release_matches,
        start_canary,
    )

    lock_policy(session)
    old = read_policy(session)
    if old.revision != expected or policy.revision != expected + 1:
        raise ValueError("research policy changed; reload before saving")
    if policy.mode in ("canary", "active") and not release_matches(
        session, policy.qualification_ref
    ):
        raise ValueError("qualification must match the running release commit")
    if policy.mode == "canary":
        row = session.get(Setting, f"research.qualification.{policy.qualification_ref}")
        evaluation = row.value.get("evaluation", {}) if row and isinstance(row.value, dict) else {}

        if (
            not accepted_release(session, policy.qualification_ref)
            or evaluation.get("policy_revision") != policy.revision
            or sorted(evaluation.get("source_ids", [])) != sorted(policy.source_ids)
        ):
            raise ValueError("canary qualification has not passed all release gates")
        if policy.application_enabled:
            start_canary(session, policy.revision, policy.qualification_ref)
    if policy.mode == "active":
        mutable = {"revision", "mode", "canary_revision"}
        expected_canary = old.revision if old.mode == "canary" else old.canary_revision
        if (
            policy.canary_revision is None
            or policy.canary_revision != expected_canary
            or policy.model_dump(exclude=mutable) != old.model_dump(exclude=mutable)
            or not accepted_promotion(session, policy.qualification_ref, policy.canary_revision)
        ):
            raise ValueError("active mode requires the accepted canary with the same policy")
    stmt = insert(Setting).values(key=KEY, value=policy.model_dump(mode="json"))
    session.execute(
        stmt.on_conflict_do_update(
            index_elements=[Setting.key], set_={"value": stmt.excluded.value}
        )
    )
    audit.record(
        session,
        operator,
        "research.policy_changed",
        "setting",
        None,
        before=old.model_dump(),
        after=policy.model_dump(),
    )


def readiness(session: Session, now: datetime | None = None) -> tuple[str, str]:
    now = now or datetime.now(UTC)
    try:
        policy = read_policy(session)
    except ValueError:
        return "blocked", "invalid_policy"
    if policy.mode == "off":
        return "not_scheduled", "policy_off"
    if policy.mode in ("canary", "active"):
        from africasignal.research.qualification import (
            accepted_promotion,
            canary_run,
            release_matches,
        )

        if not release_matches(session, policy.qualification_ref):
            return "blocked", "qualification_release_mismatch"
        if policy.mode == "canary" and policy.application_enabled:
            run = canary_run(session, policy.revision)
            if not run or run.qualification_ref != policy.qualification_ref:
                return "blocked", "canary_run_unavailable"
        if policy.mode == "active" and (
            policy.canary_revision is None
            or not accepted_promotion(session, policy.qualification_ref, policy.canary_revision)
        ):
            return "blocked", "canary_acceptance_unavailable"
    control = session.scalar(select(WorkloadControl).where(WorkloadControl.name == "processing"))
    if control is None:
        return "blocked", "processing_control_missing"
    if not control.enabled:
        return "not_scheduled", "processing_paused"
    schedule = WorkloadSchedule.model_validate(control.schedule)
    if not schedule.allows(now):
        return "waiting_window", "processing_window_closed"
    if not policy.source_ids:
        return "blocked", "no_approved_source_scope"
    return "ready", policy.mode
