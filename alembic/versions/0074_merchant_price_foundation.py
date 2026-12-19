"""merchant price foundation

Revision ID: 0074
Revises: 0073
Create Date: 2026-12-19 15:59:10.482714
"""

import sqlalchemy as sa

from alembic import op

revision = "0074"
down_revision = "0073"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE source_adapter ADD VALUE IF NOT EXISTS 'merchant_price'")
    op.create_check_constraint(
        op.f("ck_source_merchant_price_disabled"),
        "source",
        "adapter::text <> 'merchant_price' OR NOT active",
    )
    op.create_table(
        "merchant",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("merged_into_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.ForeignKeyConstraint(
            ["merged_into_id"], ["merchant.id"], name=op.f("fk_merchant_merged_into_id_merchant")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_merchant")),
        sa.UniqueConstraint("key", name=op.f("uq_merchant_key")),
    )
    op.create_table(
        "product_variant",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("product_key", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("brand", sa.Text(), nullable=True),
        sa.Column("gtin", sa.Text(), nullable=True),
        sa.Column("base_unit", sa.Text(), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=18, scale=6), nullable=False),
        sa.Column("pack_count", sa.Integer(), nullable=False),
        sa.Column("merged_into_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.CheckConstraint(
            "base_unit IN ('g', 'ml', 'each')", name=op.f("ck_product_variant_unit_valid")
        ),
        sa.CheckConstraint(
            "quantity > 0 AND quantity <> 'NaN'::numeric AND pack_count > 0",
            name=op.f("ck_product_variant_quantity_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["merged_into_id"],
            ["product_variant.id"],
            name=op.f("fk_product_variant_merged_into_id_product_variant"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_variant")),
        sa.UniqueConstraint("gtin", name=op.f("uq_product_variant_gtin")),
        sa.UniqueConstraint("key", name=op.f("uq_product_variant_key")),
    )
    op.create_index(
        op.f("ix_product_variant_product_key"), "product_variant", ["product_key"], unique=False
    )
    op.create_table(
        "merchant_branch",
        sa.Column("merchant_id", sa.BigInteger(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("place_id", sa.BigInteger(), nullable=False),
        sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("evidence_id", sa.BigInteger(), nullable=False),
        sa.Column("merged_into_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.CheckConstraint(
            "(latitude IS NULL AND longitude IS NULL) OR "
            "(latitude IS NOT NULL AND longitude IS NOT NULL AND "
            "latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)",
            name=op.f("ck_merchant_branch_public_coordinates"),
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["evidence_document.id"],
            name=op.f("fk_merchant_branch_evidence_id_evidence_document"),
        ),
        sa.ForeignKeyConstraint(
            ["merchant_id"], ["merchant.id"], name=op.f("fk_merchant_branch_merchant_id_merchant")
        ),
        sa.ForeignKeyConstraint(
            ["merged_into_id"],
            ["merchant_branch.id"],
            name=op.f("fk_merchant_branch_merged_into_id_merchant_branch"),
        ),
        sa.ForeignKeyConstraint(
            ["place_id"], ["place.id"], name=op.f("fk_merchant_branch_place_id_place")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_merchant_branch")),
        sa.UniqueConstraint("id", "merchant_id", name=op.f("uq_merchant_branch_id")),
        sa.UniqueConstraint("merchant_id", "key", name=op.f("uq_merchant_branch_merchant_id")),
    )
    op.create_table(
        "price_source_qualification",
        sa.Column("permission_id", sa.BigInteger(), nullable=False),
        sa.Column("dataset_key", sa.Text(), nullable=False),
        sa.Column("endpoint_url", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("rights_reference", sa.Text(), nullable=False),
        sa.Column("sample_reference", sa.Text(), nullable=False),
        sa.Column("max_age_seconds", sa.Integer(), nullable=False),
        sa.Column("qualified_by_operator_id", sa.BigInteger(), nullable=False),
        sa.Column("qualified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.CheckConstraint(
            "scope IN ('branch', 'online')", name=op.f("ck_price_source_qualification_scope_valid")
        ),
        sa.CheckConstraint(
            "expires_at > qualified_at",
            name=op.f("ck_price_source_qualification_qualification_window"),
        ),
        sa.CheckConstraint(
            "max_age_seconds > 0", name=op.f("ck_price_source_qualification_positive_age")
        ),
        sa.ForeignKeyConstraint(
            ["permission_id"],
            ["source_permission.id"],
            name=op.f("fk_price_source_qualification_permission_id_source_permission"),
        ),
        sa.ForeignKeyConstraint(
            ["qualified_by_operator_id"],
            ["operator.id"],
            name=op.f("fk_price_source_qualification_qualified_by_operator_id_operator"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_price_source_qualification")),
        sa.UniqueConstraint(
            "permission_id", "dataset_key", name=op.f("uq_price_source_qualification_permission_id")
        ),
    )
    op.create_table(
        "offer_listing",
        sa.Column("source_id", sa.BigInteger(), nullable=False),
        sa.Column("dataset_key", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column("qualification_id", sa.BigInteger(), nullable=False),
        sa.Column("merchant_id", sa.BigInteger(), nullable=False),
        sa.Column("branch_id", sa.BigInteger(), nullable=True),
        sa.Column("service_place_id", sa.BigInteger(), nullable=True),
        sa.Column("variant_id", sa.BigInteger(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("evidence_id", sa.BigInteger(), nullable=False),
        sa.Column("reviewed_by_operator_id", sa.BigInteger(), nullable=False),
        sa.Column("held", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.CheckConstraint(
            "(scope = 'branch' AND branch_id IS NOT NULL AND service_place_id IS NULL) OR "
            "(scope = 'online' AND branch_id IS NULL AND service_place_id IS NOT NULL)",
            name=op.f("ck_offer_listing_location_scope"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id", "merchant_id"],
            ["merchant_branch.id", "merchant_branch.merchant_id"],
            name=op.f("fk_offer_listing_branch_id_merchant_branch"),
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["evidence_document.id"],
            name=op.f("fk_offer_listing_evidence_id_evidence_document"),
        ),
        sa.ForeignKeyConstraint(
            ["merchant_id"], ["merchant.id"], name=op.f("fk_offer_listing_merchant_id_merchant")
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by_operator_id"],
            ["operator.id"],
            name=op.f("fk_offer_listing_reviewed_by_operator_id_operator"),
        ),
        sa.ForeignKeyConstraint(
            ["service_place_id"], ["place.id"], name=op.f("fk_offer_listing_service_place_id_place")
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["source.id"], name=op.f("fk_offer_listing_source_id_source")
        ),
        sa.ForeignKeyConstraint(
            ["variant_id"],
            ["product_variant.id"],
            name=op.f("fk_offer_listing_variant_id_product_variant"),
        ),
        sa.ForeignKeyConstraint(
            ["qualification_id"],
            ["price_source_qualification.id"],
            name=op.f("fk_offer_listing_qualification_id_price_source_qualification"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_offer_listing")),
        sa.UniqueConstraint(
            "source_id", "dataset_key", "external_id", name=op.f("uq_offer_listing_source_id")
        ),
    )
    op.create_table(
        "offer_observation",
        sa.Column("listing_id", sa.BigInteger(), nullable=False),
        sa.Column("qualification_id", sa.BigInteger(), nullable=False),
        sa.Column("evidence_id", sa.BigInteger(), nullable=False),
        sa.Column("fingerprint", sa.Text(), nullable=False),
        sa.Column("price_kobo", sa.BigInteger(), nullable=False),
        sa.Column("delivery_fee_kobo", sa.BigInteger(), nullable=True),
        sa.Column("minimum_packs", sa.Integer(), nullable=False),
        sa.Column("availability", sa.Text(), nullable=False),
        sa.Column("fulfillment", sa.Text(), nullable=False),
        sa.Column("promotion_terms", sa.Text(), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("supersedes_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.CheckConstraint(
            "availability IN ('in_stock', 'out_of_stock', 'unknown')",
            name=op.f("ck_offer_observation_availability_valid"),
        ),
        sa.CheckConstraint(
            "state IN ('verified', 'held', 'rejected', 'withdrawn')",
            name=op.f("ck_offer_observation_state_valid"),
        ),
        sa.CheckConstraint(
            "delivery_fee_kobo IS NULL OR delivery_fee_kobo >= 0",
            name=op.f("ck_offer_observation_fee_valid"),
        ),
        sa.CheckConstraint(
            "expires_at > observed_at", name=op.f("ck_offer_observation_observation_window")
        ),
        sa.CheckConstraint(
            "price_kobo >= 0 AND minimum_packs > 0",
            name=op.f("ck_offer_observation_price_quantity_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["evidence_document.id"],
            name=op.f("fk_offer_observation_evidence_id_evidence_document"),
        ),
        sa.ForeignKeyConstraint(
            ["listing_id"],
            ["offer_listing.id"],
            name=op.f("fk_offer_observation_listing_id_offer_listing"),
        ),
        sa.ForeignKeyConstraint(
            ["qualification_id"],
            ["price_source_qualification.id"],
            name=op.f("fk_offer_observation_qualification_id_price_source_qualification"),
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_id", "listing_id"],
            ["offer_observation.id", "offer_observation.listing_id"],
            name=op.f("fk_offer_observation_supersedes_id_offer_observation"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_offer_observation")),
        sa.UniqueConstraint("id", "listing_id", name=op.f("uq_offer_observation_id")),
        sa.UniqueConstraint(
            "listing_id", "fingerprint", name=op.f("uq_offer_observation_listing_id")
        ),
        sa.UniqueConstraint("supersedes_id", name=op.f("uq_offer_observation_supersedes_id")),
    )
    op.create_index(
        "ix_offer_observation_listing_time",
        "offer_observation",
        ["listing_id", "observed_at"],
        unique=False,
    )


def downgrade() -> None:
    # Refuse destructive rollback after merchant catalogue or source data is onboarded.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM source WHERE adapter::text = 'merchant_price')
                OR EXISTS (SELECT 1 FROM merchant) OR EXISTS (SELECT 1 FROM product_variant) THEN
                RAISE EXCEPTION 'Review merchant price data before downgrade';
            END IF;
        END $$;
    """)
    for table in (
        "offer_observation",
        "offer_listing",
        "price_source_qualification",
        "merchant_branch",
        "product_variant",
        "merchant",
    ):
        op.drop_table(table)
    op.drop_constraint(op.f("ck_source_merchant_price_disabled"), "source", type_="check")
    op.execute("ALTER TYPE source_adapter RENAME TO source_adapter_with_merchant")
    op.execute(
        "CREATE TYPE source_adapter AS ENUM ('nbs','nerc','price_announcement','rss','gdelt')"
    )
    op.execute(
        "ALTER TABLE source ALTER COLUMN adapter TYPE source_adapter "
        "USING adapter::text::source_adapter"
    )
    op.execute("DROP TYPE source_adapter_with_merchant")
