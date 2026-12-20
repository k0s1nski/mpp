"""Assistant actions (ADR 0028, phase 2): changes proposed by the assistant, run only once confirmed.

Revision ID: 20261220_0013
Revises: 20261220_0012
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "20261220_0013"
down_revision = "20261220_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_action",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", sa.Integer(),
                  sa.ForeignKey("assistant_conversation.id", ondelete="CASCADE"), nullable=False),
        sa.Column("message_id", sa.Integer(), sa.ForeignKey("assistant_message.id", ondelete="CASCADE"), nullable=True),
        sa.Column("tool", sa.String(40), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="proposed"),
        sa.Column("result", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('proposed', 'confirmed', 'cancelled', 'failed')", name="ck_assistant_action_status"),
    )
    for column in ("user_id", "conversation_id", "message_id"):
        op.create_index(f"ix_assistant_action_{column}", "assistant_action", [column])


def downgrade() -> None:
    for column in ("message_id", "conversation_id", "user_id"):
        op.drop_index(f"ix_assistant_action_{column}", table_name="assistant_action")
    op.drop_table("assistant_action")
