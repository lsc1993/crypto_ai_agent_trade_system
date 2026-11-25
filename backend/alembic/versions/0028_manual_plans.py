# 建立 T13 本地手动计划 schema：不可变计划/检查版本、采纳、单池占用、执行反馈和
# 占用处理记录。本迁移只新增前向表、约束、部分唯一索引和不可变触发器；
# 不迁移业务库、不写入用户财务资料、不扩展订单/账户/交易权限。
# 计划、版本、检查、采纳、反馈和占用处理均不可改写；占用只允许 active/unresolved
# 向 resolved_to_declaration/released_unexecuted 单向推进。回退会删除本地审核历史，
# 因此明确拒绝。
"""Immutable manual plans, adoptions, pool commitments and execution feedback."""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0028_manual_plans"
down_revision: str | None = "0027_agent_segments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COMMITMENT_STATES = (
    "'active','unresolved','resolved_to_declaration','released_unexecuted',"
    "'resolved_after_execution'"
)
_RESOLUTION_KINDS = "'unexecuted_no_orders','carried_by_declared_exposure','closed_after_execution'"
_CHECK_STATUSES = "'pass','fail','unknown'"


def upgrade() -> None:
    op.create_table(
        "manual_plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "pool_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("planning_pools.id", name="fk_manual_plans_pool"),
            nullable=False,
        ),
        sa.Column("pool_generation", sa.Integer(), nullable=False),
        sa.Column("venue", sa.String(32), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("settlement", sa.String(16), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("strategy_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("strategy_sha256", sa.String(64), nullable=False),
        sa.Column("material_hash", sa.String(64), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("pool_generation >= 0", name="ck_manual_plan_generation"),
        sa.CheckConstraint(
            "char_length(strategy_sha256) = 64",
            name="ck_manual_plan_strategy_sha",
        ),
        sa.CheckConstraint(
            "char_length(material_hash) = 64",
            name="ck_manual_plan_material_sha",
        ),
    )
    op.create_index(
        "ix_manual_plans_workspace_created",
        "manual_plans",
        ["workspace_id", "created_at"],
    )
    op.create_index("ix_manual_plans_pool", "manual_plans", ["pool_id", "created_at"])

    op.create_table(
        "manual_plan_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("manual_plans.id", name="fk_manual_plan_versions_plan"),
            nullable=False,
        ),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("document", postgresql.JSONB(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version >= 1", name="ck_manual_plan_version_number"),
        sa.CheckConstraint("char_length(sha256) = 64", name="ck_manual_plan_version_sha"),
        sa.CheckConstraint("jsonb_typeof(document) = 'object'", name="ck_manual_plan_version_doc"),
        sa.UniqueConstraint("plan_id", "version", name="uq_manual_plan_versions_plan_version"),
        sa.UniqueConstraint("plan_id", "sha256", name="uq_manual_plan_versions_plan_sha"),
    )
    op.create_index(
        "ix_manual_plan_versions_workspace_created",
        "manual_plan_versions",
        ["workspace_id", "created_at"],
    )

    op.create_table(
        "manual_plan_checks",
        sa.Column(
            "plan_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("manual_plan_versions.id", name="fk_manual_plan_checks_version"),
            primary_key=True,
        ),
        sa.Column("name", sa.String(64), primary_key=True),
        sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("basis", sa.String(32), nullable=False),
        sa.Column("source", sa.String(120), nullable=False),
        sa.Column("time", sa.DateTime(timezone=True)),
        sa.Column("material_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("reason_code", sa.String(64)),
        sa.CheckConstraint(f"status IN ({_CHECK_STATUSES})", name="ck_manual_plan_check_status"),
        sa.CheckConstraint(
            "basis IN ('deterministic_calculation','public_source','user_declared')",
            name="ck_manual_plan_check_basis",
        ),
        sa.CheckConstraint(
            "char_length(material_hash) = 64",
            name="ck_manual_plan_check_material_sha",
        ),
        sa.CheckConstraint(
            "reason_code IS NULL OR reason_code ~ '^[a-z][a-z0-9_]{0,63}$'",
            name="ck_manual_plan_check_reason",
        ),
    )

    op.create_table(
        "manual_plan_adoptions",
        sa.Column(
            "plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("manual_plans.id", name="fk_manual_plan_adoptions_plan"),
            primary_key=True,
        ),
        sa.Column(
            "plan_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("manual_plan_versions.id", name="fk_manual_plan_adoptions_version"),
            nullable=False,
        ),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "pool_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("planning_pools.id", name="fk_manual_plan_adoptions_pool"),
            nullable=False,
        ),
        sa.Column("pool_generation", sa.Integer(), nullable=False),
        sa.Column(
            "interaction_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_interactions.id", name="fk_manual_plan_adoptions_interaction"),
            nullable=False,
        ),
        sa.Column(
            "run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_runs.id", name="fk_manual_plan_adoptions_run"),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("material_hash", sa.String(64), nullable=False),
        sa.Column("adopted_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_manual_plan_adoption_revision"),
        sa.CheckConstraint("pool_generation >= 0", name="ck_manual_plan_adoption_generation"),
        sa.CheckConstraint(
            "char_length(material_hash) = 64",
            name="ck_manual_plan_adoption_material_sha",
        ),
        sa.UniqueConstraint("interaction_id", name="uq_manual_plan_adoptions_interaction"),
    )

    # 先建立 commitments 而不声明 resolution FK，避免与 resolutions 的循环外键；
    # 随后在 resolutions 建表后追加约束。
    op.create_table(
        "manual_plan_commitments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "pool_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("planning_pools.id", name="fk_manual_plan_commitments_pool"),
            nullable=False,
        ),
        sa.Column(
            "plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("manual_plans.id", name="fk_manual_plan_commitments_plan"),
            nullable=False,
        ),
        sa.Column(
            "plan_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("manual_plan_versions.id", name="fk_manual_plan_commitments_version"),
            nullable=False,
        ),
        sa.Column("pool_generation", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("basis", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("resolution_id", postgresql.UUID(as_uuid=True)),
        sa.Column("resolution_kind", sa.String(32)),
        sa.Column("risk_hold", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("risk_hold_feedback_id", postgresql.UUID(as_uuid=True)),
        sa.Column("risk_hold_feedback_sequence", sa.Integer()),
        sa.Column(
            "last_resolution_sequence",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.CheckConstraint(
            f"state IN ({_COMMITMENT_STATES})", name="ck_manual_plan_commitment_state"
        ),
        sa.CheckConstraint(
            "basis ~ '^[a-z][a-z0-9_]{0,63}$'",
            name="ck_manual_plan_commitment_basis",
        ),
        sa.CheckConstraint("pool_generation >= 0", name="ck_manual_plan_commitment_generation"),
        sa.CheckConstraint(
            "(risk_hold = false AND risk_hold_feedback_id IS NULL "
            "AND risk_hold_feedback_sequence IS NULL) OR "
            "(risk_hold = true AND risk_hold_feedback_id IS NOT NULL "
            "AND risk_hold_feedback_sequence IS NOT NULL "
            "AND risk_hold_feedback_sequence >= 1)",
            name="ck_manual_plan_commitment_risk_hold",
        ),
        sa.CheckConstraint(
            "(state IN ('active','unresolved') AND resolved_at IS NULL "
            "AND resolution_id IS NULL AND resolution_kind IS NULL) OR "
            "(state = 'released_unexecuted' AND resolved_at IS NOT NULL "
            "AND resolution_id IS NOT NULL AND resolution_kind IS NOT NULL "
            "AND resolution_kind = 'unexecuted_no_orders') OR "
            "(state = 'resolved_to_declaration' AND resolved_at IS NOT NULL "
            "AND resolution_id IS NOT NULL AND resolution_kind IS NOT NULL "
            "AND resolution_kind = 'carried_by_declared_exposure') OR "
            "(state = 'resolved_after_execution' AND resolved_at IS NOT NULL "
            "AND resolution_id IS NOT NULL AND resolution_kind IS NOT NULL "
            "AND resolution_kind = 'closed_after_execution')",
            name="ck_manual_plan_commitment_shape",
        ),
        sa.UniqueConstraint("plan_id", name="uq_manual_plan_commitments_plan"),
    )
    op.create_index(
        "ux_manual_plan_commitments_occupied",
        "manual_plan_commitments",
        ["pool_id"],
        unique=True,
        postgresql_where=sa.text("state IN ('active','unresolved')"),
    )

    op.create_table(
        "manual_plan_commitment_resolutions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "pool_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("planning_pools.id", name="fk_manual_plan_resolutions_pool"),
            nullable=False,
        ),
        sa.Column(
            "commitment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "manual_plan_commitments.id",
                name="fk_manual_plan_resolutions_commitment",
            ),
            nullable=False,
        ),
        sa.Column(
            "plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("manual_plans.id", name="fk_manual_plan_resolutions_plan"),
            nullable=False,
        ),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_sha256", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("user_statement", sa.String(2000), nullable=False),
        sa.Column("pool_generation", sa.Integer(), nullable=False),
        sa.Column("new_profile_version_id", postgresql.UUID(as_uuid=True)),
        sa.Column("new_profile_sha256", sa.String(64)),
        sa.Column("execution_feedback_id", postgresql.UUID(as_uuid=True)),
        sa.Column("clarified_feedback_id", postgresql.UUID(as_uuid=True)),
        sa.Column(
            "declared_clarified_feedback_ids",
            postgresql.ARRAY(postgresql.UUID(as_uuid=True)),
            nullable=False,
            server_default=sa.text("'{}'::uuid[]"),
        ),
        sa.Column(
            "declared_corrected_feedback_ids",
            postgresql.ARRAY(postgresql.UUID(as_uuid=True)),
            nullable=False,
            server_default=sa.text("'{}'::uuid[]"),
        ),
        sa.Column(
            "declared_settled_feedback_ids",
            postgresql.ARRAY(postgresql.UUID(as_uuid=True)),
            nullable=False,
            server_default=sa.text("'{}'::uuid[]"),
        ),
        sa.Column(
            "remaining_risk",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"kind IN ({_RESOLUTION_KINDS})", name="ck_manual_plan_resolution_kind"),
        sa.CheckConstraint("pool_generation >= 0", name="ck_manual_plan_resolution_generation"),
        sa.CheckConstraint(
            "char_length(request_sha256) = 64",
            name="ck_manual_plan_resolution_request_sha",
        ),
        sa.CheckConstraint(
            "new_profile_sha256 IS NULL OR char_length(new_profile_sha256) = 64",
            name="ck_manual_plan_resolution_profile_sha",
        ),
        sa.CheckConstraint(
            "(kind = 'unexecuted_no_orders' AND new_profile_version_id IS NULL "
            "AND execution_feedback_id IS NULL AND clarified_feedback_id IS NULL) OR "
            "(kind = 'carried_by_declared_exposure' AND new_profile_version_id IS NOT NULL "
            "AND execution_feedback_id IS NULL) OR "
            "(kind = 'closed_after_execution' AND new_profile_version_id IS NULL "
            "AND execution_feedback_id IS NOT NULL)",
            name="ck_manual_plan_resolution_shape",
        ),
        sa.UniqueConstraint(
            "workspace_id",
            "request_id",
            name="uq_manual_plan_resolution_request",
        ),
        sa.UniqueConstraint(
            "plan_id",
            "sequence",
            name="uq_manual_plan_resolutions_sequence",
        ),
        sa.CheckConstraint("sequence >= 1", name="ck_manual_plan_resolution_sequence"),
    )
    op.create_index(
        "ix_manual_plan_resolutions_plan_created",
        "manual_plan_commitment_resolutions",
        ["workspace_id", "plan_id", "created_at"],
    )
    op.create_foreign_key(
        "fk_manual_plan_commitment_resolution",
        "manual_plan_commitments",
        "manual_plan_commitment_resolutions",
        ["resolution_id"],
        ["id"],
    )

    op.create_table(
        "manual_plan_feedback",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("manual_plans.id", name="fk_manual_plan_feedback_plan"),
            nullable=False,
        ),
        sa.Column(
            "plan_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("manual_plan_versions.id", name="fk_manual_plan_feedback_version"),
            nullable=False,
        ),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_sha256", sa.String(64), nullable=False),
        sa.Column("expected_pool_generation", sa.Integer(), nullable=False),
        sa.Column("document", postgresql.JSONB(), nullable=False),
        sa.Column("executed", sa.Boolean()),
        sa.Column("net_profit", sa.String(80)),
        sa.Column("partial_fill", sa.Boolean(), nullable=False),
        sa.Column("remaining_risk_retained", sa.Boolean(), nullable=False),
        sa.Column("pool_generation", sa.Integer(), nullable=False),
        sa.Column("source_type", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "expected_pool_generation >= 0",
            name="ck_manual_plan_feedback_generation",
        ),
        sa.CheckConstraint(
            "char_length(request_sha256) = 64",
            name="ck_manual_plan_feedback_request_sha",
        ),
        sa.CheckConstraint(
            "source_type = 'user_reported'",
            name="ck_manual_plan_feedback_source",
        ),
        sa.UniqueConstraint(
            "workspace_id",
            "request_id",
            name="uq_manual_plan_feedback_request",
        ),
        sa.UniqueConstraint(
            "id",
            "plan_id",
            "workspace_id",
            name="uq_manual_plan_feedback_link",
        ),
        sa.UniqueConstraint(
            "id",
            "plan_id",
            "workspace_id",
            "sequence",
            name="uq_manual_plan_feedback_sequence_link",
        ),
        sa.UniqueConstraint(
            "id",
            "plan_id",
            "workspace_id",
            "remaining_risk_retained",
            name="uq_manual_plan_feedback_risk_link",
        ),
        sa.UniqueConstraint(
            "plan_id",
            "sequence",
            name="uq_manual_plan_feedback_sequence",
        ),
        sa.CheckConstraint("sequence >= 1", name="ck_manual_plan_feedback_sequence"),
    )
    op.create_index(
        "ix_manual_plan_feedback_plan_created",
        "manual_plan_feedback",
        ["workspace_id", "plan_id", "created_at"],
    )
    op.create_table(
        "manual_plan_risk_feedback",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("manual_plans.id", name="fk_manual_plan_risk_feedback_plan"),
            nullable=False,
        ),
        sa.Column(
            "feedback_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("manual_plan_feedback.id", name="fk_manual_plan_risk_feedback_feedback"),
            nullable=False,
        ),
        sa.Column("feedback_sequence", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("resolution_id", postgresql.UUID(as_uuid=True)),
        sa.UniqueConstraint("plan_id", "feedback_id", name="uq_manual_plan_risk_feedback"),
        sa.CheckConstraint("feedback_sequence >= 1", name="ck_manual_plan_risk_feedback_sequence"),
        sa.CheckConstraint(
            "(resolved_at IS NULL AND resolution_id IS NULL) OR "
            "(resolved_at IS NOT NULL AND resolution_id IS NOT NULL)",
            name="ck_manual_plan_risk_feedback_shape",
        ),
    )
    op.create_index(
        "ix_manual_plan_risk_feedback_open",
        "manual_plan_risk_feedback",
        ["plan_id", "resolved_at"],
    )
    op.create_table(
        "manual_plan_resolution_clarifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("resolution_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("feedback_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("relation_kind", sa.String(16), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "relation_kind IN ('clarified', 'corrected')",
            name="ck_manual_plan_resolution_clarification_kind",
        ),
        sa.UniqueConstraint(
            "resolution_id",
            "feedback_id",
            name="uq_manual_plan_resolution_clarification",
        ),
    )
    op.create_index(
        "ix_manual_plan_resolution_clarification_feedback",
        "manual_plan_resolution_clarifications",
        ["workspace_id", "feedback_id"],
    )
    op.create_foreign_key(
        "fk_manual_plan_commitments_risk_feedback",
        "manual_plan_commitments",
        "manual_plan_feedback",
        ["risk_hold_feedback_id", "plan_id", "workspace_id"],
        ["id", "plan_id", "workspace_id"],
        deferrable=True,
        initially="DEFERRED",
    )
    op.create_foreign_key(
        "fk_manual_plan_resolutions_feedback",
        "manual_plan_commitment_resolutions",
        "manual_plan_feedback",
        ["execution_feedback_id", "plan_id", "workspace_id"],
        ["id", "plan_id", "workspace_id"],
    )
    op.create_foreign_key(
        "fk_manual_plan_resolutions_clarified_feedback",
        "manual_plan_commitment_resolutions",
        "manual_plan_feedback",
        ["clarified_feedback_id", "plan_id", "workspace_id"],
        ["id", "plan_id", "workspace_id"],
    )
    # 风险事实必须绑定同工作台、同计划的真实反馈、真实序号和正式处理记录；
    # 单纯 UUID 允许伪造/借用其他处理的结算。
    op.create_unique_constraint(
        "uq_manual_plan_resolutions_workspace_link",
        "manual_plan_commitment_resolutions",
        ["id", "plan_id", "workspace_id"],
    )
    op.create_foreign_key(
        "fk_manual_plan_risk_feedback_fact",
        "manual_plan_risk_feedback",
        "manual_plan_feedback",
        ["feedback_id", "plan_id", "workspace_id", "feedback_sequence"],
        ["id", "plan_id", "workspace_id", "sequence"],
    )
    op.create_foreign_key(
        "fk_manual_plan_risk_feedback_resolution",
        "manual_plan_risk_feedback",
        "manual_plan_commitment_resolutions",
        ["resolution_id", "plan_id", "workspace_id"],
        ["id", "plan_id", "workspace_id"],
    )
    op.create_foreign_key(
        "fk_manual_plan_resolution_clarification_resolution",
        "manual_plan_resolution_clarifications",
        "manual_plan_commitment_resolutions",
        ["resolution_id", "plan_id", "workspace_id"],
        ["id", "plan_id", "workspace_id"],
    )
    op.create_foreign_key(
        "fk_manual_plan_resolution_clarification_feedback",
        "manual_plan_resolution_clarifications",
        "manual_plan_feedback",
        ["feedback_id", "plan_id", "workspace_id"],
        ["id", "plan_id", "workspace_id"],
    )
    # 风险事实身份不可变；结算只能从未结算变为已结算，不能回退或改挂其他处理。
    op.execute(
        """
        CREATE FUNCTION validate_manual_plan_risk_feedback_update()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            resolution_created_at timestamp with time zone;
            resolution_generation integer;
            feedback_generation integer;
            resolution_kind varchar(32);
            execution_feedback_id uuid;
            settled_feedback_ids uuid[];
            clarified_feedback_ids uuid[];
            corrected_feedback_ids uuid[];
            execution_feedback_sequence integer;
            execution_document jsonb;
            risk_document jsonb;
            same_identity_count integer;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'manual plan risk feedback is immutable';
            END IF;
            IF current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'unsupported transaction isolation level';
            END IF;
            PERFORM pg_advisory_xact_lock(
                hashtextextended(NEW.plan_id::text, 0)
            );
            IF TG_OP = 'INSERT' THEN
                IF NEW.resolution_id IS NOT NULL THEN
                    EXECUTE format(
                        'SELECT r.created_at, r.pool_generation, f.pool_generation, '

                        'r.kind, r.execution_feedback_id, '

                        'r.declared_settled_feedback_ids, '

                        'r.declared_clarified_feedback_ids, '

                        'r.declared_corrected_feedback_ids, ef.document, f.document '

                        'FROM %I.manual_plan_commitment_resolutions r '

                        'LEFT JOIN %I.manual_plan_feedback ef '

                        'ON ef.id = r.execution_feedback_id '

                        'JOIN %I.manual_plan_feedback f ON f.id = $2 '

                        'WHERE r.id = $1',

                        TG_TABLE_SCHEMA, TG_TABLE_SCHEMA, TG_TABLE_SCHEMA

                        ) INTO resolution_created_at, resolution_generation,

                               feedback_generation, resolution_kind,

                               execution_feedback_id, settled_feedback_ids,

                               clarified_feedback_ids, corrected_feedback_ids,

                               execution_document, risk_document

                          USING NEW.resolution_id, NEW.feedback_id;
                    IF resolution_created_at IS NULL
                       OR resolution_created_at < NEW.created_at
                       OR resolution_generation <= feedback_generation
                       OR NOT COALESCE(
                           NEW.feedback_id = ANY(settled_feedback_ids), false
                       ) THEN
                        RAISE EXCEPTION
                            'risk feedback cannot bind an older resolution';
                    END IF;
                    IF COALESCE(
                        NEW.feedback_id = ANY(clarified_feedback_ids), false
                    ) AND (risk_document->>'executed') IS NOT NULL THEN
                        RAISE EXCEPTION 'known feedback cannot be clarified';
                    END IF;
                    IF COALESCE(
                        NEW.feedback_id = ANY(corrected_feedback_ids), false
                    ) AND (risk_document->>'executed')
                        IS DISTINCT FROM 'true' THEN
                        RAISE EXCEPTION 'unknown feedback cannot be corrected';
                        END IF;
                        IF resolution_kind IN (
                            'closed_after_execution', 'carried_by_declared_exposure'
                        ) AND NOT COALESCE(
                            NEW.feedback_id = ANY(clarified_feedback_ids)
                            OR NEW.feedback_id = ANY(corrected_feedback_ids),
                            false
                        ) AND (risk_document->>'executed') IS DISTINCT FROM 'true' THEN
                            RAISE EXCEPTION 'unknown risk requires clarification';
                        END IF;
                    IF resolution_kind = 'closed_after_execution'
                       AND (execution_document->>'trade_ref') IS NULL
                       AND NOT COALESCE(
                           NEW.feedback_id = ANY(clarified_feedback_ids)
                           OR NEW.feedback_id = ANY(corrected_feedback_ids),
                           false
                       ) THEN
                        IF (risk_document->>'trade_ref') IS NOT NULL THEN
                            RAISE EXCEPTION 'untagged basis cannot settle referenced risk';
                        END IF;
                        EXECUTE format(
        'SELECT count(*) FROM %I.manual_plan_risk_feedback rf '
        'JOIN %I.manual_plan_feedback f ON f.id = rf.feedback_id '
        'WHERE rf.plan_id = $1 AND rf.feedback_id = ANY($2::uuid[]) '
        'AND NOT COALESCE('
        'rf.feedback_id = ANY($6::uuid[]) '
        'OR rf.feedback_id = ANY($7::uuid[]), false) '
        'AND f.document->>''entry_at'' IS NOT DISTINCT FROM $3 '
        'AND f.document->>''entry_price'' IS NOT DISTINCT FROM $4 '
        'AND f.document->>''entry_quantity'' IS NOT DISTINCT FROM $5',
        TG_TABLE_SCHEMA, TG_TABLE_SCHEMA
    ) INTO same_identity_count
      USING NEW.plan_id, settled_feedback_ids,
            execution_document->>'entry_at',
            execution_document->>'entry_price',
            execution_document->>'entry_quantity',
            clarified_feedback_ids, corrected_feedback_ids;
                        IF same_identity_count > 1 THEN
                            RAISE EXCEPTION 'untagged basis has ambiguous open risk';
                        END IF;
                    END IF;
                    IF resolution_kind = 'closed_after_execution'
                       AND NOT COALESCE(

                           NEW.feedback_id = ANY(clarified_feedback_ids)

                           OR NEW.feedback_id = ANY(corrected_feedback_ids),

                           false

                       ) THEN

                        EXECUTE format(

                            'SELECT sequence FROM %I.manual_plan_feedback '

                            'WHERE id = $1',

                            TG_TABLE_SCHEMA

                        ) INTO execution_feedback_sequence

                          USING execution_feedback_id;

                        IF execution_feedback_sequence IS NULL

                           OR execution_feedback_sequence < NEW.feedback_sequence

                           OR (
    (execution_document->>'trade_ref') IS NOT NULL
    AND (risk_document->>'trade_ref')
        IS DISTINCT FROM (execution_document->>'trade_ref')
)
OR (
    (execution_document->>'trade_ref') IS NULL
    AND (
        (risk_document->>'entry_at')
            IS DISTINCT FROM (execution_document->>'entry_at')
        OR (risk_document->>'entry_price')
            IS DISTINCT FROM (execution_document->>'entry_price')
        OR (risk_document->>'entry_quantity')
            IS DISTINCT FROM (execution_document->>'entry_quantity')
    )
)
                        THEN

                            RAISE EXCEPTION

                                'closed basis does not cover risk fill';

                        END IF;

                    END IF;
                END IF;
                RETURN NEW;
            END IF;
            IF (to_jsonb(OLD) - 'resolved_at' - 'resolution_id')
               IS DISTINCT FROM
               (to_jsonb(NEW) - 'resolved_at' - 'resolution_id') THEN
                RAISE EXCEPTION 'manual plan risk feedback identity is immutable';
            END IF;
            IF OLD.resolved_at IS NOT NULL
               AND (
                   NEW.resolved_at IS DISTINCT FROM OLD.resolved_at
                   OR NEW.resolution_id IS DISTINCT FROM OLD.resolution_id
               ) THEN
                RAISE EXCEPTION 'resolved risk feedback is immutable';
            END IF;
            -- 首次结算也必须使用不早于风险事实的正式处理，防止把较晚成交
            -- 挂到早于它的旧未执行/承接记录。
            IF NEW.resolution_id IS NOT NULL THEN
                EXECUTE format(
                    'SELECT r.created_at, r.pool_generation, f.pool_generation, '

                    'r.kind, r.execution_feedback_id, '

                    'r.declared_settled_feedback_ids, '

                    'r.declared_clarified_feedback_ids, '

                    'r.declared_corrected_feedback_ids, ef.document, f.document '

                    'FROM %I.manual_plan_commitment_resolutions r '

                    'LEFT JOIN %I.manual_plan_feedback ef '

                    'ON ef.id = r.execution_feedback_id '

                    'JOIN %I.manual_plan_feedback f ON f.id = $2 '

                    'WHERE r.id = $1',

                    TG_TABLE_SCHEMA, TG_TABLE_SCHEMA, TG_TABLE_SCHEMA

                    ) INTO resolution_created_at, resolution_generation,

                           feedback_generation, resolution_kind,

                           execution_feedback_id, settled_feedback_ids,

                           clarified_feedback_ids, corrected_feedback_ids,

                           execution_document, risk_document

                      USING NEW.resolution_id, NEW.feedback_id;
                IF resolution_created_at IS NULL
                   OR resolution_created_at < NEW.created_at
                   OR resolution_generation <= feedback_generation
                   OR NOT COALESCE(
                       NEW.feedback_id = ANY(settled_feedback_ids), false
                   ) THEN
                    RAISE EXCEPTION
                        'risk feedback cannot bind an older resolution';
                END IF;
                IF COALESCE(
                    NEW.feedback_id = ANY(clarified_feedback_ids), false
                ) AND (risk_document->>'executed') IS NOT NULL THEN
                    RAISE EXCEPTION 'known feedback cannot be clarified';
                END IF;
                IF COALESCE(
                    NEW.feedback_id = ANY(corrected_feedback_ids), false
                ) AND (risk_document->>'executed')
                    IS DISTINCT FROM 'true' THEN
                    RAISE EXCEPTION 'unknown feedback cannot be corrected';
                    END IF;
                    IF resolution_kind IN (
                        'closed_after_execution', 'carried_by_declared_exposure'
                    ) AND NOT COALESCE(
                        NEW.feedback_id = ANY(clarified_feedback_ids)
                        OR NEW.feedback_id = ANY(corrected_feedback_ids),
                        false
                    ) AND (risk_document->>'executed') IS DISTINCT FROM 'true' THEN
                        RAISE EXCEPTION 'unknown risk requires clarification';
                    END IF;
                IF resolution_kind = 'closed_after_execution'
                   AND (execution_document->>'trade_ref') IS NULL
                   AND NOT COALESCE(
                       NEW.feedback_id = ANY(clarified_feedback_ids)
                       OR NEW.feedback_id = ANY(corrected_feedback_ids),
                       false
                   ) THEN
                    IF (risk_document->>'trade_ref') IS NOT NULL THEN
                        RAISE EXCEPTION 'untagged basis cannot settle referenced risk';
                    END IF;
                    EXECUTE format(
        'SELECT count(*) FROM %I.manual_plan_risk_feedback rf '
        'JOIN %I.manual_plan_feedback f ON f.id = rf.feedback_id '
        'WHERE rf.plan_id = $1 AND rf.feedback_id = ANY($2::uuid[]) '
        'AND NOT COALESCE('
        'rf.feedback_id = ANY($6::uuid[]) '
        'OR rf.feedback_id = ANY($7::uuid[]), false) '
        'AND f.document->>''entry_at'' IS NOT DISTINCT FROM $3 '
        'AND f.document->>''entry_price'' IS NOT DISTINCT FROM $4 '
        'AND f.document->>''entry_quantity'' IS NOT DISTINCT FROM $5',
        TG_TABLE_SCHEMA, TG_TABLE_SCHEMA
    ) INTO same_identity_count
      USING NEW.plan_id, settled_feedback_ids,
            execution_document->>'entry_at',
            execution_document->>'entry_price',
            execution_document->>'entry_quantity',
            clarified_feedback_ids, corrected_feedback_ids;
                    IF same_identity_count > 1 THEN
                        RAISE EXCEPTION 'untagged basis has ambiguous open risk';
                    END IF;
                END IF;
                IF resolution_kind = 'closed_after_execution'
                   AND NOT COALESCE(

                       NEW.feedback_id = ANY(clarified_feedback_ids)

                       OR NEW.feedback_id = ANY(corrected_feedback_ids),

                       false

                   ) THEN

                    EXECUTE format(

                        'SELECT sequence FROM %I.manual_plan_feedback '

                        'WHERE id = $1',

                        TG_TABLE_SCHEMA

                    ) INTO execution_feedback_sequence

                      USING execution_feedback_id;

                    IF execution_feedback_sequence IS NULL

                       OR execution_feedback_sequence < NEW.feedback_sequence

                       OR (
    (execution_document->>'trade_ref') IS NOT NULL
    AND (risk_document->>'trade_ref')
        IS DISTINCT FROM (execution_document->>'trade_ref')
)
OR (
    (execution_document->>'trade_ref') IS NULL
    AND (
        (risk_document->>'entry_at')
            IS DISTINCT FROM (execution_document->>'entry_at')
        OR (risk_document->>'entry_price')
            IS DISTINCT FROM (execution_document->>'entry_price')
        OR (risk_document->>'entry_quantity')
            IS DISTINCT FROM (execution_document->>'entry_quantity')
    )
)
                    THEN

                        RAISE EXCEPTION

                            'closed basis does not cover risk fill';

                    END IF;

                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_manual_plan_risk_feedback_validate_update
        BEFORE INSERT OR UPDATE OR DELETE ON manual_plan_risk_feedback
        FOR EACH ROW EXECUTE FUNCTION validate_manual_plan_risk_feedback_update();
        """
    )

    # 占用终态与 open 风险必须在事务提交时一致；允许同一事务先插风险再置 hold。
    op.execute(
        """
        CREATE FUNCTION validate_open_risk_commitment()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            commitment_state varchar(32);
            commitment_hold boolean;
            current_resolved_at timestamp with time zone;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'unsupported transaction isolation level';
            END IF;
            PERFORM pg_advisory_xact_lock(
                hashtextextended(NEW.plan_id::text, 0)
            );
            EXECUTE format(
                'SELECT resolved_at FROM %I.manual_plan_risk_feedback '
                'WHERE id = $1',
                TG_TABLE_SCHEMA
            ) INTO current_resolved_at USING NEW.id;
            IF current_resolved_at IS NULL THEN
                EXECUTE format(
                    'SELECT state, risk_hold FROM %I.manual_plan_commitments '
                    'WHERE plan_id = $1',
                    TG_TABLE_SCHEMA
                ) INTO commitment_state, commitment_hold USING NEW.plan_id;
                IF commitment_state IN (
                    'released_unexecuted', 'resolved_to_declaration',
                    'resolved_after_execution'
                ) AND commitment_hold IS NOT TRUE THEN
                    RAISE EXCEPTION
                        'terminal commitment cannot accept open risk';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_manual_plan_open_risk_commitment
        AFTER INSERT OR UPDATE ON manual_plan_risk_feedback
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION validate_open_risk_commitment();
        """
    )

    # 澄清/更正关联必须指向实际结算该反馈的处理，且不能事后挂到旧处理。
    op.execute(
        """
        CREATE FUNCTION validate_manual_plan_resolution_clarification_insert()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            resolution_kind varchar(32);
            resolution_created_at timestamp with time zone;
            resolution_generation integer;
            resolution_clarified_ids uuid[];
            resolution_corrected_ids uuid[];
            feedback_executed boolean;
            feedback_created_at timestamp with time zone;
            feedback_generation integer;
            bound_resolution_id uuid;
        BEGIN
            EXECUTE format(
                'SELECT kind, created_at, pool_generation, '
                'declared_clarified_feedback_ids, declared_corrected_feedback_ids '
                'FROM %I.manual_plan_commitment_resolutions WHERE id = $1',
                TG_TABLE_SCHEMA
            ) INTO resolution_kind, resolution_created_at, resolution_generation,
                   resolution_clarified_ids, resolution_corrected_ids
              USING NEW.resolution_id;
            EXECUTE format(
                'SELECT executed, created_at, pool_generation '
                'FROM %I.manual_plan_feedback WHERE id = $1',
                TG_TABLE_SCHEMA
            ) INTO feedback_executed, feedback_created_at, feedback_generation
              USING NEW.feedback_id;
            IF resolution_kind IS NULL OR feedback_created_at IS NULL THEN
                RAISE EXCEPTION 'clarification relation target is missing';
            END IF;
            IF resolution_kind NOT IN (
                'closed_after_execution', 'carried_by_declared_exposure'
            ) THEN
                RAISE EXCEPTION 'clarification relation requires terminal resolution';
            END IF;
            IF feedback_created_at > resolution_created_at
               OR feedback_generation > resolution_generation THEN
                RAISE EXCEPTION 'clarification relation cannot predate feedback';
            END IF;
            IF NEW.relation_kind = 'clarified'
               AND NOT COALESCE(
                   NEW.feedback_id = ANY(resolution_clarified_ids), false
               ) THEN
                RAISE EXCEPTION 'clarified relation was not declared by request';
            END IF;
            IF NEW.relation_kind = 'corrected'
               AND NOT COALESCE(
                   NEW.feedback_id = ANY(resolution_corrected_ids), false
               ) THEN
                RAISE EXCEPTION 'corrected relation was not declared by request';
            END IF;
            IF NEW.relation_kind = 'clarified' AND feedback_executed IS NOT NULL THEN
                RAISE EXCEPTION 'clarified relation requires unknown feedback';
            END IF;
            IF NEW.relation_kind = 'corrected' AND feedback_executed IS NOT TRUE THEN
                RAISE EXCEPTION 'corrected relation requires executed feedback';
            END IF;
            EXECUTE format(
                'SELECT resolution_id FROM %I.manual_plan_risk_feedback '
                'WHERE plan_id = $1 AND feedback_id = $2',
                TG_TABLE_SCHEMA
            ) INTO bound_resolution_id
              USING NEW.plan_id, NEW.feedback_id;
            IF bound_resolution_id IS DISTINCT FROM NEW.resolution_id THEN
                RAISE EXCEPTION 'clarification relation is not the settling resolution';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_manual_plan_resolution_clarification_validate_insert
        BEFORE INSERT ON manual_plan_resolution_clarifications
        FOR EACH ROW EXECUTE FUNCTION validate_manual_plan_resolution_clarification_insert();
        """
    )

    # 无引用 closed 依据在提交时必须只能对应同参数的一条风险事实。
    op.execute(
        """
        CREATE FUNCTION validate_untagged_resolution_uniqueness()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            execution_document jsonb;
            matching_risks integer;
            candidate_identities integer;
        BEGIN
            IF NEW.kind <> 'closed_after_execution' THEN
                RETURN NEW;
            END IF;
            EXECUTE format(
                'SELECT document FROM %I.manual_plan_feedback WHERE id = $1',
                TG_TABLE_SCHEMA
            ) INTO execution_document USING NEW.execution_feedback_id;
            IF execution_document IS NULL
               OR (execution_document->>'trade_ref') IS NOT NULL THEN
                RETURN NEW;
            END IF;
            EXECUTE format(
                'SELECT count(*) FROM %I.manual_plan_risk_feedback rf '
                'JOIN %I.manual_plan_feedback f ON f.id = rf.feedback_id '
                'WHERE rf.plan_id = $1 '
                'AND NOT EXISTS (SELECT 1 FROM %I.manual_plan_resolution_clarifications c '
                'WHERE c.feedback_id = rf.feedback_id AND c.relation_kind = ''corrected'') '
                'AND NOT COALESCE('
                'rf.feedback_id = ANY($5::uuid[]) '
                'OR rf.feedback_id = ANY($6::uuid[]), false) '
                'AND f.document->>''entry_at'' IS NOT DISTINCT FROM $2 '
                'AND f.document->>''entry_price'' IS NOT DISTINCT FROM $3 '
                'AND f.document->>''entry_quantity'' IS NOT DISTINCT FROM $4',
                TG_TABLE_SCHEMA, TG_TABLE_SCHEMA, TG_TABLE_SCHEMA
            ) INTO matching_risks
              USING NEW.plan_id,
                    execution_document->>'entry_at',
                    execution_document->>'entry_price',
                    execution_document->>'entry_quantity',
                    NEW.declared_clarified_feedback_ids,
                    NEW.declared_corrected_feedback_ids;
            IF matching_risks > 1 THEN
                RAISE EXCEPTION 'untagged closed basis has multiple risk facts';
            END IF;
            EXECUTE format(
                'SELECT count(DISTINCT CASE WHEN f.document->>''trade_ref'' IS NULL '
                'THEN ''null'' ELSE ''ref:'' || (f.document->>''trade_ref'') END) '
                'FROM %I.manual_plan_feedback f '
                'WHERE f.plan_id = $1 '
                'AND NOT COALESCE(f.id = ANY($2::uuid[]) '
                'OR f.id = ANY($3::uuid[]), false) '
                'AND NOT EXISTS (SELECT 1 FROM %I.manual_plan_resolution_clarifications c '
                'WHERE c.feedback_id = f.id AND c.relation_kind = ''corrected'') '
                'AND f.document->>''entry_at'' IS NOT DISTINCT FROM $4 '
                'AND f.document->>''entry_price'' IS NOT DISTINCT FROM $5 '
                'AND f.document->>''entry_quantity'' IS NOT DISTINCT FROM $6',
                TG_TABLE_SCHEMA, TG_TABLE_SCHEMA
            ) INTO candidate_identities
              USING NEW.plan_id, NEW.declared_clarified_feedback_ids,
                    NEW.declared_corrected_feedback_ids,
                    execution_document->>'entry_at',
                    execution_document->>'entry_price',
                    execution_document->>'entry_quantity';
            IF candidate_identities > 1 THEN
                RAISE EXCEPTION 'untagged basis has multiple trade identities';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_manual_plan_untagged_resolution
        AFTER INSERT ON manual_plan_commitment_resolutions
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION validate_untagged_resolution_uniqueness();
        """
    )

    # 声明了澄清/更正的终态处理，提交时必须存在对应不可变关联行。
    op.execute(
        """
        CREATE FUNCTION validate_manual_plan_resolution_relations()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            declared_id uuid;
            relation_count integer;
        BEGIN
            IF NEW.declared_clarified_feedback_ids IS NOT NULL THEN
                FOREACH declared_id IN ARRAY NEW.declared_clarified_feedback_ids LOOP
                    EXECUTE format(
                        'SELECT count(*) FROM %I.manual_plan_resolution_clarifications '
                        'WHERE resolution_id = $1 AND feedback_id = $2 '
                        'AND relation_kind = ''clarified''',
                        TG_TABLE_SCHEMA
                    ) INTO relation_count USING NEW.id, declared_id;
                    IF relation_count <> 1 THEN
                        RAISE EXCEPTION 'clarified declaration lacks audit relation';
                    END IF;
                END LOOP;
            END IF;
            IF NEW.declared_corrected_feedback_ids IS NOT NULL THEN
                FOREACH declared_id IN ARRAY NEW.declared_corrected_feedback_ids LOOP
                    EXECUTE format(
                        'SELECT count(*) FROM %I.manual_plan_resolution_clarifications '
                        'WHERE resolution_id = $1 AND feedback_id = $2 '
                        'AND relation_kind = ''corrected''',
                        TG_TABLE_SCHEMA
                    ) INTO relation_count USING NEW.id, declared_id;
                    IF relation_count <> 1 THEN
                        RAISE EXCEPTION 'corrected declaration lacks audit relation';
                    END IF;
                END LOOP;
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_manual_plan_resolution_relations
        AFTER INSERT ON manual_plan_commitment_resolutions
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION validate_manual_plan_resolution_relations();
        """
    )

    # 已正式更正的反馈不能再次成为新 closed 处理的依据。正常仓储在写入前拒绝；
    # 这一层防止直接表写绕过领域校验。更正关联在 resolution 之后插入，必须用
    # 延迟约束在提交时读取同一事务的最终关联，才能同时覆盖跨事务和同事务顺序。
    op.execute(
        """
        CREATE FUNCTION validate_closed_resolution_basis_not_corrected()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            corrected_count integer;
        BEGIN
            IF NEW.kind <> 'closed_after_execution'
               OR NEW.execution_feedback_id IS NULL THEN
                RETURN NEW;
            END IF;
            EXECUTE format(
                'SELECT count(*) FROM %I.manual_plan_resolution_clarifications '
                'WHERE feedback_id = $1 AND plan_id = $2 AND workspace_id = $3 '
                'AND relation_kind = ''corrected''',
                TG_TABLE_SCHEMA
            ) INTO corrected_count
              USING NEW.execution_feedback_id, NEW.plan_id, NEW.workspace_id;
            IF corrected_count > 0 THEN
                RAISE EXCEPTION 'corrected feedback cannot be a new close basis';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_manual_plan_closed_basis_not_corrected
        AFTER INSERT ON manual_plan_commitment_resolutions
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION validate_closed_resolution_basis_not_corrected();
        """
    )

    # 风险行追加/结算时复核无引用 closed 的最终唯一候选，覆盖跨事务补挂。
    op.execute(
        """
        CREATE FUNCTION validate_untagged_risk_uniqueness()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            resolution_kind varchar(32);
            execution_document jsonb;
            clarified_ids uuid[];
            corrected_ids uuid[];
            matching_risks integer;
            candidate_identities integer;
        BEGIN
            IF NEW.resolution_id IS NULL THEN
                RETURN NEW;
            END IF;
            EXECUTE format(
                'SELECT r.kind, f.document, r.declared_clarified_feedback_ids, '
                'r.declared_corrected_feedback_ids '
                'FROM %I.manual_plan_commitment_resolutions r '
                'LEFT JOIN %I.manual_plan_feedback f '
                'ON f.id = r.execution_feedback_id WHERE r.id = $1',
                TG_TABLE_SCHEMA, TG_TABLE_SCHEMA
            ) INTO resolution_kind, execution_document, clarified_ids, corrected_ids
              USING NEW.resolution_id;
            IF resolution_kind <> 'closed_after_execution'
               OR execution_document IS NULL
               OR (execution_document->>'trade_ref') IS NOT NULL THEN
                RETURN NEW;
            END IF;
            EXECUTE format(
                'SELECT count(*) FROM %I.manual_plan_risk_feedback rf '
                'JOIN %I.manual_plan_feedback f ON f.id = rf.feedback_id '
                'WHERE rf.plan_id = $1 '
                'AND NOT EXISTS (SELECT 1 FROM %I.manual_plan_resolution_clarifications c '
                'WHERE c.feedback_id = rf.feedback_id AND c.relation_kind = ''corrected'') '
                'AND NOT COALESCE('
                'rf.feedback_id = ANY($2::uuid[]) '
                'OR rf.feedback_id = ANY($3::uuid[]), false) '
                'AND f.document->>''entry_at'' IS NOT DISTINCT FROM $4 '
                'AND f.document->>''entry_price'' IS NOT DISTINCT FROM $5 '
                'AND f.document->>''entry_quantity'' IS NOT DISTINCT FROM $6',
                TG_TABLE_SCHEMA, TG_TABLE_SCHEMA, TG_TABLE_SCHEMA
            ) INTO matching_risks
              USING NEW.plan_id, clarified_ids, corrected_ids,
                    execution_document->>'entry_at',
                    execution_document->>'entry_price',
                    execution_document->>'entry_quantity';
            IF matching_risks > 1 THEN
                RAISE EXCEPTION 'untagged closed basis has multiple risk facts';
            END IF;
            EXECUTE format(
                'SELECT count(DISTINCT CASE WHEN f.document->>''trade_ref'' IS NULL '
                'THEN ''null'' ELSE ''ref:'' || (f.document->>''trade_ref'') END) '
                'FROM %I.manual_plan_feedback f '
                'WHERE f.plan_id = $1 '
                'AND NOT COALESCE(f.id = ANY($2::uuid[]) '
                'OR f.id = ANY($3::uuid[]), false) '
                'AND NOT EXISTS (SELECT 1 FROM %I.manual_plan_resolution_clarifications c '
                'WHERE c.feedback_id = f.id AND c.relation_kind = ''corrected'') '
                'AND f.document->>''entry_at'' IS NOT DISTINCT FROM $4 '
                'AND f.document->>''entry_price'' IS NOT DISTINCT FROM $5 '
                'AND f.document->>''entry_quantity'' IS NOT DISTINCT FROM $6',
                TG_TABLE_SCHEMA, TG_TABLE_SCHEMA
            ) INTO candidate_identities
              USING NEW.plan_id, clarified_ids, corrected_ids,
                    execution_document->>'entry_at',
                    execution_document->>'entry_price',
                    execution_document->>'entry_quantity';
            IF candidate_identities > 1 THEN
                RAISE EXCEPTION 'untagged basis has multiple trade identities';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_manual_plan_untagged_risk
        AFTER INSERT OR UPDATE ON manual_plan_risk_feedback
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION validate_untagged_risk_uniqueness();
        """
    )

    # 已存在的占用历史补齐处理水位；之后只能由触发器随新处理前进。
    op.execute(
        """
        UPDATE manual_plan_commitments AS c
        SET last_resolution_sequence = COALESCE(
            (
                SELECT max(r.sequence)
                FROM manual_plan_commitment_resolutions AS r
                WHERE r.plan_id = c.plan_id
            ),
            0
        )
        """
    )

    # 计划、版本、检查、采纳、反馈和占用处理是冻结审核事实；只允许追加。
    op.execute(
        """
        CREATE FUNCTION reject_manual_plan_history_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'manual plan history is immutable';
        END;
        $$;
        """
    )
    for table in (
        "manual_plans",
        "manual_plan_versions",
        "manual_plan_checks",
        "manual_plan_adoptions",
        "manual_plan_commitment_resolutions",
        "manual_plan_feedback",
        "manual_plan_resolution_clarifications",
    ):
        op.execute(
            f"""
            CREATE TRIGGER trg_{table}_immutable
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION reject_manual_plan_history_mutation();
            """
        )

    # 占用只允许从 active/unresolved 单向解决；身份、计划、池和创建时间不可改写。
    op.execute(
        """
        CREATE FUNCTION validate_manual_plan_commitment_update()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            old_resolution_seq integer;
            new_resolution_seq integer;
            old_risk_seq integer;
            new_risk_seq integer;
            new_risk_actual_seq integer;
            new_risk_executed boolean;
            old_resolution_order integer;
            new_resolution_order integer;
            old_risk_executed boolean;
            open_risk_count integer;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'manual plan commitment is immutable';
            END IF;
            IF current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'unsupported transaction isolation level';
            END IF;
            PERFORM pg_advisory_xact_lock(
                hashtextextended(NEW.plan_id::text, 0)
            );
            IF (to_jsonb(OLD) - 'state' - 'updated_at' - 'resolved_at' - 'resolution_id'
                              - 'resolution_kind' - 'risk_hold' - 'risk_hold_feedback_id'
                              - 'risk_hold_feedback_sequence' - 'last_resolution_sequence')
               IS DISTINCT FROM
               (to_jsonb(NEW) - 'state' - 'updated_at' - 'resolved_at' - 'resolution_id'
                              - 'resolution_kind' - 'risk_hold' - 'risk_hold_feedback_id'
                              - 'risk_hold_feedback_sequence' - 'last_resolution_sequence') THEN
                RAISE EXCEPTION 'manual plan commitment identity is immutable';
            END IF;
            IF NEW.state IN (
                'released_unexecuted', 'resolved_to_declaration',
                'resolved_after_execution'
            ) AND NEW.risk_hold IS NOT TRUE THEN
                EXECUTE format(
                    'SELECT count(*) FROM %I.manual_plan_risk_feedback '
                    'WHERE plan_id = $1 AND resolved_at IS NULL',
                    TG_TABLE_SCHEMA
                ) INTO open_risk_count USING NEW.plan_id;
                IF open_risk_count > 0 THEN
                    RAISE EXCEPTION 'terminal commitment has open risk';
                END IF;
            END IF;
            IF OLD.resolution_id IS NOT NULL
               AND OLD.resolution_kind = 'closed_after_execution' THEN
                EXECUTE format(
                    'SELECT f.sequence FROM %I.manual_plan_commitment_resolutions r '
                    'JOIN %I.manual_plan_feedback f ON f.id = r.execution_feedback_id '
                    'WHERE r.id = $1',
                    TG_TABLE_SCHEMA, TG_TABLE_SCHEMA
                ) INTO old_resolution_seq USING OLD.resolution_id;
            END IF;
            IF NEW.resolution_id IS NOT NULL
               AND NEW.resolution_kind = 'closed_after_execution' THEN
                EXECUTE format(
                    'SELECT f.sequence FROM %I.manual_plan_commitment_resolutions r '
                    'JOIN %I.manual_plan_feedback f ON f.id = r.execution_feedback_id '
                    'WHERE r.id = $1',
                    TG_TABLE_SCHEMA, TG_TABLE_SCHEMA
                ) INTO new_resolution_seq USING NEW.resolution_id;
            END IF;
            old_risk_seq := OLD.risk_hold_feedback_sequence;
            new_risk_seq := NEW.risk_hold_feedback_sequence;
            IF NEW.risk_hold_feedback_id IS NOT NULL THEN
                EXECUTE format(
                    'SELECT sequence, executed FROM %I.manual_plan_feedback WHERE id = $1',
                    TG_TABLE_SCHEMA
                ) INTO new_risk_actual_seq, new_risk_executed
                  USING NEW.risk_hold_feedback_id;
                IF new_risk_actual_seq IS NULL
                   OR new_risk_actual_seq <> NEW.risk_hold_feedback_sequence THEN
                    RAISE EXCEPTION 'risk feedback sequence mismatch';
                END IF;
                IF new_risk_executed IS FALSE THEN
                    RAISE EXCEPTION 'unexecuted feedback cannot hold risk';
                END IF;
            END IF;
            IF OLD.risk_hold_feedback_id IS NOT NULL THEN
                EXECUTE format(
                    'SELECT executed FROM %I.manual_plan_feedback WHERE id = $1',
                    TG_TABLE_SCHEMA
                ) INTO old_risk_executed USING OLD.risk_hold_feedback_id;
            END IF;
            IF OLD.resolution_id IS NOT NULL THEN
                EXECUTE format(
                    'SELECT sequence FROM %I.manual_plan_commitment_resolutions WHERE id = $1',
                    TG_TABLE_SCHEMA
                ) INTO old_resolution_order USING OLD.resolution_id;
            END IF;
            IF NEW.resolution_id IS NOT NULL THEN
                EXECUTE format(
                    'SELECT sequence FROM %I.manual_plan_commitment_resolutions WHERE id = $1',
                    TG_TABLE_SCHEMA
                ) INTO new_resolution_order USING NEW.resolution_id;
            END IF;
            -- 处理水位只前进：重开时虽清空 resolution_id，旧依据仍不能再次使用。
            IF NEW.resolution_id IS DISTINCT FROM OLD.resolution_id
               AND NEW.resolution_id IS NOT NULL
               AND (
                   NEW.resolution_kind IS NULL
                   OR new_resolution_order IS NULL
                   OR new_resolution_order <= OLD.last_resolution_sequence
               ) THEN
                RAISE EXCEPTION 'new resolution basis must advance';
            END IF;
            NEW.last_resolution_sequence := GREATEST(
                OLD.last_resolution_sequence,
                COALESCE(new_resolution_order, OLD.last_resolution_sequence)
            );
            IF NEW.risk_hold IS NOT TRUE
               AND OLD.risk_hold IS TRUE
               AND NEW.resolution_kind = 'unexecuted_no_orders'
               AND old_risk_executed IS TRUE THEN
                RAISE EXCEPTION 'executed risk cannot be cleared as unexecuted';
            END IF;
            IF OLD.state = 'resolved_after_execution' AND NEW.state = 'unresolved' THEN
                IF old_resolution_seq IS NOT NULL
                   AND (new_risk_seq IS NULL OR new_risk_seq <= old_resolution_seq) THEN
                    RAISE EXCEPTION 'reopen requires newer risk feedback';
                END IF;
            END IF;
            -- 迟到执行反馈可以从未执行释放回到 unresolved 重新占用；
            -- 不重新出现 resolved 依据，必须清空 resolution/resolved 时间。
            IF OLD.state = 'unresolved' AND NEW.state = 'unresolved' THEN
                IF NEW.risk_hold IS NOT TRUE OR NEW.risk_hold_feedback_id IS NULL
                   OR NEW.resolved_at IS NOT NULL OR NEW.resolution_id IS NOT NULL
                   OR NEW.resolution_kind IS NOT NULL THEN
                    RAISE EXCEPTION 'unresolved same-state update only marks risk hold';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.state IN (
                'released_unexecuted', 'resolved_after_execution',
                'resolved_to_declaration'
            ) THEN
                IF NEW.state = OLD.state THEN
                    IF NEW.resolution_id IS DISTINCT FROM OLD.resolution_id THEN
                        -- 同一终态可用更晚依据继续结算剩余风险；hold 形状由
                        -- commitment 表级约束保证，处理序号必须前进。
                        IF NEW.resolved_at IS NULL OR NEW.resolution_kind IS NULL
                           OR new_resolution_order IS NULL
                           OR old_resolution_order IS NULL
                           OR new_resolution_order <= old_resolution_order THEN
                            RAISE EXCEPTION 'new same-state basis is invalid';
                        END IF;
                        IF NEW.risk_hold IS TRUE
                           AND (NEW.risk_hold_feedback_id IS NULL
                                OR NEW.risk_hold_feedback_sequence IS NULL) THEN
                            RAISE EXCEPTION 'same-state basis hold shape is invalid';
                        END IF;
                        IF NEW.risk_hold IS NOT TRUE
                           AND (NEW.risk_hold_feedback_id IS NOT NULL
                                OR NEW.risk_hold_feedback_sequence IS NOT NULL) THEN
                            RAISE EXCEPTION 'same-state basis hold shape is invalid';
                        END IF;
                        RETURN NEW;
                    END IF;
                    -- 仅允许记录未协调风险标记，处理依据和终态时间不变。
                    IF NEW.risk_hold IS NOT TRUE OR NEW.risk_hold_feedback_id IS NULL
                       OR NEW.resolved_at IS DISTINCT FROM OLD.resolved_at
                       OR NEW.resolution_kind IS DISTINCT FROM OLD.resolution_kind THEN
                        RAISE EXCEPTION 'same-state update only marks risk hold';
                    END IF;
                    RETURN NEW;
                END IF;
                IF OLD.state = 'resolved_to_declaration' AND NEW.state = 'unresolved' THEN
                    RAISE EXCEPTION 'carried plan cannot be reopened by feedback';
                END IF;
                IF NEW.state = 'unresolved' THEN
                    IF NEW.resolved_at IS NOT NULL OR NEW.resolution_id IS NOT NULL
                       OR NEW.resolution_kind IS NOT NULL OR NEW.risk_hold IS NOT TRUE
                       OR NEW.risk_hold_feedback_id IS NULL THEN
                        RAISE EXCEPTION 'reopened commitment requires unreconciled risk';
                    END IF;
                    -- 已结算的旧未知反馈不能再次撑开已释放/已闭合计划；
                    -- 必须存在同计划、本次终态处理之后创建的 open 风险行。
                    EXECUTE format(
                        'SELECT count(*) FROM %I.manual_plan_risk_feedback '
                        'WHERE workspace_id = $1 AND plan_id = $2 '
                        'AND feedback_id = $3 AND resolved_at IS NULL '
                        'AND created_at >= $4',
                        TG_TABLE_SCHEMA
                    ) INTO open_risk_count
                      USING NEW.workspace_id, NEW.plan_id,
                            NEW.risk_hold_feedback_id, OLD.resolved_at;
                    IF open_risk_count = 0 THEN
                        RAISE EXCEPTION 'reopen requires a fresh unreconciled risk';
                    END IF;
                    RETURN NEW;
                ELSIF NEW.state IN ('resolved_after_execution', 'resolved_to_declaration') THEN
                    IF NEW.resolved_at IS NULL OR NEW.resolution_id IS NULL
                       OR NEW.resolution_kind IS NULL THEN
                        RAISE EXCEPTION 'risk reconciliation requires resolution';
                    END IF;
                    RETURN NEW;
                ELSE
                    RAISE EXCEPTION 'released commitment can only reconcile';
                END IF;
            END IF;
            IF OLD.state NOT IN ('active', 'unresolved') THEN
                RAISE EXCEPTION 'resolved commitment cannot be reopened';
            END IF;
            IF NEW.state NOT IN (
                'unresolved', 'resolved_to_declaration', 'released_unexecuted',
                'resolved_after_execution'
            ) THEN
                RAISE EXCEPTION 'commitment must resolve forward';
            END IF;
            IF NEW.state = 'unresolved' THEN
                IF OLD.state <> 'active' OR NEW.resolved_at IS NOT NULL
                   OR NEW.resolution_id IS NOT NULL
                   OR NEW.resolution_kind IS NOT NULL THEN
                    RAISE EXCEPTION 'unresolved commitment shape is invalid';
                END IF;
            ELSIF NEW.resolution_id IS NULL OR NEW.resolved_at IS NULL
                  OR NEW.resolution_kind IS NULL THEN
                RAISE EXCEPTION 'resolved commitment requires resolution';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_manual_plan_commitments_validate_update
        BEFORE UPDATE OR DELETE ON manual_plan_commitments
        FOR EACH ROW EXECUTE FUNCTION validate_manual_plan_commitment_update();
        """
    )
    # 占用处理记录必须属于同一 commitment/plan/pool；用复合外键强制绑定，
    # 不能拿另一占用的处理记录作为本占用的释放依据。
    op.create_unique_constraint(
        "uq_manual_plan_resolutions_link",
        "manual_plan_commitment_resolutions",
        ["id", "kind", "commitment_id", "plan_id", "pool_id"],
    )
    op.create_foreign_key(
        "fk_manual_plan_commitments_resolution_link",
        "manual_plan_commitments",
        "manual_plan_commitment_resolutions",
        ["resolution_id", "resolution_kind", "id", "plan_id", "pool_id"],
        ["id", "kind", "commitment_id", "plan_id", "pool_id"],
    )


# 前向迁移拒绝回退，避免删除已审计划、采纳和占用历史。
def downgrade() -> None:
    raise NotImplementedError("手动计划迁移不可逆，禁止删除已审计划与占用历史")
