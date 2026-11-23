# 声明 T13 本地手动计划、检查版本、采纳、资金池占用、执行反馈与占用处理表的 ORM 映射。
# 完整计划/清单/检查正文保存在不可变版本 JSONB；财务值只进入该受限规划域。
# 采纳和占用只是本地防重复状态，不是 TradeIntent、交易所订单或账户事实。
# 本文件只注册元数据；真实 schema 由 0028_manual_plans 迁移创建。
from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.persistence.base import Base

_COMMITMENT_STATES = (
    "'active','unresolved','resolved_to_declaration','released_unexecuted',"
    "'resolved_after_execution'"
)
_RESOLUTION_KINDS = "'unexecuted_no_orders','carried_by_declared_exposure','closed_after_execution'"
_CHECK_STATUSES = "'pass','fail','unknown'"


# 稳定计划身份；同一计划的重验只追加版本，不更新该行或改变 plan_id。
class ManualPlanRecord(Base):
    __tablename__ = "manual_plans"
    __table_args__ = (
        CheckConstraint("pool_generation >= 0", name="ck_manual_plan_generation"),
        CheckConstraint(
            "char_length(strategy_sha256) = 64",
            name="ck_manual_plan_strategy_sha",
        ),
        CheckConstraint(
            "char_length(material_hash) = 64",
            name="ck_manual_plan_material_sha",
        ),
        Index("ix_manual_plans_workspace_created", "workspace_id", "created_at"),
        Index("ix_manual_plans_pool", "pool_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    pool_id: Mapped[UUID] = mapped_column(
        ForeignKey("planning_pools.id", name="fk_manual_plans_pool"),
        nullable=False,
    )
    pool_generation: Mapped[int] = mapped_column(Integer, nullable=False)
    venue: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    settlement: Mapped[str] = mapped_column(String(16), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    strategy_version_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    strategy_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    material_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    candidate_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# 不可变计划版本；document 同时保存完整计划、清单和检查，sha256 覆盖三者规范 JSON。
class ManualPlanVersionRecord(Base):
    __tablename__ = "manual_plan_versions"
    __table_args__ = (
        CheckConstraint("version >= 1", name="ck_manual_plan_version_number"),
        CheckConstraint("char_length(sha256) = 64", name="ck_manual_plan_version_sha"),
        CheckConstraint("jsonb_typeof(document) = 'object'", name="ck_manual_plan_version_doc"),
        UniqueConstraint("plan_id", "version", name="uq_manual_plan_versions_plan_version"),
        UniqueConstraint("plan_id", "sha256", name="uq_manual_plan_versions_plan_sha"),
        Index(
            "ix_manual_plan_versions_workspace_created",
            "workspace_id",
            "created_at",
        ),
    )
    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("manual_plans.id", name="fk_manual_plan_versions_plan"),
        nullable=False,
    )
    workspace_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    document: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# 便于 SQL 查询的逐项检查镜像；正文仍以版本 document 为冻结依据。
class ManualPlanCheckRecord(Base):
    __tablename__ = "manual_plan_checks"
    __table_args__ = (
        CheckConstraint(f"status IN ({_CHECK_STATUSES})", name="ck_manual_plan_check_status"),
        CheckConstraint(
            "basis IN ('deterministic_calculation','public_source','user_declared')",
            name="ck_manual_plan_check_basis",
        ),
        CheckConstraint(
            "char_length(material_hash) = 64",
            name="ck_manual_plan_check_material_sha",
        ),
        CheckConstraint(
            "reason_code IS NULL OR reason_code ~ '^[a-z][a-z0-9_]{0,63}$'",
            name="ck_manual_plan_check_reason",
        ),
    )
    plan_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("manual_plan_versions.id", name="fk_manual_plan_checks_version"),
        primary_key=True,
    )
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    required: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    basis: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    material_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason_code: Mapped[str | None] = mapped_column(String(64))


