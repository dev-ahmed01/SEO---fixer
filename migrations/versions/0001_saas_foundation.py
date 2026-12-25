"""Initial SaaS schema for a NEW database.

Revision ID: 0001_saas
Revises:
"""
from alembic import op
from seo_fixer_service.db import Base
from seo_fixer_service import models  # noqa: F401
revision = "0001_saas"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    Base.metadata.create_all(bind=op.get_bind())

def downgrade():
    raise RuntimeError("Destructive SaaS baseline downgrade is intentionally disabled")
