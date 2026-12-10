"""Durable business alerts with role-scoped evidence."""
from alembic import op
from app.db import Base
from app import models

revision='0014'
down_revision='0013'
branch_labels=None
depends_on=None


def upgrade():
    Base.metadata.tables['business_alerts'].create(op.get_bind(),checkfirst=True)


def downgrade():
    op.drop_table('business_alerts')