# 采纳记录不可变；一个计划只采纳一次，重验不重新采纳或改写原审核材料。
class ManualPlanAdoptionRecord(Base):
    __tablename__ = "manual_plan_adoptions"
    __table_args__ = (
        CheckConstraint("revision >= 1", name="ck_manual_plan_adoption_revision"),
        CheckConstraint("pool_generation >= 0", name="ck_manual_plan_adoption_generation"),
        CheckConstraint(
            "char_length(material_hash) = 64",
            name="ck_manual_plan_adoption_material_sha",
        ),
        UniqueConstraint(
            "interaction_id",
            name="uq_manual_plan_adoptions_interaction",
        ),
    )
    plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("manual_plans.id", name="fk_manual_plan_adoptions_plan"),
        primary_key=True,
    )
    plan_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("manual_plan_versions.id", name="fk_manual_plan_adoptions_version"),
        nullable=False,
    )
    workspace_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    pool_id: Mapped[UUID] = mapped_column(
        ForeignKey("planning_pools.id", name="fk_manual_plan_adoptions_pool"),
        nullable=False,
    )
    pool_generation: Mapped[int] = mapped_column(Integer, nullable=False)
    interaction_id: Mapped[UUID] = mapped_column(
        ForeignKey("agent_interactions.id", name="fk_manual_plan_adoptions_interaction"),
        nullable=False,
    )
    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("agent_runs.id", name="fk_manual_plan_adoptions_run"),
        nullable=False,
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    material_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    adopted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# 资金池占用：active/unresolved 占用唯一槽；部分唯一索引防止两个计划同时待实施。
class ManualPlanCommitmentRecord(Base):
    __tablename__ = "manual_plan_commitments"
    __table_args__ = (
        CheckConstraint(f"state IN ({_COMMITMENT_STATES})", name="ck_manual_plan_commitment_state"),
        CheckConstraint(
            "basis ~ '^[a-z][a-z0-9_]{0,63}$'",
            name="ck_manual_plan_commitment_basis",
        ),
        CheckConstraint("pool_generation >= 0", name="ck_manual_plan_commitment_generation"),
        CheckConstraint(
            "(risk_hold = false AND risk_hold_feedback_id IS NULL "
            "AND risk_hold_feedback_sequence IS NULL) OR "
            "(risk_hold = true AND risk_hold_feedback_id IS NOT NULL "
            "AND risk_hold_feedback_sequence IS NOT NULL "
            "AND risk_hold_feedback_sequence >= 1)",
            name="ck_manual_plan_commitment_risk_hold",
        ),
        CheckConstraint(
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
        UniqueConstraint("plan_id", name="uq_manual_plan_commitments_plan"),
        ForeignKeyConstraint(
            ["risk_hold_feedback_id", "plan_id", "workspace_id"],
            [
                "manual_plan_feedback.id",
                "manual_plan_feedback.plan_id",
                "manual_plan_feedback.workspace_id",
            ],
            name="fk_manual_plan_commitments_risk_feedback",
            deferrable=True,
            initially="DEFERRED",
        ),
        ForeignKeyConstraint(
            ["resolution_id", "resolution_kind", "id", "plan_id", "pool_id"],
            [
                "manual_plan_commitment_resolutions.id",
                "manual_plan_commitment_resolutions.kind",
                "manual_plan_commitment_resolutions.commitment_id",
                "manual_plan_commitment_resolutions.plan_id",
                "manual_plan_commitment_resolutions.pool_id",
            ],
            name="fk_manual_plan_commitments_resolution_link",
        ),
        Index(
            "ux_manual_plan_commitments_occupied",
            "pool_id",
            unique=True,
            postgresql_where=text("state IN ('active','unresolved')"),
        ),
    )
    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    pool_id: Mapped[UUID] = mapped_column(
        ForeignKey("planning_pools.id", name="fk_manual_plan_commitments_pool"),
        nullable=False,
    )
    plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("manual_plans.id", name="fk_manual_plan_commitments_plan"),
        nullable=False,
    )
    plan_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("manual_plan_versions.id", name="fk_manual_plan_commitments_version"),
        nullable=False,
    )
    pool_generation: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    basis: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    resolution_kind: Mapped[str | None] = mapped_column(String(32))
    risk_hold: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    risk_hold_feedback_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    risk_hold_feedback_sequence: Mapped[int | None] = mapped_column(Integer)
    # 只增不减的处理水位；重开清空 resolution_id 时仍保留，防止回指重开前依据。
    last_resolution_sequence: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )


