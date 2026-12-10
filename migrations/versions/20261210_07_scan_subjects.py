"""Record the exact admitted image subject separately from the scanner image."""

import sqlalchemy as sa
from alembic import op

revision = "20261210_07"
down_revision = "20261210_06"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("security_scan_reports", sa.Column("subject_digest", sa.String(71), nullable=False, server_default=""))


def downgrade():
    op.drop_column("security_scan_reports", "subject_digest")
