from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Barrier

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from africasignal.merchant_prices.service import (
    PriceError,
    PriceFact,
    bind_listing,
    canonical_gtin,
    current_preview,
    normalize_quantity,
    qualify_source,
    record_observation,
    register_branch,
    register_merchant,
    register_variant,
    review_duplicate,
    set_listing_hold,
)
from africasignal.models import (
    EvidenceDocument,
    Merchant,
    OfferObservation,
    Operator,
    Place,
    ProductVariant,
    Source,
    SourcePermission,
)
from africasignal.sources.console import ConsoleError, set_source_active

NOW = datetime(2026, 12, 19, 12, tzinfo=UTC)
START = NOW - timedelta(hours=1)


def make_data(session):
    source = Source(
        slug="fixture-price",
        name="Fixture",
        kind="company",
        adapter="merchant_price",
        active=False,
        schedule_minutes=60,
    )
    operator = Operator(
        email="price@example.invalid",
        role="admin",
        password_hash="fixture",
        totp_secret_enc="fixture",
    )
    place = Place(kind="city", name="Lagos")
    merchant = Merchant(key="fixture-merchant", name="Fixture Merchant")
    variant = ProductVariant(
        key="rice-1kg",
        product_key="rice",
        name="Rice 1 kg",
        base_unit="g",
        quantity=Decimal("1000"),
        pack_count=1,
    )
    session.add_all([source, operator, place, merchant, variant])
    session.flush()
    permission = SourcePermission(
        source_id=source.id,
        version=1,
        may_collect=True,
        may_store_full_text=False,
        may_republish_numbers=True,
        approved_at=START,
        approved_by_operator_id=operator.id,
        rights_basis="Synthetic permission fixture",
        review_due_at=NOW + timedelta(days=1),
    )
    session.add(permission)
    session.flush()
    qualification = qualify_source(
        session,
        operator,
        source.id,
        dataset_key="fixture",
        endpoint_url="https://example.invalid/prices",
        scope="branch",
        rights_reference="Fixture agreement",
        sample_reference="Fixture sample",
        max_age_seconds=3600,
        expires_at=NOW + timedelta(days=1),
        now=START,
    )
    url = "https://example.invalid/prices/123"
    evidence = EvidenceDocument(
        source_id=source.id,
        url=url,
        canonical_url=url,
        retrieved_at=NOW,
        content_sha256="a" * 64,
        storage_key="fixture",
        mime="application/json",
        retention_until=NOW + timedelta(days=1),
    )
    session.add(evidence)
    session.flush()
    branch = register_branch(
        session,
        operator,
        source_id=source.id,
        qualification_id=qualification.id,
        evidence_id=evidence.id,
        merchant_id=merchant.id,
        key="lagos-1",
        name="Lagos branch",
        place_id=place.id,
        now=NOW,
    )
    identity = dict(
        source_id=source.id,
        qualification_id=qualification.id,
        external_id="offer-1",
        merchant_id=merchant.id,
        branch_id=branch.id,
        service_place_id=None,
        variant_id=variant.id,
        evidence_id=evidence.id,
        now=NOW,
    )
    listing = bind_listing(session, operator, **identity)
    return source, operator, permission, qualification, evidence, listing, identity


@pytest.fixture
def data(session):
    return make_data(session)


def observe(session, data, fact=None):
    _, operator, _, qualification, evidence, listing, _ = data
    fact = fact or PriceFact(
        220000, 1, "in_stock", "pickup", NOW, NOW + timedelta(minutes=30), state="verified"
    )
    return record_observation(
        session,
        listing_id=listing.id,
        qualification_id=qualification.id,
        evidence_id=evidence.id,
        fact=fact,
        now=NOW,
        operator=operator,
    )


def test_units_and_gtin():
    assert normalize_quantity(Decimal("0.5"), "kg", 3) == (Decimal("1500"), "g")
    assert normalize_quantity(Decimal("2"), "l") == (Decimal("2000"), "ml")
    assert canonical_gtin("4006381333931") == "04006381333931"
    for unit in ("gallon", "litres", "KG"):
        with pytest.raises(PriceError):
            normalize_quantity(Decimal("1"), unit)
    with pytest.raises(PriceError):
        normalize_quantity(Decimal("NaN"), "kg")
    with pytest.raises(PriceError):
        canonical_gtin("4006381333932")


