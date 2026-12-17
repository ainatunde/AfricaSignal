"""Real PostgreSQL research lineage, policy and recovery contracts."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy import func, select

from africasignal.jobs.handlers import JobContext, load_all
from africasignal.models import (
    AuditLog,
    CorrectionAction,
    GuardianCheckRun,
    Job,
    Place,
    ResearchDecision,
    ResearchQuestion,
    Setting,
    Situation,
    WorkloadControl,
)
from africasignal.operators import create_operator
from africasignal.publish.factfmt import fact_value_text
from africasignal.research.corrections import observe, verify
from africasignal.research.guardian import check as guardian_check
from africasignal.research.guardian import recover_verification
from africasignal.research.planner import mark, plan
from africasignal.research.policy import KEY, ResearchPolicy, configure, readiness
from africasignal.research.qualification import (
    RELEASE_GATES,
    accept_canary,
    canary_run,
)
from africasignal.web.queries import current_situation
from tests.integration.test_insight_candidates import NOW, _assessment, _source
from tests.unit.test_research_authority import evaluation


def seed(session):
    processing = session.scalar(select(WorkloadControl).where(WorkloadControl.name == "processing"))
    assert processing is not None
    processing.enabled = True
    country = Place(kind="country", code="NG", name="Nigeria")
    session.add(country)
    session.flush()
    source = _source(session)
    source.home_url = "https://source.example/"
    version = _assessment(session, source, country, item_code="pms_litre", change=12)
    version.unknowns = ["The latest official figure is for September"]
    policy = ResearchPolicy(
        mode="research",
        source_ids=[source.id],
        engineering_owner="engineer",
        editorial_owner="editor",
        operating_owner="operator",
    )
    mark(session, KEY, policy.model_dump())
    session.flush()
    assert readiness(session, NOW)[0] == "ready"
    return source, version, policy


def test_planner_dedupes_and_cancels_old_policy_generation(session):
    source, version, policy = seed(session)
    assert plan(session, NOW) == 1
    plan(session, NOW)
    assert (
        session.scalar(select(func.count()).select_from(Job).where(Job.kind == "research_question"))
        == 1
    )
    question = session.scalar(select(ResearchQuestion))
    assert question.scope["item_code"] == "pms_litre"
    assert question.scope["place_code"] == "NG"
    assert question.state == "queued"
    mark(session, KEY, policy.model_copy(update={"revision": 2}).model_dump())
    plan(session, NOW + timedelta(minutes=5))
    session.refresh(question)
    assert question.state == "cancelled"
    assert session.scalar(select(func.count()).select_from(ResearchQuestion)) == 2


def test_disabled_policy_enqueues_no_research(session):
    seed(session)
    mark(session, KEY, ResearchPolicy().model_dump())
    assert plan(session, NOW) == 0
    assert session.scalar(select(func.count()).select_from(ResearchQuestion)) == 0
    assert (
        session.scalar(select(func.count()).select_from(Job).where(Job.kind.like("%research%")))
        == 0
    )


def test_guardian_stall_incident_opens_and_recovers_with_two_observations(session):
    load_all()
    _, _, _ = seed(session)
    plan(session, NOW)
    question = session.scalar(select(ResearchQuestion))
    assert question is not None
    now = datetime.now(UTC)
    question.updated_at = now - timedelta(minutes=30)
    mark(session, "research.planner_progress", {"at": now.isoformat()})
    guardian_check(session, now)
    alert = session.get(Setting, "ops.alert.research_progress")
    assert alert is None or alert.value.get("state") != "open"
    guardian_check(session, now + timedelta(minutes=1))
    alert = session.get(Setting, "ops.alert.research_progress")
    assert alert is not None and alert.value["state"] == "open"

    question.state = "cancelled"
    question.updated_at = now + timedelta(minutes=2)
    guardian_check(session, now + timedelta(minutes=2))
    alert = session.get(Setting, "ops.alert.research_progress")
    assert alert is not None
    session.refresh(alert)
    assert alert.value["state"] == "open"
    guardian_check(session, now + timedelta(minutes=3))
    session.refresh(alert)
    assert alert.value["state"] == "resolved"


def test_unresolved_generation_reopens_only_after_daily_cooldown(session):
    seed(session)
    plan(session, NOW)
    first = session.scalar(select(ResearchQuestion))
    assert first is not None
    first.state = "unresolved"
    first.reason = "no_current_supported_passage"
    first.updated_at = NOW
    plan(session, NOW + timedelta(hours=23))
    assert session.scalar(select(func.count()).select_from(ResearchQuestion)) == 1
    plan(session, NOW + timedelta(hours=25))
    assert session.scalar(select(func.count()).select_from(ResearchQuestion)) == 2


def correction(session, now, revision):
    source, before, _ = seed(session)
    situation = session.get(Situation, before.situation_id)
    after = _assessment(
        session,
        source,
        session.get(Place, situation.place_id),
        item_code=situation.item_code,
        change=5,
        period="October 2026",
        situation=situation,
        version_number=2,
        supersedes_id=before.id,
    )
    question = ResearchQuestion(
        identity="canary-test",
        situation_id=situation.id,
        version_id=before.id,
        kind="official_revision",
        generation="source-revision",
        policy_revision=revision,
        scope={},
        state="verifying",
        next_due_at=now - timedelta(minutes=20),
        deadline_at=now + timedelta(days=1),
        updated_at=now - timedelta(minutes=20),
    )
    session.add(question)
    session.flush()
    decision = ResearchDecision(
        question_id=question.id,
        evidence_id=after.facts[0]["evidence_ids"][0],
        verdict="supported",
        method="recorded",
        provenance={},
    )
    session.add(decision)
    session.flush()
    action = CorrectionAction(
        question_id=question.id,
        decision_id=decision.id,
        before_version_id=before.id,
        after_version_id=after.id,
        state="verifying",
        created_at=now - timedelta(minutes=20),
    )
    session.add(action)
    session.flush()
    return source, question, action


def test_guardian_queues_one_read_only_recovery_and_verifier_checks_the_outcome(
    session, monkeypatch
):
    now = datetime.now(UTC)
    _, question, action = correction(session, now, 1)
    jobs = recover_verification(session, now)
    assert len(jobs) == 1
    assert recover_verification(session, now) == []
    job = session.get(Job, jobs[0])
    assert job.kind == "verify_research"
    record = session.scalar(
        select(AuditLog).where(AuditLog.action == "research.verification_requeued")
    )
    assert record.target_id == action.id
    monkeypatch.setattr(
        "africasignal.research.corrections._public_origin", lambda _: "https://test"
    )
    monkeypatch.setattr(
        "africasignal.research.corrections.observe", lambda *_: (False, {"facts_match": False})
    )
    context = JobContext(session, SimpleNamespace(payload=job.payload), "test")
    verify(context)
    assert action.state == "verifying"
    assert (
        session.scalar(select(func.count()).select_from(Job).where(Job.kind == "verify_research"))
        == 2
    )

    monkeypatch.setattr(
        "africasignal.research.corrections.observe", lambda *_: (True, {"facts_match": True})
    )
    verify(context)
    assert action.state == "verified"
    assert question.state == "resolved"
    assert recover_verification(session, now + timedelta(hours=1)) == []


def test_verifier_records_unchanged_source_for_future_research(session, monkeypatch):
    _, question, action = correction(session, datetime.now(UTC), 1)
    action.after_version_id = action.before_version_id
    monkeypatch.setattr(
        "africasignal.research.corrections._public_origin", lambda _: "https://test"
    )
    monkeypatch.setattr(
        "africasignal.research.corrections.observe", lambda *_: (True, {"facts_match": True})
    )
    context = JobContext(
        session,
        SimpleNamespace(payload={"question_id": question.id, "generation": question.generation}),
        "test",
    )
    verify(context)
    assert action.state == "verified"
    assert action.reason == "public_facts_unchanged"
    assert question.state == "unresolved"


def test_promotion_requires_seven_days_current_release_and_verified_correction(
    session, monkeypatch
):
    from africasignal.config import get_settings

    load_all()
    now = datetime.now(UTC)
    source, question, action = correction(session, now + timedelta(hours=1), 2)
    actor, _ = create_operator(session, "release@example.com", "staging-test-password", "admin")
    monkeypatch.setattr(get_settings(), "release_sha", "a" * 40)
    report = evaluation("editorial_recorded").model_copy(
        update={"policy_revision": 2, "source_ids": [source.id]}
    )
    session.add(
        Setting(
            key="research.qualification.release-test",
            value={
                "evaluation": report.model_dump(mode="json"),
                "gates": {
                    name: {"passed": True, "evidence": f"test:{name}"} for name in RELEASE_GATES
                },
            },
        )
    )
    session.flush()
    policy = ResearchPolicy(
        revision=2,
        mode="canary",
        source_ids=[source.id],
        engineering_owner="engineering",
        editorial_owner="editorial",
        operating_owner="ops",
        decisions_enabled=True,
        application_enabled=True,
        qualification_ref="release-test",
    )
    configure(session, actor, policy, 1)
    run = canary_run(session, 2)
    assert run is not None
    active = policy.model_copy(update={"revision": 3, "mode": "active", "canary_revision": 2})
    with pytest.raises(ValueError, match="accepted canary"):
        configure(session, actor, active, 2)
    with pytest.raises(ValueError, match="still open"):
        accept_canary(session, 2, "test:report", actor.email, run.started_at + timedelta(days=6))
    last_day = run.started_at + timedelta(days=7)
    with pytest.raises(ValueError, match="observations are missing"):
        accept_canary(session, 2, "test:report", actor.email, last_day)
    action.state = "verified"
    action.checked_at = run.started_at + timedelta(hours=2)
    question.state = "resolved"
    session.flush()
    first_probe_at = run.started_at + timedelta(hours=3)
    mark(session, "research.planner_progress", {"at": first_probe_at.isoformat()})
    guardian_check(session, first_probe_at)
    assert canary_run(session, 2).healthy_days == []
    for day in range(7):
        probe_at = first_probe_at + timedelta(days=day)
        mark(session, "research.planner_progress", {"at": probe_at.isoformat()})
        session.add_all(
            [
                GuardianCheckRun(
                    check_code="public_page",
                    subject_key=subject,
                    checked_at=probe_at,
                    status="pass",
                    summary="Observed staging page",
                )
                for subject in ("situation", "history")
            ]
        )
        guardian_check(session, probe_at)
    assert canary_run(session, 2).healthy_days == list(range(7))
    action.state = "blocked"
    session.flush()
    with pytest.raises(ValueError, match="unresolved"):
        accept_canary(session, 2, "test:report", actor.email, last_day)
    action.state = "verified"
    after_version_id = action.after_version_id
    action.after_version_id = action.before_version_id
    session.flush()
    with pytest.raises(ValueError, match="no correction was verified"):
        accept_canary(session, 2, "test:report", actor.email, last_day)
    action.after_version_id = after_version_id
    session.flush()

    accepted = accept_canary(
        session, 2, "test:report", actor.email, run.started_at + timedelta(days=7)
    )
    assert accepted.verified_actions == [action.id]
    with pytest.raises(ValueError, match="same policy"):
        configure(session, actor, active.model_copy(update={"max_attempts": 2}), 2)
    configure(session, actor, active, 2)
    assert readiness(session)[0] == "ready"
    monkeypatch.setattr(get_settings(), "release_sha", "b" * 40)
    assert readiness(session) == ("blocked", "qualification_release_mismatch")


def test_public_correction_guardian_requires_matching_current_facts_and_history(
    session, monkeypatch: pytest.MonkeyPatch
):
    _, version, _ = seed(session)
    situation = session.scalar(select(Situation).where(Situation.current_version_id == version.id))
    assert situation is not None
    current_view = current_situation(session, situation.slug)
    assert current_view is not None
    expected = [
        [
            " ".join(str(fact.get("label") or "").split()),
            " ".join(fact_value_text(fact).split()),
            " ".join(str(fact.get("period") or "").split()),
            " ".join(str(fact.get("source_label") or "").split()),
        ]
        for fact in current_view.version.facts
    ]
    observed = {
        "guardian_version_id": str(version.id),
        "guardian_status": current_view.effective_status,
        "guardian_fact_rows": expected,
    }
    monkeypatch.setattr(
        "africasignal.research.corrections._read_page",
        lambda _client, _origin, route: (
            "page",
            {"guardian_current_version_id": str(version.id)}
            if route.endswith("/history")
            else observed,
            [],
        ),
    )
    question = SimpleNamespace(situation_id=situation.id)
    action = SimpleNamespace(after_version_id=version.id)
    good, _ = observe(session, question, action, Mock(), "https://public.example")
    assert good
    observed["guardian_fact_rows"] = []
    good, result = observe(session, question, action, Mock(), "https://public.example")
    assert not good and result["facts_match"] is False
