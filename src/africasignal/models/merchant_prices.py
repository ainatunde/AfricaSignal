"""Private merchant-price foundations, with immutable observations and explicit source rights."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from africasignal.models.base import Base, CreatedMixin


class PriceSourceQualification(CreatedMixin, Base):
    __tablename__ = "price_source_qualification"
    __table_args__ = (
        UniqueConstraint("permission_id", "dataset_key"),
        CheckConstraint("scope IN ('branch', 'online')", name="scope_valid"),
        CheckConstraint("max_age_seconds > 0", name="positive_age"),
        CheckConstraint("expires_at > qualified_at", name="qualification_window"),
    )

    permission_id: Mapped[int] = mapped_column(ForeignKey("source_permission.id"))
    dataset_key: Mapped[str] = mapped_column(Text)
    endpoint_url: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(Text)
    rights_reference: Mapped[str] = mapped_column(Text)
    sample_reference: Mapped[str] = mapped_column(Text)
    max_age_seconds: Mapped[int] = mapped_column(Integer)
    qualified_by_operator_id: Mapped[int] = mapped_column(ForeignKey("operator.id"))
    qualified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Merchant(CreatedMixin, Base):
    __tablename__ = "merchant"

    key: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("merchant.id"))


class MerchantBranch(CreatedMixin, Base):
    __tablename__ = "merchant_branch"
    __table_args__ = (
        UniqueConstraint("merchant_id", "key"),
        UniqueConstraint("id", "merchant_id"),
        CheckConstraint(
            "(latitude IS NULL AND longitude IS NULL) OR "
            "(latitude IS NOT NULL AND longitude IS NOT NULL AND "
            "latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)",
            name="public_coordinates",
        ),
    )

    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchant.id"))
    key: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    place_id: Mapped[int] = mapped_column(ForeignKey("place.id"))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    evidence_id: Mapped[int] = mapped_column(ForeignKey("evidence_document.id"))
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_branch.id"))


class ProductVariant(CreatedMixin, Base):
    __tablename__ = "product_variant"
    __table_args__ = (
        CheckConstraint("base_unit IN ('g', 'ml', 'each')", name="unit_valid"),
        CheckConstraint(
            "quantity > 0 AND quantity <> 'NaN'::numeric AND pack_count > 0",
            name="quantity_positive",
        ),
    )

    key: Mapped[str] = mapped_column(Text, unique=True)
    product_key: Mapped[str] = mapped_column(Text, index=True)
    name: Mapped[str] = mapped_column(Text)
    brand: Mapped[str | None] = mapped_column(Text)
    gtin: Mapped[str | None] = mapped_column(Text, unique=True)
    base_unit: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    pack_count: Mapped[int] = mapped_column(Integer)
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("product_variant.id"))


class OfferListing(CreatedMixin, Base):
    """A reviewed exact external listing identity; historical rows retain their mapping."""

    __tablename__ = "offer_listing"
    __table_args__ = (
        UniqueConstraint("source_id", "dataset_key", "external_id"),
        ForeignKeyConstraint(
            ["branch_id", "merchant_id"], ["merchant_branch.id", "merchant_branch.merchant_id"]
        ),
        CheckConstraint(
            "(scope = 'branch' AND branch_id IS NOT NULL AND service_place_id IS NULL) OR "
            "(scope = 'online' AND branch_id IS NULL AND service_place_id IS NOT NULL)",
            name="location_scope",
        ),
    )

    source_id: Mapped[int] = mapped_column(ForeignKey("source.id"))
    dataset_key: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str] = mapped_column(Text)
    qualification_id: Mapped[int] = mapped_column(ForeignKey("price_source_qualification.id"))
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchant.id"))
    branch_id: Mapped[int | None] = mapped_column(BigInteger)
    service_place_id: Mapped[int | None] = mapped_column(ForeignKey("place.id"))
    variant_id: Mapped[int] = mapped_column(ForeignKey("product_variant.id"))
    scope: Mapped[str] = mapped_column(Text)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("evidence_document.id"))
    reviewed_by_operator_id: Mapped[int] = mapped_column(ForeignKey("operator.id"))
    held: Mapped[bool] = mapped_column(Boolean, server_default="false")


class OfferObservation(CreatedMixin, Base):
    __tablename__ = "offer_observation"
    __table_args__ = (
        UniqueConstraint("listing_id", "fingerprint"),
        UniqueConstraint("id", "listing_id"),
        ForeignKeyConstraint(
            ["supersedes_id", "listing_id"],
            ["offer_observation.id", "offer_observation.listing_id"],
        ),
        CheckConstraint("price_kobo >= 0 AND minimum_packs > 0", name="price_quantity_valid"),
        CheckConstraint("delivery_fee_kobo IS NULL OR delivery_fee_kobo >= 0", name="fee_valid"),
        CheckConstraint("expires_at > observed_at", name="observation_window"),
        CheckConstraint(
            "availability IN ('in_stock', 'out_of_stock', 'unknown')", name="availability_valid"
        ),
        CheckConstraint(
            "state IN ('verified', 'held', 'rejected', 'withdrawn')", name="state_valid"
        ),
        Index("ix_offer_observation_listing_time", "listing_id", "observed_at"),
    )

    listing_id: Mapped[int] = mapped_column(ForeignKey("offer_listing.id"))
    qualification_id: Mapped[int] = mapped_column(ForeignKey("price_source_qualification.id"))
    evidence_id: Mapped[int] = mapped_column(ForeignKey("evidence_document.id"))
    fingerprint: Mapped[str] = mapped_column(Text)
    price_kobo: Mapped[int] = mapped_column(BigInteger)
    delivery_fee_kobo: Mapped[int | None] = mapped_column(BigInteger)
    minimum_packs: Mapped[int] = mapped_column(Integer)
    availability: Mapped[str] = mapped_column(Text)
    fulfillment: Mapped[str] = mapped_column(Text)
    promotion_terms: Mapped[str | None] = mapped_column(Text)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(Text)
    supersedes_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
