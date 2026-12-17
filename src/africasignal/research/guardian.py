"""Research Guardian observations. Disabled, unavailable and recovered are different states."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import String, cast, inspect, literal, select
from sqlalchemy.orm import Session

from africasignal import audit, backup_alerts
from africasignal.backup_alerts import Finding
from africasignal.guardian.public_pages import CHECK_CODE as PUBLIC_CHECK
from africasignal.jobs import queue
from africasignal.jobs.handlers import get_handler
from africasignal.models import (
    CorrectionAction,
    GuardianCheckRun,
    Job,
    ResearchQuestion,
    Setting,
    Source,
)
from africasignal.models.runtime import JobDeduplication
from africasignal.publish.suspension import publication_suspended
from africasignal.research.policy import JOB_KINDS, read_policy, readiness
from africasignal.research.qualification import canary_run, observe_canary
from africasignal.sources.permissions import current_permission

CHECKS = {
    "autonomy_configuration": "Check schema, authority, handlers and permitted source scope.",
    "research_schedule": "Check scheduled progress; paused workloads are not scheduled.",
    "research_progress": "Check durable questions and source attempts for overdue work.",
    "correction_verification": (
        "Check applied corrections for independently observed public outcomes."
    ),
}


def evaluate(session: Session, now: datetime) -> list[Finding]:
    findings: list[Finding] = []
    status, reason = readiness(session, now)
    if status == "not_scheduled":
        return findings
    if status == "blocked":
        return [
            Finding(
                "autonomy_configuration",
                "Research is blocked by configuration.",
                {"reason": reason},
            )
        ]
    policy = read_policy(session)
    invalid_sources = []
    for source_id in policy.source_ids:
        source = session.get(Source, source_id)
        permission = current_permission(session, source_id)
        if (
            source is None
            or not source.active
            or permission is None
            or not permission.may_collect
            or permission.approved_at is None
            or (permission.review_due_at is not None and permission.review_due_at <= now)
            or (
                policy.application_enabled
                and (not permission.may_republish_numbers or source.adapter not in {"nbs", "nerc"})
            )
        ):
            invalid_sources.append(source_id)
    if invalid_sources:
        return [
            Finding(
                "autonomy_configuration",
                "A configured research source no longer has the required permission.",
                {"source_ids": invalid_sources},
            )
        ]
    missing = [kind for kind in JOB_KINDS if get_handler(kind) is None]
    tables = set(inspect(session.get_bind()).get_table_names())
    required = {"research_question", "research_attempt", "research_decision", "correction_action"}
    if missing or not required <= tables:
        findings.append(
            Finding(
                "autonomy_configuration",
                "Research handlers or schema are unavailable.",
                {"missing_handlers": missing, "missing_tables": sorted(required - tables)},
            )
        )
        return findings
    if status == "waiting_window":
        return findings
    row = session.get(Setting, "research.planner_progress")
    moment = None
    if row and isinstance(row.value, dict):
        try:
            moment = datetime.fromisoformat(row.value["at"])
        except (KeyError, ValueError, TypeError):
            pass
    if moment is None or moment.tzinfo is None or now - moment > timedelta(minutes=15):
        findings.append(
            Finding("research_schedule", "Research planner has no recent completed pass.", {})
        )
    stale = list(
        session.scalars(
            select(ResearchQuestion)
            .where(
                ResearchQuestion.state.in_(("queued", "researching", "evidence_ready", "applying")),
                ResearchQuestion.updated_at < now - timedelta(minutes=policy.progress_minutes),
            )
            .limit(20)
        )
    )
    if stale:
        findings.append(
            Finding(
                "research_progress",
                "Research questions have stopped making progress.",
                {"question_ids": [q.id for q in stale], "count": len(stale)},
            )
        )
    overdue = list(
        session.scalars(
            select(CorrectionAction)
            .where(
                CorrectionAction.state == "verifying",
                CorrectionAction.created_at < now - timedelta(minutes=15),
            )
            .limit(20)
        )
    )
    if overdue:
        findings.append(
            Finding(
                "correction_verification",
                "Applied corrections have not received a public verification result.",
                {"question_ids": [a.question_id for a in overdue], "count": len(overdue)},
            )
        )
    return findings


def _debounced(session: Session, now: datetime, findings: list[Finding]) -> list[Finding]:
    """Open after two bad checks and recover after two good checks."""
    current = {f.code: f for f in findings}
    result: list[Finding] = []
    for code in CHECKS:
        key = f"research.guardian.{code}"
        row = session.get(Setting, key)
        state = dict(row.value) if row and isinstance(row.value, dict) else {}
        failure = current.get(code)
        if failure:
            state["failures"] = int(state.get("failures", 0)) + 1
            state["successes"] = 0
            state["finding"] = {"summary": failure.summary, "detail": failure.detail}
            if state["failures"] >= 2:
                result.append(failure)
        elif state.get("failures", 0):
            state["successes"] = int(state.get("successes", 0)) + 1
            if state["successes"] < 2 and isinstance(state.get("finding"), dict):
                old = state["finding"]
                result.append(Finding(code, str(old["summary"]), dict(old["detail"])))
            else:
                state = {"failures": 0, "successes": 0}
        session.merge(Setting(key=key, value=state))
    return result


def recover_verification(session: Session, now: datetime) -> list[int]:
    """Queue one read-only recovery job for a lost verification, never reapply a write."""
    active_job = (
        select(Job.id)
        .where(
            Job.kind == "verify_research",
            Job.status.in_(("queued", "running")),
            Job.payload["question_id"].as_integer() == ResearchQuestion.id,
            Job.payload["generation"].as_string() == ResearchQuestion.generation,
        )
        .exists()
    )
    repair_key = "guardian:correction-verification:"
    attempted = (
        select(JobDeduplication.dedupe_key)
        .where(
            JobDeduplication.dedupe_key == literal(repair_key) + cast(CorrectionAction.id, String)
        )
        .exists()
    )
    rows = session.execute(
        select(ResearchQuestion.id, ResearchQuestion.generation, CorrectionAction.id)
        .join(CorrectionAction, CorrectionAction.question_id == ResearchQuestion.id)
        .where(
            CorrectionAction.state == "verifying",
            CorrectionAction.after_version_id.is_not(None),
            ResearchQuestion.state == "verifying",
            ResearchQuestion.next_due_at <= now,
            ResearchQuestion.updated_at <= now - timedelta(minutes=15),
            ~active_job,
            ~attempted,
        )
        .order_by(ResearchQuestion.updated_at, ResearchQuestion.id)
        .limit(20)
    )
    recovered = []
    for question_id, generation, action_id in rows:
        job_id = queue.enqueue(
            session,
            "verify_research",
            {"question_id": question_id, "generation": generation},
            dedupe_key=f"{repair_key}{action_id}",
            run_at=now,
            max_attempts=2,
        )
        if job_id is not None:
            recovered.append(job_id)
            audit.record_system(
                session,
                "research.verification_requeued",
                "correction_action",
                action_id,
                after={"question_id": question_id, "job_id": job_id},
            )
    return recovered


def _recent_visitor_pass(session: Session, now: datetime) -> bool:
    rows = session.execute(
        select(GuardianCheckRun.subject_key, GuardianCheckRun.status)
        .where(
            GuardianCheckRun.check_code == PUBLIC_CHECK,
            GuardianCheckRun.subject_key.in_(("situation", "history")),
            GuardianCheckRun.checked_at.between(now - timedelta(minutes=10), now),
        )
        .distinct(GuardianCheckRun.subject_key)
        .order_by(
            GuardianCheckRun.subject_key,
            GuardianCheckRun.checked_at.desc(),
            GuardianCheckRun.id.desc(),
        )
    ).all()
    return len(rows) == 2 and all(status == "pass" for _, status in rows)


def check(session: Session, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    findings = evaluate(session, now)
    if any(f.code == "correction_verification" for f in findings):
        recover_verification(session, now)
    if (
        not findings
        and readiness(session, now) == ("ready", "canary")
        and not publication_suspended(session)
        and _recent_visitor_pass(session, now)
    ):
        observe_canary(session, read_policy(session).revision, now)
    backup_alerts.apply(session, now, tuple(CHECKS), _debounced(session, now, findings))


def status(session: Session) -> dict[str, object]:
    state, reason = readiness(session)
    policy = read_policy(session)
    canary = canary_run(session, policy.canary_revision or policy.revision)
    return {
        "state": state,
        "reason": reason,
        "policy": policy.model_dump(),
        "checks": CHECKS,
        "canary": canary.model_dump(mode="json") if canary else None,
    }
