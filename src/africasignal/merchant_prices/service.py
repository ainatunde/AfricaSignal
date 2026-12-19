"""Qualification, exact mapping and immutable private price observations.

Writes serialize on the source row, shared with permission changes. The current preview
is a single database snapshot; newest conflicting or ineligible facts suppress the listing.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import cast
from urllib.parse import SplitResult, urlsplit

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from africasignal import audit
from africasignal.models import (
    EvidenceDocument,
    Merchant,
    MerchantBranch,
    OfferListing,
    OfferObservation,
    Operator,
    Place,
    PriceSourceQualification,
    ProductVariant,
    Source,
    SourcePermission,
)
from africasignal.sources.permissions import current_permission


class PriceError(ValueError):
    pass


def _require_admin(operator: Operator) -> None:
    if operator.role != "admin" or operator.disabled_at is not None:
        raise PriceError("active administrator required")


def normalize_quantity(quantity: Decimal, unit: str, pack_count: int = 1) -> tuple[Decimal, str]:
    units = {
        "g": (1, "g"),
        "kg": (1000, "g"),
        "ml": (1, "ml"),
        "l": (1000, "ml"),
        "each": (1, "each"),
    }
    if (
        unit not in units
        or not quantity.is_finite()
        or quantity <= 0
        or type(pack_count) is not int
        or pack_count <= 0
    ):
        raise PriceError("invalid quantity, unit or pack count")
    multiplier, base = units[unit]
    total = quantity * multiplier * pack_count
    if total >= 10**12 or total != total.quantize(Decimal("0.000001")):
        raise PriceError("quantity exceeds supported precision")
    if base == "each" and total != total.to_integral_value():
        raise PriceError("each requires whole units")
    return total, base


def canonical_gtin(value: str) -> str:
    if len(value) not in (8, 12, 13, 14) or not value.isascii() or not value.isdigit():
        raise PriceError("invalid GTIN")
    check = sum(
        int(char) * (3 if index % 2 == 0 else 1) for index, char in enumerate(reversed(value[:-1]))
    )
    if (check + int(value[-1])) % 10:
        raise PriceError("invalid GTIN check digit")
    return value.zfill(14)


def _aware(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise PriceError("timestamps must include a timezone")
    return value.astimezone(UTC)


def _endpoint(url: str) -> SplitResult:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.port not in (None, 443)
        or "%" in parsed.path
        or "\\" in parsed.path
        or any(part in {".", ".."} for part in parsed.path.split("/"))
    ):
        raise PriceError("use an HTTPS endpoint without credentials, query or traversal")
    return parsed


def _matches(endpoint: str, url: str) -> bool:
    try:
        allowed = _endpoint(endpoint)
        observed = _endpoint(url)
    except ValueError:
        return False
    prefix = allowed.path.rstrip("/")
    return allowed.hostname == observed.hostname and (
        observed.path == prefix or observed.path.startswith(prefix + "/")
    )


def _source(session: Session, source_id: int) -> Source:
    source = session.scalar(
        select(Source)
        .where(Source.id == source_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if source is None or source.adapter != "merchant_price":
        raise PriceError("merchant price source required")
    return source


def _permission(session: Session, source_id: int, now: datetime) -> SourcePermission:
    permission = current_permission(session, source_id)
    if (
        permission is None
        or not permission.may_collect
        or not permission.may_republish_numbers
        or not permission.rights_basis
        or permission.approved_at is None
        or permission.approved_at > now
        or permission.review_due_at is None
        or permission.review_due_at <= now
    ):
        raise PriceError("current reviewed collection and numeric reuse permission required")
    return permission


def qualify_source(
    session: Session,
    operator: Operator,
    source_id: int,
    *,
    dataset_key: str,
    endpoint_url: str,
    scope: str,
    rights_reference: str,
    sample_reference: str,
    max_age_seconds: int,
    expires_at: datetime,
    now: datetime,
) -> PriceSourceQualification:
    _require_admin(operator)
    now, expires_at = _aware(now), _aware(expires_at)
    source = _source(session, source_id)
    permission = _permission(session, source.id, now)
    _endpoint(endpoint_url)
    if (
        scope not in {"branch", "online"}
        or type(max_age_seconds) is not int
        or max_age_seconds <= 0
        or max_age_seconds >= 2**31
        or not all(value.strip() for value in (dataset_key, rights_reference, sample_reference))
        or permission.review_due_at is None
        or not now < expires_at <= permission.review_due_at
    ):
        raise PriceError("qualification requires valid scope, sample, rights and review window")
    if (
        session.scalar(
            select(PriceSourceQualification.id).where(
                PriceSourceQualification.permission_id == permission.id,
                PriceSourceQualification.dataset_key == dataset_key,
            )
        )
        is not None
    ):
        raise PriceError(
            "dataset already qualified for this permission; use a new permission version"
        )
    row = PriceSourceQualification(
        permission_id=permission.id,
        dataset_key=dataset_key,
        endpoint_url=endpoint_url,
        scope=scope,
        rights_reference=rights_reference,
        sample_reference=sample_reference,
        max_age_seconds=max_age_seconds,
        qualified_by_operator_id=operator.id,
        qualified_at=now,
        expires_at=expires_at,
    )
    session.add(row)
    session.flush()
    audit.record(
        session,
        operator,
        "merchant_price.qualify",
        "price_source_qualification",
        row.id,
        after={
            "source_id": source.id,
            "permission_id": permission.id,
            "dataset": dataset_key,
            "scope": scope,
        },
    )
    return row


def _qualified(
    session: Session, source_id: int, qualification_id: int, now: datetime
) -> PriceSourceQualification:
    _source(session, source_id)
    permission = _permission(session, source_id, now)
    qualification = session.get(PriceSourceQualification, qualification_id)
    if (
        qualification is None
        or qualification.permission_id != permission.id
        or not qualification.qualified_at <= now < qualification.expires_at
    ):
        raise PriceError("current dataset qualification required")
    return qualification


def _evidence(
    session: Session,
    source_id: int,
    evidence_id: int,
    qualification: PriceSourceQualification,
    now: datetime,
) -> EvidenceDocument:
    evidence = session.scalar(
        select(EvidenceDocument)
        .where(EvidenceDocument.id == evidence_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        evidence is None
        or evidence.source_id != source_id
        or evidence.status != "active"
        or evidence.retrieved_at > now
        or evidence.retrieved_at < qualification.qualified_at
        or (evidence.retention_until is not None and evidence.retention_until <= now)
        or not _matches(qualification.endpoint_url, evidence.url)
        or not _matches(qualification.endpoint_url, evidence.canonical_url)
    ):
        raise PriceError("retained evidence within the qualified source and endpoint required")
    return evidence


def bind_listing(
    session: Session,
    operator: Operator,
    *,
    source_id: int,
    qualification_id: int,
    external_id: str,
    merchant_id: int,
    branch_id: int | None,
    service_place_id: int | None,
    variant_id: int,
    evidence_id: int,
    now: datetime,
) -> OfferListing:
    _require_admin(operator)
    now = _aware(now)
    qualification = _qualified(session, source_id, qualification_id, now)
    _evidence(session, source_id, evidence_id, qualification, now)
    merchant = session.get(Merchant, merchant_id)
    variant = session.get(ProductVariant, variant_id)
    branch = session.get(MerchantBranch, branch_id) if branch_id is not None else None
    if (
        not external_id.strip()
        or merchant is None
        or variant is None
        or merchant.merged_into_id is not None
        or variant.merged_into_id is not None
    ):
        raise PriceError("canonical merchant, product variant and external ID required")
    if qualification.scope == "branch":
        if (
            branch is None
            or branch.merchant_id != merchant_id
            or branch.merged_into_id is not None
            or service_place_id is not None
        ):
            raise PriceError("branch must belong to the exact merchant")
    elif (
        branch_id is not None
        or service_place_id is None
        or session.get(Place, service_place_id) is None
    ):
        raise PriceError("online listing requires a service place and no branch")
    existing = session.scalar(
        select(OfferListing).where(
            OfferListing.source_id == source_id,
            OfferListing.dataset_key == qualification.dataset_key,
            OfferListing.external_id == external_id,
        )
    )
    identity = (merchant_id, branch_id, service_place_id, variant_id, qualification.scope)
    if existing is not None:
        if identity != (
            existing.merchant_id,
            existing.branch_id,
            existing.service_place_id,
            existing.variant_id,
            existing.scope,
        ):
            raise PriceError("external listing identity conflicts with reviewed mapping")
        if existing.qualification_id != qualification.id:
            before = {
                "qualification_id": existing.qualification_id,
                "evidence_id": existing.evidence_id,
            }
            existing.qualification_id = qualification.id
            existing.evidence_id = evidence_id
            existing.reviewed_by_operator_id = operator.id
            audit.record(
                session,
                operator,
                "merchant_price.rebind_listing",
                "offer_listing",
                existing.id,
                before=before,
                after={"qualification_id": qualification.id, "evidence_id": evidence_id},
            )
        return existing
    row = OfferListing(
        source_id=source_id,
        dataset_key=qualification.dataset_key,
        qualification_id=qualification.id,
        external_id=external_id,
        merchant_id=merchant_id,
        branch_id=branch_id,
        service_place_id=service_place_id,
        variant_id=variant_id,
        scope=qualification.scope,
        evidence_id=evidence_id,
        reviewed_by_operator_id=operator.id,
    )
    session.add(row)
    session.flush()
    audit.record(
        session,
        operator,
        "merchant_price.bind_listing",
        "offer_listing",
        row.id,
        after={"source_id": source_id, "evidence_id": evidence_id},
    )
    return row


def set_listing_hold(
    session: Session, operator: Operator, listing_id: int, *, held: bool, reason: str
) -> None:
    _require_admin(operator)
    listing = session.get(OfferListing, listing_id)
    if listing is None or not reason.strip():
        raise PriceError("listing and reason required")
    _source(session, listing.source_id)
    session.refresh(listing)
    before = listing.held
    listing.held = held
    audit.record(
        session,
        operator,
        "merchant_price.listing_hold",
        "offer_listing",
        listing.id,
        before={"held": before},
        after={"held": held, "reason": reason},
    )


@dataclass(frozen=True)
class PriceFact:
    price_kobo: int
    minimum_packs: int
    availability: str
    fulfillment: str
    observed_at: datetime
    expires_at: datetime
    delivery_fee_kobo: int | None = None
    promotion_terms: str | None = None
    state: str = "held"
    supersedes_id: int | None = None


def record_observation(
    session: Session,
    *,
    listing_id: int,
    qualification_id: int,
    evidence_id: int,
    fact: PriceFact,
    now: datetime,
    operator: Operator,
) -> OfferObservation:
    _require_admin(operator)
    now = _aware(now)
    listing = session.get(OfferListing, listing_id)
    if listing is None:
        raise PriceError("unknown listing")
    qualification = _qualified(session, listing.source_id, qualification_id, now)
    session.refresh(listing)
    evidence = _evidence(session, listing.source_id, evidence_id, qualification, now)
    observed, expires = _aware(fact.observed_at), _aware(fact.expires_at)
    if (
        listing.qualification_id != qualification.id
        or listing.dataset_key != qualification.dataset_key
        or listing.scope != qualification.scope
        or listing.held
        or type(fact.price_kobo) is not int
        or not 0 <= fact.price_kobo < 2**63
        or type(fact.minimum_packs) is not int
        or fact.minimum_packs <= 0
        or fact.minimum_packs >= 2**31
        or (
            fact.delivery_fee_kobo is not None
            and (type(fact.delivery_fee_kobo) is not int or not 0 <= fact.delivery_fee_kobo < 2**63)
        )
        or fact.availability not in {"in_stock", "out_of_stock", "unknown"}
        or fact.state not in {"verified", "held", "rejected", "withdrawn"}
        or not fact.fulfillment.strip()
        or not observed <= evidence.retrieved_at <= now
        or observed < qualification.qualified_at
        or not observed < expires <= observed + timedelta(seconds=qualification.max_age_seconds)
    ):
        raise PriceError("invalid, out-of-scope or stale-bound observation")
    payload = {
        "qualification_id": qualification_id,
        "evidence_id": evidence_id,
        "price_kobo": fact.price_kobo,
        "minimum_packs": fact.minimum_packs,
        "availability": fact.availability,
        "fulfillment": fact.fulfillment,
        "observed_at": observed.isoformat(),
        "expires_at": expires.isoformat(),
        "delivery_fee_kobo": fact.delivery_fee_kobo,
        "promotion_terms": fact.promotion_terms,
        "state": fact.state,
        "supersedes_id": fact.supersedes_id,
    }
    fingerprint = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    existing = session.scalar(
        select(OfferObservation).where(
            OfferObservation.listing_id == listing_id,
            OfferObservation.fingerprint == fingerprint,
        )
    )
    if existing is not None:
        return existing
    if fact.supersedes_id is not None:
        previous = session.get(OfferObservation, fact.supersedes_id)
        if (
            previous is None
            or previous.listing_id != listing_id
            or observed < previous.observed_at
            or session.scalar(
                select(OfferObservation.id).where(OfferObservation.supersedes_id == previous.id)
            )
            is not None
        ):
            raise PriceError("invalid or already superseded observation")
    row = OfferObservation(
        **{**payload, "observed_at": observed, "expires_at": expires},
        listing_id=listing_id,
        fingerprint=fingerprint,
    )
    session.add(row)
    session.flush()
    audit.record(
        session,
        operator,
        "merchant_price.observe",
        "offer_observation",
        row.id,
        after={
            "listing_id": listing_id,
            "state": fact.state,
            "evidence_id": evidence_id,
            "supersedes_id": fact.supersedes_id,
        },
    )
    return row


def current_preview(session: Session, now: datetime, *, limit: int = 100) -> list[OfferObservation]:
    """Private operator preview; no public reader or collector is enabled by P1b."""
    now = _aware(now)
    replacement = aliased(OfferObservation)
    latest = (
        select(
            OfferObservation.id.label("observation_id"),
            func.rank()
            .over(
                partition_by=OfferObservation.listing_id,
                order_by=OfferObservation.observed_at.desc(),
            )
            .label("recency"),
            func.count()
            .over(partition_by=(OfferObservation.listing_id, OfferObservation.observed_at))
            .label("same_time"),
        )
        .where(
            OfferObservation.observed_at <= now,
            ~select(replacement.id)
            .where(replacement.supersedes_id == OfferObservation.id, replacement.observed_at <= now)
            .exists(),
        )
        .subquery()
    )
    newer_permission = aliased(SourcePermission)
    mapping_evidence = aliased(EvidenceDocument)
    branch_evidence = aliased(EvidenceDocument)
    query = (
        select(OfferObservation)
        .join(latest, latest.c.observation_id == OfferObservation.id)
        .join(OfferListing, OfferListing.id == OfferObservation.listing_id)
        .join(Merchant, Merchant.id == OfferListing.merchant_id)
        .join(ProductVariant, ProductVariant.id == OfferListing.variant_id)
        .outerjoin(MerchantBranch, MerchantBranch.id == OfferListing.branch_id)
        .join(
            PriceSourceQualification,
            PriceSourceQualification.id == OfferObservation.qualification_id,
        )
        .join(SourcePermission, SourcePermission.id == PriceSourceQualification.permission_id)
        .join(Source, Source.id == OfferListing.source_id)
        .join(EvidenceDocument, EvidenceDocument.id == OfferObservation.evidence_id)
        .join(mapping_evidence, mapping_evidence.id == OfferListing.evidence_id)
        .outerjoin(branch_evidence, branch_evidence.id == MerchantBranch.evidence_id)
        .where(
            latest.c.recency == 1,
            latest.c.same_time == 1,
            OfferObservation.state == "verified",
            OfferObservation.expires_at > now,
            ~OfferListing.held,
            Merchant.merged_into_id.is_(None),
            ProductVariant.merged_into_id.is_(None),
            MerchantBranch.merged_into_id.is_(None),
            Source.adapter == "merchant_price",
            SourcePermission.source_id == Source.id,
            SourcePermission.approved_at <= now,
            SourcePermission.may_collect,
            SourcePermission.may_republish_numbers,
            SourcePermission.review_due_at > now,
            SourcePermission.rights_basis.is_not(None),
            ~select(newer_permission.id)
            .where(
                newer_permission.source_id == Source.id,
                newer_permission.approved_at.is_not(None),
                newer_permission.version > SourcePermission.version,
            )
            .exists(),
            PriceSourceQualification.qualified_at <= now,
            PriceSourceQualification.expires_at > now,
            PriceSourceQualification.dataset_key == OfferListing.dataset_key,
            PriceSourceQualification.id == OfferListing.qualification_id,
            PriceSourceQualification.scope == OfferListing.scope,
            EvidenceDocument.source_id == Source.id,
            EvidenceDocument.status == "active",
            EvidenceDocument.retrieved_at <= now,
            or_(EvidenceDocument.retention_until.is_(None), EvidenceDocument.retention_until > now),
            or_(
                OfferListing.scope == "online",
                and_(
                    branch_evidence.status == "active",
                    branch_evidence.retrieved_at <= now,
                    or_(
                        branch_evidence.retention_until.is_(None),
                        branch_evidence.retention_until > now,
                    ),
                ),
            ),
            mapping_evidence.source_id == Source.id,
            mapping_evidence.status == "active",
            mapping_evidence.retrieved_at <= now,
            or_(mapping_evidence.retention_until.is_(None), mapping_evidence.retention_until > now),
        )
        .order_by(OfferObservation.observed_at.desc(), OfferObservation.id.desc())
        .limit(limit)
    )
    return list(session.scalars(query))


def review_duplicate(
    session: Session,
    operator: Operator,
    entity: str,
    duplicate_id: int,
    canonical_id: int | None,
    *,
    reason: str,
) -> None:
    """Reversibly suppress duplicate identities without rewriting historical observations."""
    _require_admin(operator)
    models: dict[str, type[Merchant] | type[MerchantBranch] | type[ProductVariant]] = {
        "merchant": Merchant,
        "branch": MerchantBranch,
        "variant": ProductVariant,
    }
    model = models.get(entity)
    if model is None or not reason.strip() or duplicate_id == canonical_id:
        raise PriceError("valid duplicate identity and review reason required")
    ids = [duplicate_id] if canonical_id is None else [duplicate_id, canonical_id]
    locked = session.scalars(
        select(model)
        .where(model.id.in_(ids))
        .order_by(model.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    identities = cast(list[Merchant | MerchantBranch | ProductVariant], list(locked))
    rows = {row.id: row for row in identities}
    duplicate = rows.get(duplicate_id)
    canonical = rows.get(canonical_id) if canonical_id is not None else None
    if duplicate is None or (canonical_id is not None and canonical is None):
        raise PriceError("unknown identity")
    if canonical is not None:
        if (
            canonical.merged_into_id is not None
            or session.scalar(select(model.id).where(model.merged_into_id == duplicate_id).limit(1))
            is not None
        ):
            raise PriceError("duplicate chains are not supported")
        if isinstance(duplicate, MerchantBranch) and isinstance(canonical, MerchantBranch):
            if (duplicate.merchant_id, duplicate.place_id) != (
                canonical.merchant_id,
                canonical.place_id,
            ):
                raise PriceError("branches must share merchant and place")
        if isinstance(duplicate, ProductVariant) and isinstance(canonical, ProductVariant):
            if (
                duplicate.product_key,
                duplicate.brand,
                duplicate.base_unit,
                duplicate.quantity,
                duplicate.pack_count,
            ) != (
                canonical.product_key,
                canonical.brand,
                canonical.base_unit,
                canonical.quantity,
                canonical.pack_count,
            ):
                raise PriceError("variants must have identical product, brand, quantity and unit")
            if duplicate.gtin and canonical.gtin and duplicate.gtin != canonical.gtin:
                raise PriceError("different GTINs cannot be merged")
    before = duplicate.merged_into_id
    duplicate.merged_into_id = canonical_id
    audit.record(
        session,
        operator,
        "merchant_price.review_duplicate",
        entity,
        duplicate_id,
        before={"merged_into_id": before},
        after={"merged_into_id": canonical_id, "reason": reason},
    )


def register_variant(
    session: Session,
    operator: Operator,
    *,
    key: str,
    product_key: str,
    name: str,
    quantity: Decimal,
    unit: str,
    pack_count: int,
    brand: str | None = None,
    gtin: str | None = None,
) -> ProductVariant:
    """Match only by reviewed stable key/GTIN and exact pack identity."""
    _require_admin(operator)
    if not all(value.strip() for value in (key, product_key, name)):
        raise PriceError("product keys and name required")
    total, base = normalize_quantity(quantity, unit, pack_count)
    gtin = canonical_gtin(gtin) if gtin is not None else None
    values = dict(
        key=key,
        product_key=product_key,
        name=name,
        quantity=total,
        base_unit=base,
        pack_count=pack_count,
        brand=brand,
        gtin=gtin,
    )
    row_id = session.scalar(
        insert(ProductVariant)
        .values(**values)
        .on_conflict_do_nothing()
        .returning(ProductVariant.id)
    )
    if row_id is not None:
        row = session.get(ProductVariant, row_id)
        assert row is not None
        audit.record(
            session,
            operator,
            "merchant_price.register_variant",
            "product_variant",
            row.id,
            after={"key": key, "gtin": gtin},
        )
        return row
    row = session.scalar(select(ProductVariant).where(ProductVariant.key == key))
    if (
        row is None
        or row.merged_into_id is not None
        or any(getattr(row, field) != value for field, value in values.items())
    ):
        raise PriceError("product key or GTIN conflicts with the existing variant")
    return row


def register_merchant(session: Session, operator: Operator, *, key: str, name: str) -> Merchant:
    _require_admin(operator)
    if not key.strip() or not name.strip():
        raise PriceError("merchant key and name required")
    row_id = session.scalar(
        insert(Merchant).values(key=key, name=name).on_conflict_do_nothing().returning(Merchant.id)
    )
    if row_id is not None:
        row = session.get(Merchant, row_id)
        assert row is not None
        audit.record(
            session,
            operator,
            "merchant_price.register_merchant",
            "merchant",
            row.id,
            after={"key": key},
        )
        return row
    row = session.scalar(select(Merchant).where(Merchant.key == key))
    if row is None or row.name != name or row.merged_into_id is not None:
        raise PriceError("merchant key conflicts with existing identity")
    return row


def _coordinates_in_place(
    session: Session, place_id: int, latitude: Decimal, longitude: Decimal
) -> bool:
    """Check the nearest available declared administrative boundary using PostGIS."""
    point = func.ST_SetSRID(func.ST_MakePoint(longitude, latitude), 4326)
    seen: set[int] = set()
    candidate_id: int | None = place_id
    while candidate_id is not None and candidate_id not in seen:
        seen.add(candidate_id)
        row = session.execute(
            select(Place.parent_id, func.ST_Covers(Place.geom, point)).where(
                Place.id == candidate_id
            )
        ).one_or_none()
        if row is None:
            return False
        parent_id, covers = row
        if covers is not None:
            return bool(covers)
        candidate_id = parent_id
    return False


def register_branch(
    session: Session,
    operator: Operator,
    *,
    source_id: int,
    qualification_id: int,
    evidence_id: int,
    merchant_id: int,
    key: str,
    name: str,
    place_id: int,
    now: datetime,
    latitude: Decimal | None = None,
    longitude: Decimal | None = None,
) -> MerchantBranch:
    """Register reviewed business location coordinates and a stable branch identity."""
    _require_admin(operator)
    now = _aware(now)
    qualification = _qualified(session, source_id, qualification_id, now)
    _evidence(session, source_id, evidence_id, qualification, now)
    merchant = session.get(Merchant, merchant_id)
    if (
        qualification.scope != "branch"
        or not key.strip()
        or not name.strip()
        or merchant is None
        or merchant.merged_into_id is not None
        or session.get(Place, place_id) is None
    ):
        raise PriceError("valid branch qualification, merchant, place and key required")
    if (latitude is None) != (longitude is None):
        raise PriceError("provide both coordinates or neither")
    if latitude is not None and longitude is not None:
        if (
            not latitude.is_finite()
            or not longitude.is_finite()
            or not -90 <= latitude <= 90
            or not -180 <= longitude <= 180
        ):
            raise PriceError("invalid public branch coordinates")
        latitude = latitude.quantize(Decimal("0.000001"))
        longitude = longitude.quantize(Decimal("0.000001"))
        if not _coordinates_in_place(session, place_id, latitude, longitude):
            raise PriceError("coordinates must be verified within a declared place boundary")
    values = dict(
        merchant_id=merchant_id,
        key=key,
        name=name,
        place_id=place_id,
        latitude=latitude,
        longitude=longitude,
        evidence_id=evidence_id,
    )
    row_id = session.scalar(
        insert(MerchantBranch)
        .values(**values)
        .on_conflict_do_nothing()
        .returning(MerchantBranch.id)
    )
    if row_id is not None:
        row = session.get(MerchantBranch, row_id)
        assert row is not None
        audit.record(
            session,
            operator,
            "merchant_price.register_branch",
            "merchant_branch",
            row.id,
            after={"merchant_id": merchant_id, "place_id": place_id, "evidence_id": evidence_id},
        )
        return row
    row = session.scalar(
        select(MerchantBranch).where(
            MerchantBranch.merchant_id == merchant_id,
            MerchantBranch.key == key,
        )
    )
    if (
        row is None
        or row.merged_into_id is not None
        or any(
            getattr(row, field) != value
            for field, value in values.items()
            if field != "evidence_id"
        )
    ):
        raise PriceError("branch key conflicts with the reviewed branch identity")
    return row