# 用户报告的执行反馈；source_type 固定 user_reported，net_profit 为空表示未知/不完整。
class ManualPlanFeedbackRecord(Base):
    __tablename__ = "manual_plan_feedback"
    __table_args__ = (
        CheckConstraint("expected_pool_generation >= 0", name="ck_manual_plan_feedback_generation"),
        CheckConstraint(
            "char_length(request_sha256) = 64",
            name="ck_manual_plan_feedback_request_sha",
        ),
        CheckConstraint(
            "source_type = 'user_reported'",
            name="ck_manual_plan_feedback_source",
        ),
        UniqueConstraint(
            "workspace_id",
            "request_id",
            name="uq_manual_plan_feedback_request",
        ),
        UniqueConstraint(
            "id",
            "plan_id",
            "workspace_id",
            name="uq_manual_plan_feedback_link",
        ),
        UniqueConstraint(
            "id",
            "plan_id",
            "workspace_id",
            "sequence",
            name="uq_manual_plan_feedback_sequence_link",
        ),
        UniqueConstraint(
            "id",
            "plan_id",
            "workspace_id",
            "remaining_risk_retained",
            name="uq_manual_plan_feedback_risk_link",
        ),
        UniqueConstraint(
            "plan_id",
            "sequence",
            name="uq_manual_plan_feedback_sequence",
        ),
        CheckConstraint("sequence >= 1", name="ck_manual_plan_feedback_sequence"),
        Index(
            "ix_manual_plan_feedback_plan_created",
            "workspace_id",
            "plan_id",
            "created_at",
        ),
    )
    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("manual_plans.id", name="fk_manual_plan_feedback_plan"),
        nullable=False,
    )
    plan_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("manual_plan_versions.id", name="fk_manual_plan_feedback_version"),
        nullable=False,
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    request_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    request_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    expected_pool_generation: Mapped[int] = mapped_column(Integer, nullable=False)
    document: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    executed: Mapped[bool | None] = mapped_column(Boolean)
    net_profit: Mapped[str | None] = mapped_column(String(80))
    partial_fill: Mapped[bool] = mapped_column(Boolean, nullable=False)
    remaining_risk_retained: Mapped[bool] = mapped_column(Boolean, nullable=False)
    pool_generation: Mapped[int] = mapped_column(Integer, nullable=False)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# 逐笔未协调风险反馈；同一计划可有多笔迟到成交，正式 closed/carried 才统一结算。
class ManualPlanRiskFeedbackRecord(Base):
    __tablename__ = "manual_plan_risk_feedback"
    __table_args__ = (
        UniqueConstraint("plan_id", "feedback_id", name="uq_manual_plan_risk_feedback"),
        CheckConstraint("feedback_sequence >= 1", name="ck_manual_plan_risk_feedback_sequence"),
        CheckConstraint(
            "(resolved_at IS NULL AND resolution_id IS NULL) OR "
            "(resolved_at IS NOT NULL AND resolution_id IS NOT NULL)",
            name="ck_manual_plan_risk_feedback_shape",
        ),
        ForeignKeyConstraint(
            ["feedback_id", "plan_id", "workspace_id", "feedback_sequence"],
            [
                "manual_plan_feedback.id",
                "manual_plan_feedback.plan_id",
                "manual_plan_feedback.workspace_id",
                "manual_plan_feedback.sequence",
            ],
            name="fk_manual_plan_risk_feedback_fact",
        ),
        ForeignKeyConstraint(
            ["resolution_id", "plan_id", "workspace_id"],
            [
                "manual_plan_commitment_resolutions.id",
                "manual_plan_commitment_resolutions.plan_id",
                "manual_plan_commitment_resolutions.workspace_id",
            ],
            name="fk_manual_plan_risk_feedback_resolution",
        ),
        Index("ix_manual_plan_risk_feedback_open", "plan_id", "resolved_at"),
    )
    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("manual_plans.id", name="fk_manual_plan_risk_feedback_plan"),
        nullable=False,
    )
    feedback_id: Mapped[UUID] = mapped_column(
        ForeignKey("manual_plan_feedback.id", name="fk_manual_plan_risk_feedback_feedback"),
        nullable=False,
    )
    feedback_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))