def test_exact_mapping_and_replay(session, data):
    source, operator, _, _, _, listing, identity = data
    assert bind_listing(session, operator, **identity).id == listing.id
    variant = ProductVariant(
        key="rice-2kg",
        product_key="rice",
        name="Rice 2 kg",
        base_unit="g",
        quantity=Decimal(2000),
        pack_count=1,
    )
    session.add(variant)
    session.flush()
    with pytest.raises(PriceError, match="conflicts"):
        bind_listing(session, operator, **{**identity, "variant_id": variant.id})
    with pytest.raises(ConsoleError, match="not enabled"):
        set_source_active(session, operator, source.id, True)
    first = observe(session, data)
    assert observe(session, data).id == first.id
    assert session.scalar(select(func.count()).select_from(OfferObservation)) == 1
    assert [row.id for row in current_preview(session, NOW)] == [first.id]


def test_conflict_and_supersession(session, data):
    first = observe(session, data)
    fact = PriceFact(
        225000, 1, "in_stock", "pickup", NOW, NOW + timedelta(minutes=30), state="verified"
    )
    conflict = observe(session, data, fact)
    assert current_preview(session, NOW) == []
    correction = observe(session, data, replace(fact, supersedes_id=conflict.id))
    assert current_preview(session, NOW) == []
    # Resolve both competing facts, retaining the verified correction and history.
    observe(session, data, replace(fact, supersedes_id=first.id, state="withdrawn"))
    assert current_preview(session, NOW) == []
    # A later independently verified price supersedes the timestamp conflict.
    previous_evidence = data[4]
    evidence = EvidenceDocument(
        source_id=previous_evidence.source_id,
        url=previous_evidence.url,
        canonical_url=previous_evidence.canonical_url,
        retrieved_at=NOW + timedelta(minutes=1),
        content_sha256="b" * 64,
        storage_key="fixture-2",
        mime="application/json",
    )
    session.add(evidence)
    session.flush()
    later = replace(fact, observed_at=NOW + timedelta(minutes=1))
    row = record_observation(
        session,
        listing_id=data[5].id,
        qualification_id=data[3].id,
        evidence_id=evidence.id,
        fact=later,
        now=NOW + timedelta(minutes=1),
        operator=data[1],
    )
    assert [item.id for item in current_preview(session, NOW + timedelta(minutes=1))] == [row.id]
    assert correction.supersedes_id == conflict.id


def test_no_fallback_after_expiry_or_hold(session, data):
    older = PriceFact(
        200000,
        1,
        "in_stock",
        "pickup",
        NOW - timedelta(minutes=10),
        NOW + timedelta(minutes=40),
        state="verified",
    )
    observe(session, data, older)
    newer = replace(older, observed_at=NOW, expires_at=NOW + timedelta(minutes=5))
    latest = observe(session, data, newer)
    assert [row.id for row in current_preview(session, NOW)] == [latest.id]
    assert current_preview(session, NOW + timedelta(minutes=6)) == []
    set_listing_hold(session, data[1], data[5].id, held=True, reason="Identity dispute")
    assert current_preview(session, NOW) == []
    set_listing_hold(session, data[1], data[5].id, held=False, reason="Reviewed")
    assert current_preview(session, NOW)


def test_current_permission_and_evidence_invalidation(session, data):
    source, operator, _, _, evidence, _, _ = data
    observe(session, data)
    evidence.status = "withdrawn"
    assert current_preview(session, NOW) == []
    evidence.status = "active"
    assert current_preview(session, NOW)
    session.add(
        SourcePermission(
            source_id=source.id,
            version=2,
            may_collect=False,
            may_store_full_text=False,
            may_republish_numbers=False,
            approved_at=NOW,
            approved_by_operator_id=operator.id,
            rights_basis="Fixture revocation",
            review_due_at=NOW + timedelta(days=1),
        )
    )
    assert current_preview(session, NOW) == []
    with pytest.raises(PriceError, match="permission"):
        observe(session, data)


