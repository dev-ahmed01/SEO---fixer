"""Add tenant-scoped Search Console history to existing SaaS deployments.

Revision ID: 0002_gsc
Revises: 0001_saas
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_gsc"
down_revision = "0001_saas"
branch_labels = None
depends_on = None

def upgrade():
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    # The 0001 baseline uses create_all based on current metadata.
    # Avoid creating a duplicate table when upgrading a fresh database.
    if "search_metrics" in inspector.get_table_names():
        return
    op.create_table(
        "search_metrics",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36),
                  sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("site_id", sa.String(36),
                  sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("url", sa.String(2048), nullable=False),
        sa.Column("query", sa.String(180), nullable=False),
        sa.Column("search_type", sa.String(20), nullable=False),
        sa.Column("clicks", sa.Integer(), nullable=False),
        sa.Column("impressions", sa.Integer(), nullable=False),
        sa.Column("position", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("site_id", "date", "url", "query", "search_type",
                            name="uq_search_site_date_page_query_type"),
    )
    op.create_index("ix_search_org_site_date", "search_metrics",
                    ["organization_id", "site_id", "date"])

def downgrade():
    raise RuntimeError("Historical search data would be deleted; destructive downgrade disabled")