# 占用处理追加记录；kind 只有未执行/无挂单声明或引用承接新资料两类。
class ManualPlanCommitmentResolutionRecord(Base):
    __tablename__ = "manual_plan_commitment_resolutions"
    __table_args__ = (
        CheckConstraint(f"kind IN ({_RESOLUTION_KINDS})", name="ck_manual_plan_resolution_kind"),
        CheckConstraint("pool_generation >= 0", name="ck_manual_plan_resolution_generation"),
        CheckConstraint(
            "char_length(request_sha256) = 64",
            name="ck_manual_plan_resolution_request_sha",
        ),
        CheckConstraint(
            "new_profile_sha256 IS NULL OR char_length(new_profile_sha256) = 64",
            name="ck_manual_plan_resolution_profile_sha",
        ),
        CheckConstraint(
            "(kind = 'unexecuted_no_orders' AND new_profile_version_id IS NULL "
            "AND execution_feedback_id IS NULL AND clarified_feedback_id IS NULL) OR "
            "(kind = 'carried_by_declared_exposure' AND new_profile_version_id IS NOT NULL "
            "AND execution_feedback_id IS NULL) OR "
            "(kind = 'closed_after_execution' AND new_profile_version_id IS NULL "
            "AND execution_feedback_id IS NOT NULL)",
            name="ck_manual_plan_resolution_shape",
        ),
        UniqueConstraint(
            "workspace_id",
            "request_id",
            name="uq_manual_plan_resolution_request",
        ),
        UniqueConstraint(
            "plan_id",
            "sequence",
            name="uq_manual_plan_resolutions_sequence",
        ),
        CheckConstraint("sequence >= 1", name="ck_manual_plan_resolution_sequence"),
        UniqueConstraint(
            "id",
            "kind",
            "commitment_id",
            "plan_id",
            "pool_id",
            name="uq_manual_plan_resolutions_link",
        ),
        UniqueConstraint(
            "id",
            "plan_id",
            "workspace_id",
            name="uq_manual_plan_resolutions_workspace_link",
        ),
        ForeignKeyConstraint(
            ["execution_feedback_id", "plan_id", "workspace_id"],
            [
                "manual_plan_feedback.id",
                "manual_plan_feedback.plan_id",
                "manual_plan_feedback.workspace_id",
            ],
            name="fk_manual_plan_resolutions_feedback",
        ),
        ForeignKeyConstraint(
            ["clarified_feedback_id", "plan_id", "workspace_id"],
            [
                "manual_plan_feedback.id",
                "manual_plan_feedback.plan_id",
                "manual_plan_feedback.workspace_id",
            ],
            name="fk_manual_plan_resolutions_clarified_feedback",
        ),
        Index(
            "ix_manual_plan_resolutions_plan_created",
            "workspace_id",
            "plan_id",
            "created_at",
        ),
    )
    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    pool_id: Mapped[UUID] = mapped_column(
        ForeignKey("planning_pools.id", name="fk_manual_plan_resolutions_pool"),
        nullable=False,
    )
    commitment_id: Mapped[UUID] = mapped_column(
        ForeignKey("manual_plan_commitments.id", name="fk_manual_plan_resolutions_commitment"),
        nullable=False,
    )
    plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("manual_plans.id", name="fk_manual_plan_resolutions_plan"),
        nullable=False,
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    request_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    request_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    user_statement: Mapped[str] = mapped_column(String(2000), nullable=False)
    pool_generation: Mapped[int] = mapped_column(Integer, nullable=False)
    new_profile_version_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    new_profile_sha256: Mapped[str | None] = mapped_column(String(64))
    execution_feedback_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    clarified_feedback_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    declared_clarified_feedback_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(PostgreSQLUUID(as_uuid=True)), nullable=False, server_default=text("'{}'::uuid[]")
    )
    declared_corrected_feedback_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(PostgreSQLUUID(as_uuid=True)), nullable=False, server_default=text("'{}'::uuid[]")
    )
    declared_settled_feedback_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(PostgreSQLUUID(as_uuid=True)), nullable=False, server_default=text("'{}'::uuid[]")
    )
    remaining_risk: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# 同一处理可显式澄清多条旧未知反馈；join 表保留全部关联与审计顺序。
class ManualPlanResolutionClarificationRecord(Base):
    __tablename__ = "manual_plan_resolution_clarifications"
    __table_args__ = (
        CheckConstraint(
            "relation_kind IN ('clarified', 'corrected')",
            name="ck_manual_plan_resolution_clarification_kind",
        ),
        UniqueConstraint(
            "resolution_id",
            "feedback_id",
            name="uq_manual_plan_resolution_clarification",
        ),
        ForeignKeyConstraint(
            ["resolution_id", "plan_id", "workspace_id"],
            [
                "manual_plan_commitment_resolutions.id",
                "manual_plan_commitment_resolutions.plan_id",
                "manual_plan_commitment_resolutions.workspace_id",
            ],
            name="fk_manual_plan_resolution_clarification_resolution",
        ),
        ForeignKeyConstraint(
            ["feedback_id", "plan_id", "workspace_id"],
            [
                "manual_plan_feedback.id",
                "manual_plan_feedback.plan_id",
                "manual_plan_feedback.workspace_id",
            ],
            name="fk_manual_plan_resolution_clarification_feedback",
        ),
        Index(
            "ix_manual_plan_resolution_clarification_feedback",
            "workspace_id",
            "feedback_id",
        ),
    )
    id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    resolution_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    feedback_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    relation_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    plan_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    workspace_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


__all__ = [
    "ManualPlanAdoptionRecord",
    "ManualPlanCheckRecord",
    "ManualPlanCommitmentRecord",
    "ManualPlanCommitmentResolutionRecord",
    "ManualPlanFeedbackRecord",
    "ManualPlanRecord",
    "ManualPlanResolutionClarificationRecord",
    "ManualPlanRiskFeedbackRecord",
    "ManualPlanVersionRecord",
]