def test_endpoint_and_duplicate_review(session, data):
    _, operator, _, _, evidence, listing, identity = data
    evidence.url = "https://example.invalid/prices-elsewhere/123"
    with pytest.raises(PriceError, match="endpoint"):
        observe(session, data)
    evidence.url = evidence.canonical_url
    observe(session, data)
    duplicate = Merchant(key="other-merchant", name="Duplicate merchant")
    session.add(duplicate)
    session.flush()
    review_duplicate(
        session, operator, "merchant", listing.merchant_id, duplicate.id, reason="Review"
    )
    assert current_preview(session, NOW) == []
    review_duplicate(session, operator, "merchant", listing.merchant_id, None, reason="Undo review")
    assert current_preview(session, NOW)
    with pytest.raises(PriceError, match="branch"):
        bind_listing(session, operator, **{**identity, "merchant_id": duplicate.id})


def test_catalogue_registration(session, data):
    operator = data[1]
    merchant = register_merchant(session, operator, key="another", name="Another")
    assert register_merchant(session, operator, key="another", name="Another").id == merchant.id
    with pytest.raises(PriceError, match="conflicts"):
        register_merchant(session, operator, key="another", name="Different")
    fields = dict(
        key="milk-packs",
        product_key="milk",
        name="Milk",
        quantity=Decimal("0.5"),
        unit="l",
        pack_count=2,
        gtin="4006381333931",
    )
    variant = register_variant(session, operator, **fields)
    assert (variant.quantity, variant.base_unit, variant.gtin) == (
        Decimal("1000"),
        "ml",
        "04006381333931",
    )
    assert register_variant(session, operator, **fields).id == variant.id
    with pytest.raises(PriceError, match="conflicts"):
        register_variant(session, operator, **{**fields, "key": "milk-other"})


def test_single_observation_correction(session, data):
    first = observe(session, data)
    corrected = observe(
        session,
        data,
        PriceFact(
            230000,
            1,
            "in_stock",
            "pickup",
            NOW,
            NOW + timedelta(minutes=30),
            state="verified",
            supersedes_id=first.id,
        ),
    )
    assert [row.id for row in current_preview(session, NOW)] == [corrected.id]
    assert session.get(OfferObservation, first.id).price_kobo == 220000


def test_concurrent_replay_on_postgres(engine):
    with Session(engine) as setup:
        source, operator, _, qualification, evidence, listing, _ = make_data(setup)
        ids = source.id, operator.id, qualification.id, evidence.id, listing.id
        setup.commit()

    _, operator_id, qualification_id, evidence_id, listing_id = ids
    start = Barrier(2, timeout=10)

    def write():
        with Session(engine) as db:
            operator = db.get(Operator, operator_id)
            start.wait()
            row = record_observation(
                db,
                listing_id=listing_id,
                qualification_id=qualification_id,
                evidence_id=evidence_id,
                now=NOW,
                operator=operator,
                fact=PriceFact(
                    220000,
                    1,
                    "in_stock",
                    "pickup",
                    NOW,
                    NOW + timedelta(minutes=30),
                    state="verified",
                ),
            )
            row_id = row.id
            db.commit()
            return row_id

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = list(pool.map(lambda _: write(), range(2)))
        assert first == second
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(OfferObservation)) == 1
    finally:
        # This module owns a disposable database; remove only the committed fixture rows.
        with engine.begin() as connection:
            for statement in (
                "DELETE FROM offer_observation WHERE listing_id = :listing",
                "DELETE FROM offer_listing WHERE id = :listing",
                "DELETE FROM merchant_branch WHERE evidence_id = :evidence",
                "DELETE FROM product_variant WHERE key = 'rice-1kg'",
                "DELETE FROM merchant WHERE key = 'fixture-merchant'",
                "DELETE FROM place WHERE name = 'Lagos'",
                "DELETE FROM price_source_qualification WHERE id = :qualification",
                "DELETE FROM evidence_document WHERE id = :evidence",
                "DELETE FROM source_permission WHERE source_id = :source",
                "DELETE FROM source WHERE id = :source",
                "DELETE FROM audit_log WHERE operator_id = :operator",
                "DELETE FROM operator WHERE id = :operator",
            ):
                connection.execute(
                    text(statement),
                    dict(
                        source=ids[0],
                        operator=operator_id,
                        qualification=qualification_id,
                        evidence=evidence_id,
                        listing=listing_id,
                    ),
                )


