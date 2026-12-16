"""learning quizzes and attempts

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "learning_quizzes",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("document_ids", _JSON, nullable=False),
        sa.Column("difficulty", sa.String(length=20), nullable=False),
        sa.Column("question_type", sa.String(length=30), nullable=False),
        sa.Column("questions", _JSON, nullable=False),
        sa.Column("provider", sa.String(length=60), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_learning_quizzes_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learning_quizzes")),
    )
    op.create_index(
        op.f("ix_learning_quizzes_user_id"), "learning_quizzes", ["user_id"], unique=False
    )
    op.create_table(
        "learning_quiz_attempts",
        sa.Column("quiz_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("answers", _JSON, nullable=False),
        sa.Column("correct", sa.Integer(), nullable=False),
        sa.Column("answered", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("by_topic", _JSON, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["quiz_id"], ["learning_quizzes.id"],
            name=op.f("fk_learning_quiz_attempts_quiz_id_learning_quizzes"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_learning_quiz_attempts_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learning_quiz_attempts")),
    )
    op.create_index(
        op.f("ix_learning_quiz_attempts_quiz_id"), "learning_quiz_attempts", ["quiz_id"]
    )
    op.create_index(
        op.f("ix_learning_quiz_attempts_user_id"), "learning_quiz_attempts", ["user_id"]
    )


def downgrade() -> None:
    op.drop_table("learning_quiz_attempts")
    op.drop_table("learning_quizzes")
