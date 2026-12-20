"""Conversational assistant (ADR 0028): conversations and their messages, text encrypted.

``assistant_message.tools`` keeps the names of the tools an answer used (never their results);
``outcome`` says whether the answer passed the number guard.

Revision ID: 20261220_0012
Revises: 20261220_0011
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "20261220_0012"
down_revision = "20261220_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_conversation",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_assistant_conversation_user_id", "assistant_conversation", ["user_id"])
    op.create_index("ix_assistant_conversation_updated_at", "assistant_conversation", ["updated_at"])
    op.create_table(
        "assistant_message",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("conversation_id", sa.Integer(),
                  sa.ForeignKey("assistant_conversation.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("tools", sa.JSON(), nullable=True),
        sa.Column("outcome", sa.String(16), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_assistant_message_role"),
        sa.CheckConstraint("outcome IN ('ok', 'fallback', 'error')", name="ck_assistant_message_outcome"),
    )
    op.create_index("ix_assistant_message_conversation_id", "assistant_message", ["conversation_id"])


def downgrade() -> None:
    op.drop_index("ix_assistant_message_conversation_id", table_name="assistant_message")
    op.drop_table("assistant_message")
    op.drop_index("ix_assistant_conversation_updated_at", table_name="assistant_conversation")
    op.drop_index("ix_assistant_conversation_user_id", table_name="assistant_conversation")
    op.drop_table("assistant_conversation")