def test_new_permission_requires_requalification_and_mapping_review(session, data):
    source, operator, _, _, evidence, listing, identity = data
    initial = observe(session, data)
    session.add(
        SourcePermission(
            source_id=source.id,
            version=2,
            may_collect=True,
            may_store_full_text=False,
            may_republish_numbers=True,
            approved_at=NOW,
            approved_by_operator_id=operator.id,
            rights_basis="Updated fixture agreement",
            review_due_at=NOW + timedelta(days=1),
        )
    )
    session.flush()
    assert current_preview(session, NOW) == []
    renewal = qualify_source(
        session,
        operator,
        source.id,
        dataset_key="fixture",
        endpoint_url="https://example.invalid/prices",
        scope="branch",
        rights_reference="Updated fixture agreement",
        sample_reference="New sample",
        max_age_seconds=3600,
        expires_at=NOW + timedelta(days=1),
        now=NOW,
    )
    fact = PriceFact(
        230000,
        1,
        "in_stock",
        "pickup",
        NOW,
        NOW + timedelta(minutes=30),
        state="verified",
        supersedes_id=initial.id,
    )
    with pytest.raises(PriceError):
        record_observation(
            session,
            listing_id=listing.id,
            qualification_id=renewal.id,
            evidence_id=evidence.id,
            fact=fact,
            now=NOW,
            operator=operator,
        )
    assert (
        bind_listing(session, operator, **{**identity, "qualification_id": renewal.id}).id
        == listing.id
    )
    corrected = record_observation(
        session,
        listing_id=listing.id,
        qualification_id=renewal.id,
        evidence_id=evidence.id,
        fact=fact,
        now=NOW,
        operator=operator,
    )
    assert [row.id for row in current_preview(session, NOW)] == [corrected.id]


def test_online_scope_requires_service_place(session, data):
    source, operator, _, _, evidence, listing, identity = data
    online = qualify_source(
        session,
        operator,
        source.id,
        dataset_key="online-fixture",
        endpoint_url="https://example.invalid/prices",
        scope="online",
        rights_reference="Fixture agreement",
        sample_reference="Online sample",
        max_age_seconds=3600,
        expires_at=NOW + timedelta(days=1),
        now=START,
    )
    with pytest.raises(PriceError, match="service place"):
        bind_listing(session, operator, **{**identity, "qualification_id": online.id})
    place_id = session.scalar(select(Place.id).where(Place.name == "Lagos"))
    row = bind_listing(
        session,
        operator,
        **{
            **identity,
            "qualification_id": online.id,
            "branch_id": None,
            "service_place_id": place_id,
        },
    )
    assert row.id != listing.id and row.scope == "online"
    observation = record_observation(
        session,
        listing_id=row.id,
        qualification_id=online.id,
        evidence_id=evidence.id,
        fact=PriceFact(
            220000,
            1,
            "unknown",
            "delivery",
            NOW,
            NOW + timedelta(minutes=30),
            delivery_fee_kobo=None,
            state="verified",
        ),
        now=NOW,
        operator=operator,
    )
    assert [item.id for item in current_preview(session, NOW)] == [observation.id]


def test_branch_coordinates_must_be_inside_declared_place(session, data):
    from geoalchemy2 import WKTElement

    source, operator, _, qualification, evidence, listing, _ = data
    area = Place(
        kind="lga",
        name="Fixture area",
        geom=WKTElement("MULTIPOLYGON(((3 6,4 6,4 7,3 7,3 6)))", srid=4326),
    )
    session.add(area)
    session.flush()
    args = dict(
        source_id=source.id,
        qualification_id=qualification.id,
        evidence_id=evidence.id,
        merchant_id=listing.merchant_id,
        place_id=area.id,
        name="Verified branch",
        key="fixture-location",
        now=NOW,
    )
    branch = register_branch(
        session, operator, **args, latitude=Decimal("6.5"), longitude=Decimal("3.5")
    )
    assert branch.latitude == Decimal("6.5")
    with pytest.raises(PriceError, match="declared place boundary"):
        register_branch(
            session,
            operator,
            **{**args, "key": "outside"},
            latitude=Decimal("9"),
            longitude=Decimal("7"),
        )
