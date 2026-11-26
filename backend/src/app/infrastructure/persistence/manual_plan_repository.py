# T13 手动计划 PostgreSQL 仓储：不可变计划/检查版本、AP-01 采纳、单池占用、
# 用户执行反馈和占用处理。采纳只由片段协调器在同一事务调用，仓储本身不提交业务终态。
# 锁顺序：资金池 -> 任务/片段 -> 交互/计划；反馈/处理不持有任务锁后再取池锁。
# 本模块不访问模型、私有账户、交易所订单或真实资金，只处理合成/用户声明的本地资料。
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from typing import cast
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from pydantic import JsonValue, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent_runs.contracts import RunInput
from app.agent_runs.interactions import InteractionStatus
from app.agent_runs.segments import (
    RunFence,
    SegmentStatus,
    graph_namespace,
)
from app.infrastructure.persistence.agent_segment_repository import read_database_now
from app.infrastructure.persistence.models.agent_interactions import (
    AgentInteractionFeedbackRecord,
    AgentInteractionRecord,
)
from app.infrastructure.persistence.models.agent_runs import (
    AgentArtifactRecord,
    AgentRunRecord,
    AgentRunRevisionRecord,
)
from app.infrastructure.persistence.models.agent_segments import AgentSegmentRecord
from app.infrastructure.persistence.models.manual_plans import (
    ManualPlanAdoptionRecord,
    ManualPlanCheckRecord,
    ManualPlanCommitmentRecord,
    ManualPlanCommitmentResolutionRecord,
    ManualPlanFeedbackRecord,
    ManualPlanRecord,
    ManualPlanResolutionClarificationRecord,
    ManualPlanRiskFeedbackRecord,
    ManualPlanVersionRecord,
)
from app.infrastructure.persistence.models.planning_inputs import (
    PlanningCostRecord,
    PlanningPoolRecord,
    PlanningProfileRecord,
    PlanningRiskPolicyRecord,
    PlanningVenueRuleRecord,
)
from app.shared.agent_types import (
    ArtifactRef,
    JsonObject,
    VersionRef,
    parse_decimal_text,
    serialize_decimal_text,
    sha256_json,
)
from app.trade_planning.checklist import (
    expected_checklist_items,
    expected_exception_branches,
)
from app.trade_planning.commitments import (
    CommitmentResolution,
    CommitmentResolutionKind,
    CommitmentResolutionReceipt,
    CommitmentResolutionView,
)
from app.trade_planning.contracts import (
    CALCULATION_PRECISION,
    PLANNING_CHECK_NAMES,
    ManualChecklist,
    ManualPlanView,
    ManualTradePlan,
    PlanAdoption,
    PlanCommitment,
    PlanCommitmentState,
    PlanReadiness,
    ValidationCheck,
)
from app.trade_planning.feedback import (
    ExecutionFeedback,
    PlanningFeedbackReceipt,
    calculate_net_profit,
)
from app.trade_planning.inputs import (
    CostAssumptions,
    PlanningProfileSnapshot,
    PlanningRefs,
    PlanningRiskPolicy,
    VenueRuleSnapshot,
)
from app.trade_planning.ports import (
    ManualPlanConflictError,
    ManualPlanFenceError,
    ManualPlanNotFoundError,
    ManualPlanStorageError,
)
from app.trade_planning.readiness import derive_readiness

_ADOPTION_ACTIONS = frozenset({"adopt_manual_plan", "adopt_revised_plan"})
# 内部重验标记类型；与公开业务产物隔离，不出现在 list_business_artifacts 投影中。
_REVALIDATION_RESULT_TYPE = "revalidation_result"
_OCCUPYING_STATES = (
    PlanCommitmentState.ACTIVE.value,
    PlanCommitmentState.UNRESOLVED.value,
)


@dataclass(frozen=True)
class AdoptionApplication:
    # 成功时 reason=None；失败只返回稳定安全原因，不抛财务正文或异常栈给事件。
    reason: str | None
    plan_id: UUID | None
    interaction_id: UUID


# 计划/占用/反馈仓储；clock 只用于业务时间，租约合法性仍以数据库 clock_timestamp 为准。
class SqlAlchemyManualPlanRepository:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._factory = session_factory
        self._clock = clock or (lambda: datetime.now(UTC))

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("manual plan clock must be timezone-aware")
        return value

    # 只允许合法租约片段写计划版本；不信任调用方传入的 owner/epoch。
    async def stage(
        self,
        fence: RunFence,
        plan: ManualTradePlan,
        checklist: ManualChecklist,
        checks: tuple[ValidationCheck, ...],
    ) -> ArtifactRef:
        return await self._stage(
            fence,
            plan,
            checklist,
            checks,
            revalidation=False,
        )

    # 重验写入与幂等标记在同一事务：标记先于版本结果返回，coordinator 因迟到留言
    # 重排同一 run 后可复用已持久化版本，不会再次取价或追加第二个检查版本。
    async def stage_revalidation(
        self,
        fence: RunFence,
        plan: ManualTradePlan,
        checklist: ManualChecklist,
        checks: tuple[ValidationCheck, ...],
    ) -> ArtifactRef:
        return await self._stage(
            fence,
            plan,
            checklist,
            checks,
            revalidation=True,
        )

    async def _stage(
        self,
        fence: RunFence,
        plan: ManualTradePlan,
        checklist: ManualChecklist,
        checks: tuple[ValidationCheck, ...],
        *,
        revalidation: bool,
    ) -> ArtifactRef:
        _validate_content(plan, checklist, checks)
        now = self._now()
        try:
            async with self._factory() as session, session.begin():
                await _require_live_fence(session, fence)
                if revalidation:
                    marker_ref = await _load_revalidation_marker(
                        session,
                        fence,
                        expected_plan_id=plan.plan_id,
                    )
                    if marker_ref is not None:
                        return marker_ref
                pool = await session.scalar(
                    select(PlanningPoolRecord).where(
                        PlanningPoolRecord.id == plan.pool_id,
                        PlanningPoolRecord.workspace_id == fence.workspace_id,
                    )
                )
                if pool is None or pool.generation < plan.pool_generation:
                    raise ManualPlanConflictError(
                        "计划资金池代次无效",
                        code="manual_plan_integrity_violation",
                    )
                await _verify_source_versions(session, fence.workspace_id, plan)
                row = await session.scalar(
                    select(ManualPlanRecord)
                    .where(ManualPlanRecord.id == plan.plan_id)
                    .with_for_update()
                )
                if row is None:
                    row = ManualPlanRecord(
                        id=plan.plan_id,
                        workspace_id=fence.workspace_id,
                        pool_id=plan.pool_id,
                        pool_generation=plan.pool_generation,
                        venue=plan.product.venue,
                        symbol=plan.product.symbol,
                        settlement=plan.product.settlement,
                        kind=plan.product.kind,
                        strategy_version_id=plan.strategy_ref.version_id,
                        strategy_sha256=plan.strategy_ref.sha256,
                        material_hash=plan.material_hash,
                        candidate_id=plan.candidate.candidate_id,
                        created_at=now,
                    )
                    session.add(row)
                    await session.flush()
                else:
                    _verify_plan_row(row, fence.workspace_id, plan)
                previous = await session.scalar(
                    select(ManualPlanVersionRecord)
                    .where(ManualPlanVersionRecord.plan_id == plan.plan_id)
                    .order_by(ManualPlanVersionRecord.version.desc())
                    .limit(1)
                )
                if previous is not None:
                    previous_plan, previous_checklist, _ = _stored_payload(previous.document)
                    if previous_plan.model_dump(mode="json", by_alias=False) != plan.model_dump(
                        mode="json", by_alias=False
                    ):
                        raise ManualPlanConflictError(
                            "同一 plan_id 的计划正文不可变",
                            code="manual_plan_body_immutable",
                        )
                    excluded = {"material_hash", "checks", "blocking_checks"}
                    if previous_checklist.model_dump(
                        mode="json", by_alias=False, exclude=excluded
                    ) != checklist.model_dump(mode="json", by_alias=False, exclude=excluded):
                        raise ManualPlanConflictError(
                            "同一 plan_id 的人工操作参数不可变",
                            code="manual_plan_checklist_immutable",
                        )
                document, digest = _document(plan, checklist, checks)
                existing = await session.scalar(
                    select(ManualPlanVersionRecord).where(
                        ManualPlanVersionRecord.plan_id == plan.plan_id,
                        ManualPlanVersionRecord.sha256 == digest,
                    )
                )
                if existing is not None:
                    ref = ArtifactRef(artifact_id=existing.id, sha256=existing.sha256)
                    if revalidation:
                        await _write_revalidation_marker(session, fence, ref, now)
                    return ref
                current_version = await session.scalar(
                    select(func.max(ManualPlanVersionRecord.version)).where(
                        ManualPlanVersionRecord.plan_id == plan.plan_id
                    )
                )
                version_id = uuid4()
                version = (current_version or 0) + 1
                session.add(
                    ManualPlanVersionRecord(
                        id=version_id,
                        plan_id=plan.plan_id,
                        workspace_id=fence.workspace_id,
                        version=version,
                        document=document,
                        sha256=digest,
                        created_at=now,
                    )
                )
                # 检查行有版本外键；显式 flush 保证先写版本，不依赖隐式排序。
                await session.flush()
                for check in checks:
                    session.add(
                        ManualPlanCheckRecord(
                            plan_version_id=version_id,
                            name=check.name,
                            required=check.required,
                            status=check.status.value,
                            basis=check.basis.value,
                            source=check.source,
                            time=check.time,
                            material_hash=check.material_hash,
                            expires_at=check.expires_at,
                            reason_code=check.reason_code,
                        )
                    )
                ref = ArtifactRef(artifact_id=version_id, sha256=digest)
                if revalidation:
                    await _write_revalidation_marker(session, fence, ref, now)
                return ref
        except (ManualPlanFenceError, ManualPlanConflictError):
            raise
        except IntegrityError:
            raise ManualPlanConflictError(
                "手动计划版本冲突",
                code="manual_plan_conflict",
            ) from None
        except (ValidationError, ValueError, TypeError) as error:
            raise ManualPlanConflictError(
                "手动计划内容校验失败",
                code="manual_plan_integrity_violation",
            ) from error
        except SQLAlchemyError:
            raise ManualPlanStorageError() from None

    # 读取同一重验 run/revision 已持久化的版本引用；无标记返回 None，由调用方执行首次重验。
    # 标记内容只含计划版本引用，不复制检查正文或财务值。
    async def load_revalidation_result(
        self,
        fence: RunFence,
        *,
        expected_plan_id: UUID | None = None,
    ) -> ArtifactRef | None:
        try:
            async with self._factory() as session:
                return await _load_revalidation_marker(
                    session,
                    fence,
                    expected_plan_id=expected_plan_id,
                )
        except (ManualPlanConflictError, ManualPlanStorageError):
            raise
        except SQLAlchemyError:
            raise ManualPlanStorageError() from None

    # 读取最新版本及服务器时刻派生的可实施状态；跨工作台按不存在处理。
    async def read(self, workspace_id: UUID, plan_id: UUID) -> ManualPlanView | None:
        try:
            async with self._factory() as session:
                plan = await session.scalar(
                    select(ManualPlanRecord).where(
                        ManualPlanRecord.id == plan_id,
                        ManualPlanRecord.workspace_id == workspace_id,
                    )
                )
                if plan is None:
                    return None
                version = await session.scalar(
                    select(ManualPlanVersionRecord)
                    .where(
                        ManualPlanVersionRecord.plan_id == plan_id,
                        ManualPlanVersionRecord.workspace_id == workspace_id,
                    )
                    .order_by(ManualPlanVersionRecord.version.desc())
                    .limit(1)
                )
                if version is None:
                    return None
                return await self._view(session, plan, version)
        except (ManualPlanConflictError, ManualPlanStorageError):
            raise
        except (ValidationError, ValueError, TypeError) as error:
            raise ManualPlanStorageError("手动计划读取校验失败") from error
        except SQLAlchemyError:
            raise ManualPlanStorageError() from None

    # 重验读取精确版本，避免用较新的检查覆盖已审材料但仍在读取旧 ref 时产生歧义。
    async def read_version(
        self,
        workspace_id: UUID,
        plan_ref: ArtifactRef,
    ) -> ManualPlanView | None:
        try:
            async with self._factory() as session:
                version = await session.scalar(
                    select(ManualPlanVersionRecord).where(
                        ManualPlanVersionRecord.id == plan_ref.artifact_id,
                        ManualPlanVersionRecord.workspace_id == workspace_id,
                    )
                )
                if version is None or version.sha256 != plan_ref.sha256:
                    return None
                plan = await session.scalar(
                    select(ManualPlanRecord).where(
                        ManualPlanRecord.id == version.plan_id,
                        ManualPlanRecord.workspace_id == workspace_id,
                    )
                )
                if plan is None:
                    return None
                return await self._view(session, plan, version)
        except (ManualPlanConflictError, ManualPlanStorageError):
            raise
        except (ValidationError, ValueError, TypeError) as error:
            raise ManualPlanStorageError("手动计划版本读取校验失败") from error
        except SQLAlchemyError:
            raise ManualPlanStorageError() from None

    async def _view(
        self,
        session: AsyncSession,
        plan_row: ManualPlanRecord,
        version: ManualPlanVersionRecord,
    ) -> ManualPlanView:
        plan, checklist, checks = _stored_payload(version.document)
        await _verify_check_rows(session, version.id, checks)
        if (
            version.plan_id != plan_row.id
            or plan.plan_id != plan_row.id
            or version.workspace_id != plan_row.workspace_id
            or version.sha256 != sha256_json(cast(JsonValue, version.document))
        ):
            raise ManualPlanStorageError("手动计划版本指纹或归属校验失败")
        ownership = await session.get(PlanningPoolRecord, plan.pool_id)
        if ownership is None:
            raise ManualPlanStorageError("手动计划资金池不存在")
        adoption_row = await session.scalar(
            select(ManualPlanAdoptionRecord).where(
                ManualPlanAdoptionRecord.plan_id == plan.plan_id,
                ManualPlanAdoptionRecord.workspace_id == plan_row.workspace_id,
            )
        )
        commitment_row = await session.scalar(
            select(ManualPlanCommitmentRecord).where(
                ManualPlanCommitmentRecord.plan_id == plan.plan_id,
                ManualPlanCommitmentRecord.workspace_id == plan_row.workspace_id,
            )
        )
        adoption = None if adoption_row is None else await _adoption_from_row(session, adoption_row)
        commitment = (
            None if commitment_row is None else await _commitment_from_row(session, commitment_row)
        )
        now = self._now()
        latest_version = await session.scalar(
            select(func.max(ManualPlanVersionRecord.version)).where(
                ManualPlanVersionRecord.plan_id == plan.plan_id
            )
        )
        current_refs = await _current_refs(session, plan_row.workspace_id, plan)
        readiness = derive_readiness(
            plan,
            checks,
            now=now,
            pool_generation=ownership.generation,
            adoption=adoption,
            commitment=commitment,
            current_refs=current_refs,
        )
        if version.version != latest_version:
            # 历史版本只供追溯；最新核验失败后旧绿色标记不得继续可实施。
            readiness = PlanReadiness.EXPIRED
        elif current_refs is None and readiness in {
            PlanReadiness.READY_FOR_REVIEW,
            PlanReadiness.READY_FOR_MANUAL_EXECUTION,
        }:
            readiness = PlanReadiness.NEEDS_REVALIDATION
        checked_at = max(
            (check.time for check in checks if check.time is not None),
            default=None,
        )
        return ManualPlanView(
            plan=plan,
            plan_ref=ArtifactRef(artifact_id=version.id, sha256=version.sha256),
            checklist=checklist,
            checks=checks,
            adoption=adoption,
            commitment=commitment,
            readiness=readiness,
            server_now=now,
            pool_generation=ownership.generation,
            checked_at=checked_at,
            expires_at=plan.expires_at,
        )

    # 记录用户报告的执行反馈：同键幂等、代次 CAS、未知/部分成交保留占用。
    async def record_feedback(
        self,
        workspace_id: UUID,
        feedback: ExecutionFeedback,
    ) -> PlanningFeedbackReceipt:
        payload = cast(JsonObject, feedback.model_dump(mode="json", by_alias=False))
        request_sha = sha256_json(cast(JsonValue, payload))
        try:
            async with self._factory() as session, session.begin():
                replay = await session.scalar(
                    select(ManualPlanFeedbackRecord).where(
                        ManualPlanFeedbackRecord.workspace_id == workspace_id,
                        ManualPlanFeedbackRecord.request_id == feedback.request_id,
                    )
                )
                if replay is not None:
                    version = await session.get(ManualPlanVersionRecord, replay.plan_version_id)
                    if (
                        version is None
                        or replay.request_sha256 != request_sha
                        or version.id != feedback.plan_ref.artifact_id
                    ):
                        raise ManualPlanConflictError(
                            "同一反馈请求键对应不同内容",
                            code="manual_plan_request_conflict",
                        )
                    return _feedback_receipt(replay, version.sha256)

                version = await session.scalar(
                    select(ManualPlanVersionRecord).where(
                        ManualPlanVersionRecord.id == feedback.plan_ref.artifact_id,
                        ManualPlanVersionRecord.workspace_id == workspace_id,
                    )
                )
                if version is None or version.sha256 != feedback.plan_ref.sha256:
                    raise ManualPlanNotFoundError("反馈关联的计划版本不存在")
                plan_row = await session.scalar(
                    select(ManualPlanRecord).where(
                        ManualPlanRecord.id == version.plan_id,
                        ManualPlanRecord.workspace_id == workspace_id,
                    )
                )
                if plan_row is None:
                    raise ManualPlanNotFoundError("反馈关联的计划不存在")
                pool = await session.scalar(
                    select(PlanningPoolRecord)
                    .where(PlanningPoolRecord.id == plan_row.pool_id)
                    .with_for_update()
                )
                if pool is None:
                    raise ManualPlanNotFoundError("反馈关联的资金池不存在")
                now = self._now()
                replay_locked = await session.scalar(
                    select(ManualPlanFeedbackRecord).where(
                        ManualPlanFeedbackRecord.workspace_id == workspace_id,
                        ManualPlanFeedbackRecord.request_id == feedback.request_id,
                    )
                )
                if replay_locked is not None:
                    if (
                        replay_locked.request_sha256 != request_sha
                        or replay_locked.plan_version_id != version.id
                    ):
                        raise ManualPlanConflictError(
                            "同一反馈请求键对应不同内容",
                            code="manual_plan_request_conflict",
                        )
                    return _feedback_receipt(replay_locked, version.sha256)
                if pool.generation != feedback.expected_pool_generation:
                    raise ManualPlanConflictError(
                        "资金池代次已变化，请重新读取计划",
                        code="planning_generation_conflict",
                    )
                commitment = await session.scalar(
                    select(ManualPlanCommitmentRecord)
                    .where(ManualPlanCommitmentRecord.plan_id == plan_row.id)
                    .with_for_update()
                )
                if commitment is None:
                    raise ManualPlanConflictError(
                        "只有已采纳计划可以记录执行反馈",
                        code="plan_not_adopted",
                    )
                plan, _, _ = _stored_payload(version.document)
                if version.plan_id != plan.plan_id:
                    raise ManualPlanConflictError(
                        "反馈计划版本归属不一致",
                        code="manual_plan_integrity_violation",
                    )
                net_profit = calculate_net_profit(
                    feedback,
                    plan.candidate.direction,
                    contract_multiplier=plan.contract_multiplier,
                )
                partial = feedback.is_partial
                remaining = _remaining_risk(feedback, net_profit)
                feedback_id = uuid4()
                previous_sequence = await session.scalar(
                    select(func.max(ManualPlanFeedbackRecord.sequence)).where(
                        ManualPlanFeedbackRecord.plan_id == plan_row.id
                    )
                )
                feedback_sequence = (previous_sequence or 0) + 1
                new_generation = pool.generation + 1
                session.add(
                    ManualPlanFeedbackRecord(
                        id=feedback_id,
                        workspace_id=workspace_id,
                        plan_id=plan_row.id,
                        plan_version_id=version.id,
                        sequence=feedback_sequence,
                        request_id=feedback.request_id,
                        request_sha256=request_sha,
                        expected_pool_generation=feedback.expected_pool_generation,
                        document=payload,
                        executed=feedback.executed,
                        net_profit=(
                            None if net_profit is None else serialize_decimal_text(net_profit)
                        ),
                        partial_fill=partial,
                        remaining_risk_retained=remaining,
                        pool_generation=new_generation,
                        source_type="user_reported",
                        created_at=now,
                    )
                )
                # 先落反馈事实，后更新占用；触发器/外键可在同一事务看到真实 sequence。
                await session.flush()
                original_state = commitment.state
                risk_new = remaining or (
                    original_state == PlanCommitmentState.RELEASED_UNEXECUTED.value
                    and feedback.executed is not False
                )
                if risk_new:
                    session.add(
                        ManualPlanRiskFeedbackRecord(
                            id=uuid4(),
                            workspace_id=workspace_id,
                            plan_id=plan_row.id,
                            feedback_id=feedback_id,
                            feedback_sequence=feedback_sequence,
                            created_at=now,
                            resolved_at=None,
                            resolution_id=None,
                        )
                    )
                    await session.flush()
                if (
                    original_state
                    in {
                        PlanCommitmentState.RELEASED_UNEXECUTED.value,
                        PlanCommitmentState.RESOLVED_AFTER_EXECUTION.value,
                    }
                    and feedback.executed is not False
                    and remaining
                ):
                    other = await session.scalar(
                        select(ManualPlanCommitmentRecord)
                        .where(
                            ManualPlanCommitmentRecord.pool_id == pool.id,
                            ManualPlanCommitmentRecord.plan_id != plan_row.id,
                            ManualPlanCommitmentRecord.state.in_(_OCCUPYING_STATES),
                        )
                        .with_for_update()
                    )
                    if other is None:
                        commitment.state = PlanCommitmentState.UNRESOLVED.value
                        commitment.risk_hold = True
                        commitment.risk_hold_feedback_id = feedback_id
                        commitment.risk_hold_feedback_sequence = feedback_sequence
                        commitment.resolved_at = None
                        commitment.resolution_id = None
                        commitment.resolution_kind = None
                        commitment.updated_at = now
                    elif other.state == PlanCommitmentState.ACTIVE.value:
                        other.state = PlanCommitmentState.UNRESOLVED.value
                        other.updated_at = now
                if (
                    commitment.state == PlanCommitmentState.ACTIVE.value
                    and feedback.executed is not False
                ):
                    commitment.state = PlanCommitmentState.UNRESOLVED.value
                    commitment.updated_at = now
                if risk_new:
                    commitment.risk_hold = True
                    commitment.risk_hold_feedback_id = feedback_id
                    commitment.risk_hold_feedback_sequence = feedback_sequence
                pool.generation = new_generation
                pool.updated_at = now
                return PlanningFeedbackReceipt(
                    request_id=feedback.request_id,
                    feedback_id=feedback_id,
                    plan_id=plan_row.id,
                    plan_ref=ArtifactRef(artifact_id=version.id, sha256=version.sha256),
                    executed=feedback.executed,
                    net_profit=net_profit,
                    partial_fill=partial,
                    remaining_risk_retained=remaining,
                    pool_generation=new_generation,
                    recorded_at=now,
                )
        except (
            ManualPlanConflictError,
            ManualPlanNotFoundError,
            ManualPlanStorageError,
        ):
            raise
        except IntegrityError:
            raise ManualPlanConflictError(
                "反馈请求并发冲突",
                code="manual_plan_request_conflict",
            ) from None
        except (ValidationError, ValueError, TypeError) as error:
            raise ManualPlanConflictError(
                "反馈内容校验失败",
                code="manual_plan_integrity_violation",
            ) from error
        except SQLAlchemyError:
            raise ManualPlanStorageError() from None

    # 读取本地占用处理历史；只返回用户声明与当前占用状态，不复制完整财务计划。
    async def list_commitment_resolutions(
        self,
        workspace_id: UUID,
        plan_id: UUID,
    ) -> tuple[CommitmentResolutionView, ...]:
        try:
            async with self._factory() as session:
                owned = await session.scalar(
                    select(ManualPlanRecord.id).where(
                        ManualPlanRecord.id == plan_id,
                        ManualPlanRecord.workspace_id == workspace_id,
                    )
                )
                if owned is None:
                    raise ManualPlanNotFoundError("手动计划不存在")
                rows = list(
                    (
                        await session.execute(
                            select(
                                ManualPlanCommitmentResolutionRecord,
                                ManualPlanCommitmentRecord.state,
                            )
                            .join(
                                ManualPlanCommitmentRecord,
                                ManualPlanCommitmentRecord.id
                                == ManualPlanCommitmentResolutionRecord.commitment_id,
                            )
                            .where(
                                ManualPlanCommitmentResolutionRecord.workspace_id == workspace_id,
                                ManualPlanCommitmentResolutionRecord.plan_id == plan_id,
                            )
                            .order_by(ManualPlanCommitmentResolutionRecord.sequence)
                        )
                    ).all()
                )
                return tuple(
                    CommitmentResolutionView(
                        request_id=resolution.request_id,
                        plan_id=resolution.plan_id,
                        commitment_id=resolution.commitment_id,
                        kind=CommitmentResolutionKind(resolution.kind),
                        state=PlanCommitmentState(state),
                        pool_generation=resolution.pool_generation,
                        remaining_risk=resolution.remaining_risk,
                        recorded_at=resolution.created_at,
                        user_statement=resolution.user_statement,
                    )
                    for resolution, state in rows
                )
        except (ManualPlanNotFoundError, ManualPlanStorageError):
            raise
        except (ValidationError, ValueError, TypeError) as error:
            raise ManualPlanStorageError("占用处理历史读取校验失败") from error
        except SQLAlchemyError:
            raise ManualPlanStorageError() from None

    async def list_feedback(
        self,
        workspace_id: UUID,
        plan_id: UUID,
    ) -> tuple[ExecutionFeedback, ...]:
        try:
            async with self._factory() as session:
                rows = list(
                    (
                        await session.scalars(
                            select(ManualPlanFeedbackRecord)
                            .where(
                                ManualPlanFeedbackRecord.workspace_id == workspace_id,
                                ManualPlanFeedbackRecord.plan_id == plan_id,
                            )
                            .order_by(ManualPlanFeedbackRecord.sequence)
                        )
                    ).all()
                )
                return tuple(ExecutionFeedback.model_validate(row.document) for row in rows)
        except (ValidationError, ValueError, TypeError) as error:
            raise ManualPlanStorageError("反馈历史读取校验失败") from error
        except SQLAlchemyError:
            raise ManualPlanStorageError() from None

    # 处理本地占用：只有明确未执行/无挂单声明或最新完整资料承接两种路径。
    async def resolve_commitment(
        self,
        workspace_id: UUID,
        resolution: CommitmentResolution,
    ) -> CommitmentResolutionReceipt:
        payload = cast(JsonObject, resolution.model_dump(mode="json", by_alias=False))
        request_sha = sha256_json(cast(JsonValue, payload))
        try:
            async with self._factory() as session, session.begin():
                replay = await session.scalar(
                    select(ManualPlanCommitmentResolutionRecord).where(
                        ManualPlanCommitmentResolutionRecord.workspace_id == workspace_id,
                        ManualPlanCommitmentResolutionRecord.request_id == resolution.request_id,
                    )
                )
                if replay is not None:
                    if replay.request_sha256 != request_sha or replay.kind != resolution.kind.value:
                        raise ManualPlanConflictError(
                            "同一占用处理请求键对应不同内容",
                            code="manual_plan_request_conflict",
                        )
                    return _resolution_receipt(replay)
                version = await session.scalar(
                    select(ManualPlanVersionRecord).where(
                        ManualPlanVersionRecord.id == resolution.plan_ref.artifact_id,
                        ManualPlanVersionRecord.workspace_id == workspace_id,
                    )
                )
                if version is None or version.sha256 != resolution.plan_ref.sha256:
                    raise ManualPlanNotFoundError("占用处理关联的计划版本不存在")
                plan_row = await session.scalar(
                    select(ManualPlanRecord).where(
                        ManualPlanRecord.id == version.plan_id,
                        ManualPlanRecord.workspace_id == workspace_id,
                    )
                )
                if plan_row is None:
                    raise ManualPlanNotFoundError("占用处理关联的计划不存在")
                pool = await session.scalar(
                    select(PlanningPoolRecord)
                    .where(PlanningPoolRecord.id == plan_row.pool_id)
                    .with_for_update()
                )
                if pool is None:
                    raise ManualPlanNotFoundError("占用处理关联的资金池不存在")
                now = self._now()
                replay_locked = await session.scalar(
                    select(ManualPlanCommitmentResolutionRecord).where(
                        ManualPlanCommitmentResolutionRecord.workspace_id == workspace_id,
                        ManualPlanCommitmentResolutionRecord.request_id == resolution.request_id,
                    )
                )
                if replay_locked is not None:
                    if (
                        replay_locked.request_sha256 != request_sha
                        or replay_locked.kind != resolution.kind.value
                    ):
                        raise ManualPlanConflictError(
                            "同一占用处理请求键对应不同内容",
                            code="manual_plan_request_conflict",
                        )
                    return _resolution_receipt(replay_locked)
                if pool.generation != resolution.expected_pool_generation:
                    raise ManualPlanConflictError(
                        "资金池代次已变化，请重新读取计划",
                        code="planning_generation_conflict",
                    )
                commitment = await session.scalar(
                    select(ManualPlanCommitmentRecord)
                    .where(ManualPlanCommitmentRecord.plan_id == plan_row.id)
                    .with_for_update()
                )
                if commitment is None:
                    raise ManualPlanNotFoundError("计划没有本地占用记录")
                existing_resolution = await _matching_resolution(
                    session,
                    workspace_id=workspace_id,
                    plan_id=plan_row.id,
                    resolution=resolution,
                )
                if existing_resolution is not None:
                    raise ManualPlanConflictError(
                        "同一处理依据已应用，不能重复推进代次",
                        code="plan_commitment_resolved",
                    )
                occupying = commitment.state in _OCCUPYING_STATES
                if not occupying:
                    if resolution.kind is CommitmentResolutionKind.UNEXECUTED_NO_ORDERS:
                        if not commitment.risk_hold:
                            raise ManualPlanConflictError(
                                "占用已处理，不能重复或反向处理",
                                code="plan_commitment_resolved",
                            )
                        if await _has_executed_feedback(
                            session,
                            workspace_id=workspace_id,
                            plan_id=plan_row.id,
                        ):
                            raise ManualPlanConflictError(
                                "已有执行反馈，不能按未执行释放",
                                code="plan_risk_unreconciled",
                            )
                    if resolution.kind is CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE:
                        if not commitment.risk_hold:
                            raise ManualPlanConflictError(
                                "该非占用状态没有待协调风险",
                                code="plan_commitment_resolved",
                            )
                    elif not commitment.risk_hold:
                        raise ManualPlanConflictError(
                            "该终态已无待协调风险",
                            code="plan_commitment_resolved",
                        )
                risk_holds = list(
                    (
                        await session.scalars(
                            select(ManualPlanCommitmentRecord).where(
                                ManualPlanCommitmentRecord.pool_id == pool.id,
                                ManualPlanCommitmentRecord.plan_id != plan_row.id,
                                ManualPlanCommitmentRecord.risk_hold.is_(True),
                            )
                        )
                    ).all()
                )
                if resolution.kind is CommitmentResolutionKind.UNEXECUTED_NO_ORDERS:
                    if await _has_executed_feedback(
                        session,
                        workspace_id=workspace_id,
                        plan_id=plan_row.id,
                    ):
                        raise ManualPlanConflictError(
                            "已有执行反馈，不能按未执行释放",
                            code="plan_risk_unreconciled",
                        )
                    # 历史非占槽计划可在自身 hold 上逐一澄清；当前占槽计划
                    # 即使刚收到未知反馈，只要池内还有其他风险，就不能借此
                    # 提前释放当前槽位。
                    if risk_holds and (not commitment.risk_hold or occupying):
                        raise ManualPlanConflictError(
                            "资金池仍有未协调的迟到执行风险",
                            code="plan_risk_unreconciled",
                        )
                latest_version_id = await session.scalar(
                    select(ManualPlanVersionRecord.id)
                    .where(ManualPlanVersionRecord.plan_id == plan_row.id)
                    .order_by(ManualPlanVersionRecord.version.desc())
                    .limit(1)
                )
                if version.id not in {commitment.plan_version_id, latest_version_id}:
                    raise ManualPlanConflictError(
                        "占用处理必须绑定已采纳或当前计划版本",
                        code="plan_commitment_version_mismatch",
                    )
                plan, _, _ = _stored_payload(version.document)
                if version.plan_id != plan.plan_id:
                    raise ManualPlanConflictError(
                        "占用处理计划版本归属不一致",
                        code="manual_plan_integrity_violation",
                    )
                new_profile_ref = resolution.new_profile_ref
                clarified_feedback_ids = resolution.effective_clarified_feedback_ids()
                corrected_feedback_ids = resolution.effective_corrected_feedback_ids()
                risk_feedback_ids: tuple[UUID, ...] | None = None
                if resolution.kind is CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE:
                    await _validate_carryover(
                        session,
                        workspace_id=workspace_id,
                        plan_row=plan_row,
                        ref=new_profile_ref,
                        plan_notional=plan.notional,
                        now=now,
                        clarified_feedback_ids=clarified_feedback_ids,
                        corrected_feedback_ids=corrected_feedback_ids,
                    )
                elif resolution.kind is CommitmentResolutionKind.CLOSED_AFTER_EXECUTION:
                    risk_feedback_ids = await _validate_closed_feedback(
                        session,
                        workspace_id=workspace_id,
                        plan_id=plan_row.id,
                        feedback_id=resolution.execution_feedback_id,
                        clarified_feedback_ids=clarified_feedback_ids,
                        corrected_feedback_ids=corrected_feedback_ids,
                    )
                active_feedback_ids = set(
                    (
                        await session.scalars(
                            select(ManualPlanRiskFeedbackRecord.feedback_id).where(
                                ManualPlanRiskFeedbackRecord.plan_id == plan_row.id,
                                ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
                            )
                        )
                    ).all()
                )
                settled_feedback_ids = (
                    set(risk_feedback_ids or ())
                    if resolution.kind is CommitmentResolutionKind.CLOSED_AFTER_EXECUTION
                    else active_feedback_ids
                )
                resolution_remaining_risk = bool(active_feedback_ids - settled_feedback_ids)
                new_generation = pool.generation + 1
                resolution_id = uuid4()
                previous_resolution_sequence = await session.scalar(
                    select(func.max(ManualPlanCommitmentResolutionRecord.sequence)).where(
                        ManualPlanCommitmentResolutionRecord.plan_id == plan_row.id
                    )
                )
                session.add(
                    ManualPlanCommitmentResolutionRecord(
                        id=resolution_id,
                        sequence=(previous_resolution_sequence or 0) + 1,
                        workspace_id=workspace_id,
                        pool_id=pool.id,
                        commitment_id=commitment.id,
                        plan_id=plan_row.id,
                        request_id=resolution.request_id,
                        request_sha256=request_sha,
                        kind=resolution.kind.value,
                        user_statement=resolution.user_statement,
                        pool_generation=new_generation,
                        new_profile_version_id=(
                            None if new_profile_ref is None else new_profile_ref.version_id
                        ),
                        new_profile_sha256=(
                            None if new_profile_ref is None else new_profile_ref.sha256
                        ),
                        execution_feedback_id=(
                            resolution.execution_feedback_id
                            if resolution.kind is CommitmentResolutionKind.CLOSED_AFTER_EXECUTION
                            else None
                        ),
                        clarified_feedback_id=(
                            clarified_feedback_ids[0] if clarified_feedback_ids else None
                        ),
                        declared_clarified_feedback_ids=list(clarified_feedback_ids),
                        declared_corrected_feedback_ids=list(corrected_feedback_ids),
                        declared_settled_feedback_ids=list(settled_feedback_ids),
                        remaining_risk=resolution_remaining_risk,
                        created_at=now,
                    )
                )
                await session.flush()
                # 先结算风险行，再更新占用：数据库触发器需要在占用转终态
                # 时看到真实的剩余风险，防止 hold=false 与 open 行矛盾。
                await _resolve_risk_feedback(
                    session,
                    plan_id=plan_row.id,
                    resolution_id=resolution_id,
                    now=now,
                    feedback_ids=risk_feedback_ids,
                )
                remaining_risk = await session.scalar(
                    select(ManualPlanRiskFeedbackRecord)
                    .where(
                        ManualPlanRiskFeedbackRecord.plan_id == plan_row.id,
                        ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
                    )
                    .order_by(ManualPlanRiskFeedbackRecord.feedback_sequence.desc())
                    .limit(1)
                )
                if resolution.kind is CommitmentResolutionKind.UNEXECUTED_NO_ORDERS:
                    commitment.state = PlanCommitmentState.RELEASED_UNEXECUTED.value
                elif resolution.kind is CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE:
                    commitment.state = PlanCommitmentState.RESOLVED_TO_DECLARATION.value
                else:
                    commitment.state = PlanCommitmentState.RESOLVED_AFTER_EXECUTION.value
                commitment.resolved_at = now
                commitment.updated_at = now
                commitment.resolution_id = resolution_id
                commitment.resolution_kind = resolution.kind.value
                if remaining_risk is not None:
                    commitment.risk_hold = True
                    commitment.risk_hold_feedback_id = remaining_risk.feedback_id
                    commitment.risk_hold_feedback_sequence = remaining_risk.feedback_sequence
                else:
                    commitment.risk_hold = False
                    commitment.risk_hold_feedback_id = None
                    commitment.risk_hold_feedback_sequence = None
                # 先落实际结算，再写澄清/更正关联；数据库触发器会核对风险行
                # 确实由本次 resolution 结算，防止给历史处理追加不实关联。
                for relation_kind, feedback_ids in (
                    ("clarified", clarified_feedback_ids),
                    ("corrected", corrected_feedback_ids),
                ):
                    for feedback_id in feedback_ids:
                        session.add(
                            ManualPlanResolutionClarificationRecord(
                                id=uuid4(),
                                resolution_id=resolution_id,
                                feedback_id=feedback_id,
                                relation_kind=relation_kind,
                                plan_id=plan_row.id,
                                workspace_id=workspace_id,
                                created_at=now,
                            )
                        )
                if clarified_feedback_ids or corrected_feedback_ids:
                    await session.flush()
                pool.generation = new_generation
                pool.updated_at = now
                return CommitmentResolutionReceipt(
                    request_id=resolution.request_id,
                    plan_id=plan_row.id,
                    commitment_id=commitment.id,
                    kind=resolution.kind,
                    state=PlanCommitmentState(commitment.state),
                    pool_generation=new_generation,
                    remaining_risk=resolution_remaining_risk,
                    recorded_at=now,
                )
        except (
            ManualPlanConflictError,
            ManualPlanNotFoundError,
            ManualPlanStorageError,
        ):
            raise
        except IntegrityError:
            raise ManualPlanConflictError(
                "占用处理请求并发冲突",
                code="manual_plan_request_conflict",
            ) from None
        except (ValidationError, ValueError, TypeError) as error:
            raise ManualPlanConflictError(
                "占用处理内容校验失败",
                code="manual_plan_integrity_violation",
            ) from error
        except SQLAlchemyError:
            raise ManualPlanStorageError() from None


# 协调器在任务行锁之前调用；返回 None 由调用方以安全冲突处理，不在此抛财务异常。
async def lock_manual_plan_pool(
    session: AsyncSession,
    workspace_id: UUID,
    pool_id: UUID,
) -> PlanningPoolRecord | None:
    return await session.scalar(
        select(PlanningPoolRecord)
        .where(
            PlanningPoolRecord.id == pool_id,
            PlanningPoolRecord.workspace_id == workspace_id,
        )
        .with_for_update()
    )


# 协调器事务内应用 AP-01 采纳：锁交互/计划、核对材料与检查、写采纳+占用+交互应用。
# 任何失败只返回固定安全原因；不写部分状态，由协调器把片段降级并保留计划草案。
async def apply_plan_adoption(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    run_id: UUID,
    revision: int,
    proposal: object,
    database_now: datetime,
) -> AdoptionApplication:
    # 运行期延迟导入避免基础设施模块在导入期形成循环；类型由 segments 契约保证。
    from app.agent_runs.segments import PlanAdoptionProposal

    if not isinstance(proposal, PlanAdoptionProposal):
        return AdoptionApplication("plan_interaction_invalid", None, UUID(int=0))
    interaction_id = proposal.interaction_id
    version = await session.scalar(
        select(ManualPlanVersionRecord)
        .where(
            ManualPlanVersionRecord.id == proposal.plan_ref.artifact_id,
            ManualPlanVersionRecord.workspace_id == workspace_id,
        )
        .with_for_update()
    )
    if version is None or version.sha256 != proposal.plan_ref.sha256:
        return AdoptionApplication("plan_material_mismatch", None, interaction_id)
    try:
        if version.sha256 != sha256_json(cast(JsonValue, version.document)):
            raise ManualPlanConflictError(
                "计划版本指纹校验失败",
                code="manual_plan_integrity_violation",
            )
        plan, checklist, checks = _stored_payload(version.document)
        await _verify_check_rows(session, version.id, checks)
        _validate_content(plan, checklist, checks)
        if version.plan_id != plan.plan_id:
            raise ManualPlanConflictError(
                "计划版本归属不一致",
                code="manual_plan_integrity_violation",
            )
    except (ManualPlanConflictError, ManualPlanStorageError):
        return AdoptionApplication("plan_material_mismatch", None, interaction_id)
    plan_row = await session.scalar(
        select(ManualPlanRecord)
        .where(
            ManualPlanRecord.id == plan.plan_id,
            ManualPlanRecord.workspace_id == workspace_id,
        )
        .with_for_update()
    )
    if plan_row is None:
        return AdoptionApplication("plan_material_mismatch", None, interaction_id)
    try:
        _verify_plan_row(plan_row, workspace_id, plan)
    except ManualPlanConflictError:
        return AdoptionApplication("plan_material_mismatch", plan.plan_id, interaction_id)
    # 采纳的最终 SQL 防线：计划产品必须与当前运行修订一致。上层恢复/FINALIZE 已检查
    # 产品，但旧待办、旧材料或并发写入仍可能绕过；这里在写入采纳和占用前再核对一次。
    run_revision = await session.get(AgentRunRevisionRecord, (run_id, revision))
    if run_revision is None:
        return AdoptionApplication("plan_material_mismatch", plan.plan_id, interaction_id)
    try:
        run_product = RunInput.model_validate(run_revision.input).product
    except (ValidationError, TypeError, ValueError):
        return AdoptionApplication("plan_material_mismatch", plan.plan_id, interaction_id)
    if plan.product != run_product:
        return AdoptionApplication("plan_product_mismatch", plan.plan_id, interaction_id)
    pool = await session.scalar(
        select(PlanningPoolRecord)
        .where(
            PlanningPoolRecord.id == plan.pool_id,
            PlanningPoolRecord.workspace_id == workspace_id,
        )
        .with_for_update()
    )
    if pool is None:
        return AdoptionApplication("plan_pool_stale", plan.plan_id, interaction_id)
    if (
        proposal.material_hash != plan.material_hash
        or proposal.pool_id != plan.pool_id
        or proposal.pool_generation != plan.pool_generation
    ):
        return AdoptionApplication("plan_material_mismatch", plan.plan_id, interaction_id)
    interaction = await session.scalar(
        select(AgentInteractionRecord)
        .where(
            AgentInteractionRecord.id == interaction_id,
            AgentInteractionRecord.workspace_id == workspace_id,
            AgentInteractionRecord.run_id == run_id,
            AgentInteractionRecord.revision == revision,
        )
        .with_for_update()
    )
    if (
        interaction is None
        or interaction.status != InteractionStatus.ANSWERED.value
        or interaction.action not in _ADOPTION_ACTIONS
        or interaction.material_hash != proposal.material_hash
        or interaction.material_hash != plan.material_hash
        or interaction.expires_at <= database_now
    ):
        return AdoptionApplication("plan_interaction_invalid", plan.plan_id, interaction_id)
    if not _material_refs_include(interaction.material_refs, proposal.plan_ref):
        # 语义哈希相同不代表用户审阅了该不可变版本；AP-01 必须绑定精确 plan_ref。
        return AdoptionApplication("plan_version_not_approved", plan.plan_id, interaction_id)
    feedback = await session.scalar(
        select(AgentInteractionFeedbackRecord)
        .where(
            AgentInteractionFeedbackRecord.interaction_id == interaction_id,
            AgentInteractionFeedbackRecord.workspace_id == workspace_id,
        )
        .order_by(AgentInteractionFeedbackRecord.created_at.desc())
        .limit(1)
    )
    if (
        feedback is None
        or feedback.decision != "approve"
        or feedback.reviewed_payload_hash != interaction.material_hash
    ):
        return AdoptionApplication("plan_interaction_invalid", plan.plan_id, interaction_id)
    if pool.generation != plan.pool_generation:
        return AdoptionApplication("plan_revalidation_required", plan.plan_id, interaction_id)
    current_refs = await _current_refs(session, workspace_id, plan)
    if current_refs is None or current_refs != plan.refs:
        return AdoptionApplication("plan_revalidation_required", plan.plan_id, interaction_id)
    latest_version = await session.scalar(
        select(func.max(ManualPlanVersionRecord.version)).where(
            ManualPlanVersionRecord.plan_id == plan.plan_id
        )
    )
    if latest_version != version.version:
        return AdoptionApplication("plan_not_latest", plan.plan_id, interaction_id)
    existing_adoption = await session.scalar(
        select(ManualPlanAdoptionRecord).where(ManualPlanAdoptionRecord.plan_id == plan.plan_id)
    )
    if existing_adoption is not None:
        return AdoptionApplication("plan_already_adopted", plan.plan_id, interaction_id)
    occupied = await session.scalar(
        select(ManualPlanCommitmentRecord).where(
            ManualPlanCommitmentRecord.pool_id == plan.pool_id,
            ManualPlanCommitmentRecord.state.in_(_OCCUPYING_STATES),
        )
    )
    if occupied is not None:
        return AdoptionApplication("plan_commitment_conflict", plan.plan_id, interaction_id)
    risk_hold = await session.scalar(
        select(ManualPlanCommitmentRecord).where(
            ManualPlanCommitmentRecord.pool_id == plan.pool_id,
            ManualPlanCommitmentRecord.risk_hold.is_(True),
        )
    )
    if risk_hold is not None:
        return AdoptionApplication("plan_risk_unreconciled", plan.plan_id, interaction_id)
    readiness = derive_readiness(
        plan,
        checks,
        now=database_now,
        pool_generation=pool.generation,
        adoption=None,
        commitment=None,
    )
    reason = _readiness_reason(readiness)
    if reason is not None:
        return AdoptionApplication(reason, plan.plan_id, interaction_id)

    adoption_id = plan.plan_id
    session.add(
        ManualPlanAdoptionRecord(
            plan_id=adoption_id,
            plan_version_id=version.id,
            workspace_id=workspace_id,
            pool_id=plan.pool_id,
            pool_generation=plan.pool_generation,
            interaction_id=interaction_id,
            run_id=run_id,
            revision=revision,
            material_hash=plan.material_hash,
            adopted_at=database_now,
        )
    )
    session.add(
        ManualPlanCommitmentRecord(
            id=uuid4(),
            workspace_id=workspace_id,
            pool_id=plan.pool_id,
            plan_id=plan.plan_id,
            plan_version_id=version.id,
            pool_generation=plan.pool_generation,
            state=PlanCommitmentState.ACTIVE.value,
            basis="user_approved",
            created_at=database_now,
            updated_at=database_now,
            resolved_at=None,
            resolution_id=None,
            resolution_kind=None,
            risk_hold=False,
            risk_hold_feedback_id=None,
            risk_hold_feedback_sequence=None,
        )
    )
    interaction.status = InteractionStatus.APPLIED.value
    interaction.state_version += 1
    interaction.applied_at = database_now
    return AdoptionApplication(None, plan.plan_id, interaction_id)


def _readiness_reason(readiness: PlanReadiness) -> str | None:
    mapping = {
        PlanReadiness.READY_FOR_REVIEW: None,
        PlanReadiness.EXPIRED: "plan_expired",
        PlanReadiness.BLOCKED: "plan_blocked",
        PlanReadiness.NEEDS_INPUTS: "plan_needs_inputs",
        PlanReadiness.NEEDS_REVALIDATION: "plan_revalidation_required",
        PlanReadiness.DRAFT: "plan_not_ready",
        PlanReadiness.READY_FOR_MANUAL_EXECUTION: "plan_not_ready",
    }
    return mapping[readiness]


def _revalidation_marker_id(fence: RunFence) -> UUID:
    # run/revision 是重验请求的稳定身份；同一请求重排/重领复用同一标记。
    return uuid5(
        NAMESPACE_URL,
        f"revalidation-result:{fence.run_id}:{fence.revision}",
    )


# 读取并校验重验标记；只接受同一工作台/run/revision 的固定类型，文档与指纹必须一致。
# expected_plan_id 非空时必须与标记所指版本的 plan_id 相同；同一幂等键换计划要稳定冲突，
# 不能把首个计划的结果返回给另一个计划。
async def _load_revalidation_marker(
    session: AsyncSession,
    fence: RunFence,
    *,
    expected_plan_id: UUID | None = None,
) -> ArtifactRef | None:
    row = await session.get(AgentArtifactRecord, _revalidation_marker_id(fence))
    if row is None:
        return None
    if (
        row.workspace_id != fence.workspace_id
        or row.run_id != fence.run_id
        or row.revision != fence.revision
        or row.artifact_type != _REVALIDATION_RESULT_TYPE
        or sha256_json(cast(JsonValue, row.document)) != row.sha256
    ):
        raise ManualPlanConflictError(
            "重验幂等标记不一致",
            code="manual_plan_integrity_violation",
        )
    try:
        plan_ref = ArtifactRef.model_validate(row.document.get("planRef"))
    except (ValidationError, TypeError, ValueError) as error:
        raise ManualPlanConflictError(
            "重验幂等标记内容无效",
            code="manual_plan_integrity_violation",
        ) from error
    version = await session.get(ManualPlanVersionRecord, plan_ref.artifact_id)
    if (
        version is None
        or version.workspace_id != fence.workspace_id
        or version.sha256 != plan_ref.sha256
    ):
        raise ManualPlanConflictError(
            "重验幂等标记引用的版本不一致",
            code="manual_plan_integrity_violation",
        )
    if expected_plan_id is not None and version.plan_id != expected_plan_id:
        raise ManualPlanConflictError(
            "重验幂等键已绑定其他计划",
            code="manual_plan_revalidation_conflict",
        )
    return plan_ref


# 在版本事务内写入重验标记；已存在时保留第一次结果，不允许后来请求覆盖。
async def _write_revalidation_marker(
    session: AsyncSession,
    fence: RunFence,
    plan_ref: ArtifactRef,
    now: datetime,
) -> None:
    marker_id = _revalidation_marker_id(fence)
    if await session.get(AgentArtifactRecord, marker_id) is not None:
        return
    document: JsonObject = {"planRef": plan_ref.model_dump(mode="json")}
    session.add(
        AgentArtifactRecord(
            id=marker_id,
            workspace_id=fence.workspace_id,
            run_id=fence.run_id,
            revision=fence.revision,
            artifact_type=_REVALIDATION_RESULT_TYPE,
            quality=None,
            sha256=sha256_json(cast(JsonValue, document)),
            document=cast(dict[str, object], document),
            parent_artifact_id=None,
            created_at=now,
        )
    )
    await session.flush()


def _document(
    plan: ManualTradePlan,
    checklist: ManualChecklist,
    checks: tuple[ValidationCheck, ...],
) -> tuple[JsonObject, str]:
    payload: JsonObject = {
        "plan": cast(JsonValue, plan.model_dump(mode="json", by_alias=False)),
        "checklist": cast(JsonValue, checklist.model_dump(mode="json", by_alias=False)),
        "checks": [cast(JsonValue, check.model_dump(mode="json")) for check in checks],
    }
    return payload, sha256_json(cast(JsonValue, payload))


async def _verify_check_rows(
    session: AsyncSession,
    version_id: UUID,
    checks: tuple[ValidationCheck, ...],
) -> None:
    rows = list(
        (
            await session.scalars(
                select(ManualPlanCheckRecord)
                .where(ManualPlanCheckRecord.plan_version_id == version_id)
                .order_by(ManualPlanCheckRecord.name)
            )
        ).all()
    )
    if len(rows) != len(checks):
        raise ManualPlanStorageError("手动计划检查行数量与文档不一致")
    by_name = {row.name: row for row in rows}
    if set(by_name) != {check.name for check in checks}:
        raise ManualPlanStorageError("手动计划检查行名称与文档不一致")
    try:
        for check in checks:
            row = by_name[check.name]
            if (
                row.required != check.required
                or row.status != check.status.value
                or row.basis != check.basis.value
                or row.source != check.source
                or row.time != check.time
                or row.material_hash != check.material_hash
                or row.expires_at != check.expires_at
                or row.reason_code != check.reason_code
            ):
                raise ManualPlanStorageError("手动计划检查行内容与文档不一致")
    except (ValueError, TypeError) as error:
        raise ManualPlanStorageError("手动计划检查行内容不合法") from error


def _stored_payload(
    document: dict[str, object],
) -> tuple[ManualTradePlan, ManualChecklist, tuple[ValidationCheck, ...]]:
    try:
        plan = ManualTradePlan.model_validate(document["plan"])
        checklist = ManualChecklist.model_validate(document["checklist"])
        checks_value = document["checks"]
        if not isinstance(checks_value, list):
            raise ValueError("checks must be a list")
        checks = tuple(
            ValidationCheck.model_validate(item) for item in cast(list[object], checks_value)
        )
    except (KeyError, ValidationError, TypeError, ValueError) as error:
        raise ManualPlanConflictError(
            "手动计划版本正文不合法",
            code="manual_plan_integrity_violation",
        ) from error
    _validate_content(plan, checklist, checks)
    return plan, checklist, checks


def _validate_content(
    plan: ManualTradePlan,
    checklist: ManualChecklist,
    checks: tuple[ValidationCheck, ...],
) -> None:
    if plan.compute_material_hash() != plan.material_hash:
        raise ManualPlanConflictError(
            "计划材料指纹校验失败",
            code="manual_plan_integrity_violation",
        )
    names = tuple(check.name for check in checks)
    if names != PLANNING_CHECK_NAMES or len(names) != len(set(names)):
        raise ManualPlanConflictError(
            "计划检查集合不完整或顺序错误",
            code="manual_plan_integrity_violation",
        )
    if checklist.checks != checks:
        raise ManualPlanConflictError(
            "清单检查与计划检查不一致",
            code="manual_plan_integrity_violation",
        )
    if any(check.material_hash != checklist.material_hash for check in checks):
        raise ManualPlanConflictError(
            "检查材料指纹与清单不一致",
            code="manual_plan_integrity_violation",
        )
    expected_entry = plan.entry_price if plan.entry_price is not None else Decimal("0")
    expected_stop = plan.stop_price if plan.stop_price is not None else Decimal("0")
    expected_target = plan.target_price if plan.target_price is not None else Decimal("0")
    if (
        checklist.direction != plan.candidate.direction
        or checklist.order_operation != plan.order_operation
        or checklist.order_type != plan.order_type
        or checklist.time_in_force != plan.time_in_force
        or checklist.quantity_unit != plan.quantity_unit
        or checklist.expires_at != plan.expires_at
        or checklist.entry_lower != plan.entry_lower
        or checklist.trigger != plan.trigger
        or checklist.entry_upper != plan.entry_upper
        or checklist.planned_entry != expected_entry
        or checklist.stop_loss != expected_stop
        or checklist.target != expected_target
        or checklist.items != expected_checklist_items(plan.order_operation)
        or checklist.exception_branches != expected_exception_branches()
    ):
        raise ManualPlanConflictError(
            "清单与计划操作/有效期不一致",
            code="manual_plan_integrity_violation",
        )
    for name in (
        "quantity",
        "notional",
        "initial_margin",
        "stop_path_loss",
        "target_net_reward",
    ):
        if getattr(checklist, name) != getattr(plan, name):
            raise ManualPlanConflictError(
                "清单与计划财务字段不一致",
                code="manual_plan_integrity_violation",
            )


def _verify_plan_row(row: ManualPlanRecord, workspace_id: UUID, plan: ManualTradePlan) -> None:
    if (
        row.workspace_id != workspace_id
        or row.pool_id != plan.pool_id
        or row.pool_generation != plan.pool_generation
        or row.venue != plan.product.venue
        or row.symbol != plan.product.symbol
        or row.settlement != plan.product.settlement
        or row.kind != plan.product.kind
        or row.strategy_version_id != plan.strategy_ref.version_id
        or row.strategy_sha256 != plan.strategy_ref.sha256
        or row.material_hash != plan.material_hash
        or row.candidate_id != plan.candidate.candidate_id
    ):
        raise ManualPlanConflictError(
            "计划身份与既有记录不一致",
            code="manual_plan_integrity_violation",
        )


async def _require_live_fence(session: AsyncSession, fence: RunFence) -> None:
    run = await session.scalar(
        select(AgentRunRecord)
        .where(
            AgentRunRecord.id == fence.run_id,
            AgentRunRecord.workspace_id == fence.workspace_id,
        )
        .with_for_update()
    )
    database_now = await read_database_now(session)
    segment = await session.scalar(
        select(AgentSegmentRecord)
        .where(AgentSegmentRecord.id == fence.segment_id)
        .with_for_update()
    )
    if (
        run is None
        or run.status != "running"
        or run.owner != fence.owner
        or run.lease_epoch != fence.lease_epoch
        or run.revision != fence.revision
        or run.lease_expires_at is None
        or run.lease_expires_at <= database_now
        or segment is None
        or segment.workspace_id != fence.workspace_id
        or segment.run_id != fence.run_id
        or segment.revision != fence.revision
        or segment.owner != fence.owner
        or segment.lease_epoch != fence.lease_epoch
        or segment.status != SegmentStatus.RUNNING.value
        or segment.graph_namespace != graph_namespace(fence)
        or segment.lease_expires_at is None
        or segment.lease_expires_at <= database_now
    ):
        raise ManualPlanFenceError()


async def _current_refs(
    session: AsyncSession,
    workspace_id: UUID,
    plan: ManualTradePlan,
) -> PlanningRefs | None:
    pool = await session.scalar(
        select(PlanningPoolRecord).where(
            PlanningPoolRecord.id == plan.pool_id,
            PlanningPoolRecord.workspace_id == workspace_id,
        )
    )
    if pool is None:
        return None
    profile = await session.scalar(
        select(PlanningProfileRecord)
        .where(
            PlanningProfileRecord.workspace_id == workspace_id,
            PlanningProfileRecord.pool_id == plan.pool_id,
        )
        .order_by(
            PlanningProfileRecord.pool_generation.desc(),
            PlanningProfileRecord.created_at.desc(),
            PlanningProfileRecord.id.desc(),
        )
        .limit(1)
    )
    policy = await session.scalar(
        select(PlanningRiskPolicyRecord)
        .where(
            PlanningRiskPolicyRecord.workspace_id == workspace_id,
            PlanningRiskPolicyRecord.pool_id == plan.pool_id,
        )
        .order_by(
            PlanningRiskPolicyRecord.pool_generation.desc(),
            PlanningRiskPolicyRecord.created_at.desc(),
            PlanningRiskPolicyRecord.id.desc(),
        )
        .limit(1)
    )
    rules = await session.scalar(
        select(PlanningVenueRuleRecord)
        .where(
            PlanningVenueRuleRecord.workspace_id == workspace_id,
            PlanningVenueRuleRecord.venue == plan.product.venue,
            PlanningVenueRuleRecord.symbol == plan.product.symbol,
        )
        .order_by(
            PlanningVenueRuleRecord.pool_generation.desc(),
            PlanningVenueRuleRecord.created_at.desc(),
            PlanningVenueRuleRecord.id.desc(),
        )
        .limit(1)
    )
    if profile is None or policy is None or rules is None:
        return None
    try:
        profile_snapshot = PlanningProfileSnapshot.model_validate(profile.document)
    except ValidationError:
        return None
    if profile_snapshot.costs_ref is None:
        return None
    return PlanningRefs(
        profile=VersionRef(version_id=profile.id, sha256=profile.sha256),
        policy=VersionRef(version_id=policy.id, sha256=policy.sha256),
        venue_rules=VersionRef(version_id=rules.id, sha256=rules.sha256),
        costs=profile_snapshot.costs_ref,
        pool_id=pool.id,
        pool_generation=pool.generation,
    )


async def _verify_source_versions(
    session: AsyncSession,
    workspace_id: UUID,
    plan: ManualTradePlan,
) -> None:
    profile = await session.scalar(
        select(PlanningProfileRecord).where(
            PlanningProfileRecord.id == plan.refs.profile.version_id,
            PlanningProfileRecord.workspace_id == workspace_id,
            PlanningProfileRecord.pool_id == plan.pool_id,
        )
    )
    policy = await session.scalar(
        select(PlanningRiskPolicyRecord).where(
            PlanningRiskPolicyRecord.id == plan.refs.policy.version_id,
            PlanningRiskPolicyRecord.workspace_id == workspace_id,
            PlanningRiskPolicyRecord.pool_id == plan.pool_id,
        )
    )
    costs = await session.scalar(
        select(PlanningCostRecord).where(
            PlanningCostRecord.id == plan.refs.costs.version_id,
            PlanningCostRecord.workspace_id == workspace_id,
            PlanningCostRecord.pool_id == plan.pool_id,
        )
    )
    rules = await session.scalar(
        select(PlanningVenueRuleRecord).where(
            PlanningVenueRuleRecord.id == plan.refs.venue_rules.version_id,
            PlanningVenueRuleRecord.workspace_id == workspace_id,
            PlanningVenueRuleRecord.venue == plan.product.venue,
            PlanningVenueRuleRecord.symbol == plan.product.symbol,
        )
    )
    if (
        profile is None
        or profile.sha256 != plan.refs.profile.sha256
        or policy is None
        or policy.sha256 != plan.refs.policy.sha256
        or costs is None
        or costs.sha256 != plan.refs.costs.sha256
        or rules is None
        or rules.sha256 != plan.refs.venue_rules.sha256
    ):
        raise ManualPlanConflictError(
            "计划引用的 C3 版本不存在或指纹不一致",
            code="manual_plan_integrity_violation",
        )
    try:
        snapshot = PlanningProfileSnapshot.model_validate(profile.document)
        policy_snapshot = PlanningRiskPolicy.model_validate(policy.document)
        cost_snapshot = CostAssumptions.model_validate(costs.document)
        rule_snapshot = VenueRuleSnapshot.model_validate(rules.document)
    except ValidationError as error:
        raise ManualPlanConflictError(
            "规划资料正文不合法",
            code="manual_plan_integrity_violation",
        ) from error
    if (
        snapshot.ref != plan.refs.profile
        or snapshot.product != plan.product
        or snapshot.pool_id != plan.pool_id
        or snapshot.pool_generation > plan.pool_generation
        or snapshot.costs_ref != plan.refs.costs
        or policy_snapshot.ref != plan.refs.policy
        or policy_snapshot.pool_id != plan.pool_id
        or policy_snapshot.pool_generation > plan.pool_generation
        or cost_snapshot.ref != plan.refs.costs
        or rule_snapshot.ref != plan.refs.venue_rules
        or rule_snapshot.product != plan.product
    ):
        raise ManualPlanConflictError(
            "计划产品/版本/资金池与规划资料不一致",
            code="manual_plan_integrity_violation",
        )


async def _adoption_from_row(
    session: AsyncSession,
    row: ManualPlanAdoptionRecord,
) -> PlanAdoption:
    version = await session.get(ManualPlanVersionRecord, row.plan_version_id)
    if version is None:
        raise ManualPlanStorageError("采纳记录缺少计划版本")
    return PlanAdoption(
        plan_id=row.plan_id,
        plan_ref=ArtifactRef(artifact_id=version.id, sha256=version.sha256),
        material_hash=row.material_hash,
        pool_id=row.pool_id,
        pool_generation=row.pool_generation,
        interaction_id=row.interaction_id,
        run_id=row.run_id,
        revision=row.revision,
        adopted_at=row.adopted_at,
    )


async def _commitment_from_row(
    session: AsyncSession,
    row: ManualPlanCommitmentRecord,
) -> PlanCommitment:
    version = await session.get(ManualPlanVersionRecord, row.plan_version_id)
    if version is None:
        raise ManualPlanStorageError("占用记录缺少计划版本")
    return PlanCommitment(
        commitment_id=row.id,
        plan_id=row.plan_id,
        plan_ref=ArtifactRef(artifact_id=version.id, sha256=version.sha256),
        pool_id=row.pool_id,
        pool_generation=row.pool_generation,
        state=PlanCommitmentState(row.state),
        basis=row.basis,
        created_at=row.created_at,
        updated_at=row.updated_at,
        resolved_at=row.resolved_at,
        risk_hold=row.risk_hold,
    )


def _feedback_receipt(
    row: ManualPlanFeedbackRecord,
    version_sha256: str,
) -> PlanningFeedbackReceipt:
    return PlanningFeedbackReceipt(
        request_id=row.request_id,
        feedback_id=row.id,
        plan_id=row.plan_id,
        plan_ref=ArtifactRef(artifact_id=row.plan_version_id, sha256=version_sha256),
        executed=row.executed,
        net_profit=(None if row.net_profit is None else parse_decimal_text(row.net_profit)),
        partial_fill=row.partial_fill,
        remaining_risk_retained=row.remaining_risk_retained,
        pool_generation=row.pool_generation,
        recorded_at=row.created_at,
    )


def _resolution_receipt(
    row: ManualPlanCommitmentResolutionRecord,
) -> CommitmentResolutionReceipt:
    kind = CommitmentResolutionKind(row.kind)
    if kind is CommitmentResolutionKind.UNEXECUTED_NO_ORDERS:
        state = PlanCommitmentState.RELEASED_UNEXECUTED
    elif kind is CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE:
        state = PlanCommitmentState.RESOLVED_TO_DECLARATION
    else:
        state = PlanCommitmentState.RESOLVED_AFTER_EXECUTION
    return CommitmentResolutionReceipt(
        request_id=row.request_id,
        plan_id=row.plan_id,
        commitment_id=row.commitment_id,
        kind=kind,
        state=state,
        pool_generation=row.pool_generation,
        remaining_risk=row.remaining_risk,
        recorded_at=row.created_at,
    )


def _remaining_risk(feedback: ExecutionFeedback, net_profit: Decimal | None) -> bool:
    if feedback.executed is False:
        return False
    if (
        feedback.executed is True
        and net_profit is not None
        and feedback.exit_quantity == feedback.entry_quantity
        and feedback.exit_price is not None
        and feedback.exit_at is not None
    ):
        return False
    return True


async def _has_executed_feedback(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    plan_id: UUID,
) -> bool:
    count = await session.scalar(
        select(func.count())
        .select_from(ManualPlanFeedbackRecord)
        .where(
            ManualPlanFeedbackRecord.workspace_id == workspace_id,
            ManualPlanFeedbackRecord.plan_id == plan_id,
            ManualPlanFeedbackRecord.executed.is_(True),
        )
    )
    return bool(count)


async def _matching_resolution(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    plan_id: UUID,
    resolution: CommitmentResolution,
) -> ManualPlanCommitmentResolutionRecord | None:
    if resolution.kind is CommitmentResolutionKind.CLOSED_AFTER_EXECUTION:
        if resolution.execution_feedback_id is None:
            return None
        return await session.scalar(
            select(ManualPlanCommitmentResolutionRecord).where(
                ManualPlanCommitmentResolutionRecord.workspace_id == workspace_id,
                ManualPlanCommitmentResolutionRecord.plan_id == plan_id,
                ManualPlanCommitmentResolutionRecord.kind == resolution.kind.value,
                ManualPlanCommitmentResolutionRecord.execution_feedback_id
                == resolution.execution_feedback_id,
            )
        )
    if resolution.kind is CommitmentResolutionKind.CARRIED_BY_DECLARED_EXPOSURE:
        if resolution.new_profile_ref is None:
            return None
        return await session.scalar(
            select(ManualPlanCommitmentResolutionRecord).where(
                ManualPlanCommitmentResolutionRecord.workspace_id == workspace_id,
                ManualPlanCommitmentResolutionRecord.plan_id == plan_id,
                ManualPlanCommitmentResolutionRecord.kind == resolution.kind.value,
                ManualPlanCommitmentResolutionRecord.new_profile_version_id
                == resolution.new_profile_ref.version_id,
            )
        )
    return None


async def _resolve_risk_feedback(
    session: AsyncSession,
    *,
    plan_id: UUID,
    resolution_id: UUID,
    now: datetime,
    feedback_ids: tuple[UUID, ...] | None = None,
) -> None:
    conditions = [
        ManualPlanRiskFeedbackRecord.plan_id == plan_id,
        ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
    ]
    if feedback_ids is not None:
        conditions.append(ManualPlanRiskFeedbackRecord.feedback_id.in_(feedback_ids))
    await session.execute(
        update(ManualPlanRiskFeedbackRecord)
        .where(*conditions)
        .values(resolved_at=now, resolution_id=resolution_id)
    )


async def _validate_corrected_feedback(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    plan_id: UUID,
    feedback_id: UUID,
    risk_by_feedback: dict[UUID, ManualPlanRiskFeedbackRecord],
    code: str,
) -> None:
    # 仅允许显式更正仍 open 的同计划已知反馈，避免误报永久阻断；关联保留在 join 审计。
    if feedback_id not in risk_by_feedback:
        raise ManualPlanConflictError("被更正的反馈不存在或已结算", code=code)
    row = await session.scalar(
        select(ManualPlanFeedbackRecord).where(
            ManualPlanFeedbackRecord.id == feedback_id,
            ManualPlanFeedbackRecord.workspace_id == workspace_id,
            ManualPlanFeedbackRecord.plan_id == plan_id,
        )
    )
    if row is None:
        raise ManualPlanConflictError("被更正的反馈不存在", code=code)
    try:
        feedback = ExecutionFeedback.model_validate(row.document)
    except (ValidationError, ValueError, TypeError) as error:
        raise ManualPlanConflictError("被更正反馈正文不合法", code=code) from error
    if feedback.executed is not True:
        raise ManualPlanConflictError("未知反馈不能按已知更正", code=code)


async def _validate_clarified_unknown(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    plan_id: UUID,
    feedback_id: UUID,
    risk_by_feedback: dict[UUID, ManualPlanRiskFeedbackRecord],
    code: str,
) -> None:
    # 只允许绑定同一计划、仍 open 的未知反馈；已知成交仍走时间覆盖校验。
    row = await session.scalar(
        select(ManualPlanFeedbackRecord).where(
            ManualPlanFeedbackRecord.id == feedback_id,
            ManualPlanFeedbackRecord.workspace_id == workspace_id,
            ManualPlanFeedbackRecord.plan_id == plan_id,
        )
    )
    if row is None or feedback_id not in risk_by_feedback:
        raise ManualPlanConflictError(
            "被澄清的未知反馈不存在或已结算",
            code=code,
        )
    try:
        feedback = ExecutionFeedback.model_validate(row.document)
    except (ValidationError, ValueError, TypeError) as error:
        raise ManualPlanConflictError("未知反馈正文不合法", code=code) from error
    if (
        feedback.executed is not None
        or feedback.entry_at is not None
        or feedback.exit_at is not None
    ):
        raise ManualPlanConflictError(
            "被澄清反馈不是可核对的未知执行事实",
            code=code,
        )


def _feedback_identity(feedback: ExecutionFeedback) -> tuple[object, ...]:
    # 有稳定引用时只看引用，避免同组补报未执行/数量变化被误当成另一笔。
    # 没有引用时只能按完整入场事实归组；同参数多行视为归属不唯一。
    if feedback.trade_ref is not None:
        return ("trade_ref", feedback.trade_ref)
    return (
        None,
        feedback.entry_at,
        feedback.entry_price,
        feedback.entry_quantity,
    )


async def _validate_closed_feedback(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    plan_id: UUID,
    feedback_id: UUID | None,
    clarified_feedback_ids: tuple[UUID, ...] = (),
    corrected_feedback_ids: tuple[UUID, ...] = (),
) -> tuple[UUID, ...]:
    if feedback_id is None:
        raise ManualPlanConflictError(
            "已执行平仓缺少执行反馈",
            code="plan_closed_feedback_incomplete",
        )
    row = await session.scalar(
        select(ManualPlanFeedbackRecord).where(
            ManualPlanFeedbackRecord.id == feedback_id,
            ManualPlanFeedbackRecord.workspace_id == workspace_id,
            ManualPlanFeedbackRecord.plan_id == plan_id,
        )
    )
    if row is None:
        raise ManualPlanConflictError(
            "已执行平仓反馈不存在",
            code="plan_closed_feedback_incomplete",
        )
    try:
        feedback = ExecutionFeedback.model_validate(row.document)
    except (ValidationError, ValueError, TypeError) as error:
        raise ManualPlanConflictError(
            "已执行平仓反馈正文不合法",
            code="plan_closed_feedback_incomplete",
        ) from error
    if (
        row.executed is not True
        or row.partial_fill
        or row.remaining_risk_retained
        or feedback.executed is not True
        or feedback.entry_quantity is None
        or feedback.exit_quantity is None
        or feedback.exit_quantity != feedback.entry_quantity
        or feedback.exit_price is None
        or feedback.exit_at is None
    ):
        raise ManualPlanConflictError(
            "执行反馈不是完整闭合样本",
            code="plan_closed_feedback_incomplete",
        )
    feedback_rows = list(
        (
            await session.scalars(
                select(ManualPlanFeedbackRecord).where(
                    ManualPlanFeedbackRecord.workspace_id == workspace_id,
                    ManualPlanFeedbackRecord.plan_id == plan_id,
                )
            )
        ).all()
    )
    # 已由先前事务正式更正的反馈只保留审计关联，不再参与任何后续结算判断：
    # 不能作为本次平仓依据，也不能充当历史身份候选或历史数量上限。当前请求
    # 声明的更正由 corrected_feedback_ids 表示，必须与本事务的历史更正分开；
    # 所选依据若在本次更正集合中，契约层已拒绝，这里再做一层仓储防御。
    corrected_history_ids = set(
        (
            await session.scalars(
                select(ManualPlanResolutionClarificationRecord.feedback_id).where(
                    ManualPlanResolutionClarificationRecord.workspace_id == workspace_id,
                    ManualPlanResolutionClarificationRecord.plan_id == plan_id,
                    ManualPlanResolutionClarificationRecord.relation_kind == "corrected",
                )
            )
        ).all()
    )
    clarified_set = set(clarified_feedback_ids)
    corrected_set = set(corrected_feedback_ids)
    if feedback_id in corrected_history_ids or feedback_id in corrected_set:
        raise ManualPlanConflictError(
            "已被正式更正的反馈不能作为平仓依据",
            code="plan_closed_feedback_incomplete",
        )
    # 无引用依据的归属唯一性只看未被更正的成交；历史误报和本次请求显式声明的
    # 更正都不能继续占据身份候选，否则合法的新成交会被永久判为归属不唯一。
    historical_bases: dict[tuple[object, ...], set[tuple[object, ...]]] = {}
    for historical_row in feedback_rows:
        if (
            historical_row.id in corrected_history_ids
            or historical_row.id in clarified_set
            or historical_row.id in corrected_set
        ):
            continue
        try:
            historical_feedback = ExecutionFeedback.model_validate(historical_row.document)
        except (ValidationError, ValueError, TypeError):
            continue
        if historical_feedback.entry_at is None or historical_feedback.entry_quantity is None:
            continue
        historical_base = (
            historical_feedback.entry_at,
            historical_feedback.entry_price,
            historical_feedback.entry_quantity,
        )
        historical_bases.setdefault(historical_base, set()).add(
            _feedback_identity(historical_feedback)
        )
    # 历史累计入场/退出上限同样排除已更正误报和本次显式声明的关系；否则误报
    # 的大数量会一直抬高门禁，使真实完整成交无法覆盖。该检查与是否存在普通
    # open 风险行无关（MM3）。
    history_entry_max: dict[tuple[object, ...], Decimal] = {}
    history_exit_max: dict[tuple[object, ...], Decimal] = {}
    for historical_row in feedback_rows:
        if (
            historical_row.id in corrected_history_ids
            or historical_row.id in clarified_set
            or historical_row.id in corrected_set
        ):
            continue
        try:
            historical_feedback = ExecutionFeedback.model_validate(historical_row.document)
        except (ValidationError, ValueError, TypeError):
            continue
        identity = _feedback_identity(historical_feedback)
        if historical_feedback.entry_quantity is not None:
            history_entry_max[identity] = max(
                history_entry_max.get(identity, Decimal("0")),
                historical_feedback.entry_quantity,
            )
        if historical_feedback.exit_quantity is not None:
            history_exit_max[identity] = max(
                history_exit_max.get(identity, Decimal("0")),
                historical_feedback.exit_quantity,
            )
    closed_identity = _feedback_identity(feedback)
    # 同组成交的后续普通反馈会取代旧完整依据；已更正的迟到误报和本次显式
    # 声明的关系必须跳过，否则更正本身会反过来阻断新的合法结算。
    for other_row in feedback_rows:
        if other_row.sequence <= row.sequence or other_row.id == row.id:
            continue
        if (
            other_row.id in corrected_history_ids
            or other_row.id in clarified_set
            or other_row.id in corrected_set
        ):
            continue
        try:
            other_feedback = ExecutionFeedback.model_validate(other_row.document)
        except (ValidationError, ValueError, TypeError):
            continue
        if _feedback_identity(other_feedback) == closed_identity:
            raise ManualPlanConflictError(
                "已执行平仓引用的反馈已被同组成交的后续反馈取代",
                code="plan_closed_feedback_incomplete",
            )
    # 按成交归属核对：closed 只结算与其入场时间/价格/数量一致的 open 风险组。
    # 同一组的多条进度反馈一起结算，不同成交组保留；另两笔成交的退出量不能
    # 互相抵充（BB1），而两笔各自补齐时可以逐笔结算（BB3）。
    risk_rows = list(
        (
            await session.scalars(
                select(ManualPlanRiskFeedbackRecord).where(
                    ManualPlanRiskFeedbackRecord.workspace_id == workspace_id,
                    ManualPlanRiskFeedbackRecord.plan_id == plan_id,
                    ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
                )
            )
        ).all()
    )
    risk_by_feedback = {row.feedback_id: row for row in risk_rows}
    for clarified_feedback_id in clarified_feedback_ids:
        await _validate_clarified_unknown(
            session,
            workspace_id=workspace_id,
            plan_id=plan_id,
            feedback_id=clarified_feedback_id,
            risk_by_feedback=risk_by_feedback,
            code="plan_closed_feedback_incomplete",
        )
    for corrected_feedback_id in corrected_feedback_ids:
        await _validate_corrected_feedback(
            session,
            workspace_id=workspace_id,
            plan_id=plan_id,
            feedback_id=corrected_feedback_id,
            risk_by_feedback=risk_by_feedback,
            code="plan_closed_feedback_incomplete",
        )
    groups: dict[tuple[object, ...], list[ManualPlanRiskFeedbackRecord]] = {}
    base_identities: dict[tuple[object, ...], set[tuple[object, ...]]] = {}
    for risk_row in risk_rows:
        # 历史更正的风险行本应由对应更正处理结算并关闭；若数据异常仍为 open，
        # 也只能保留 hold，不能再把它当作普通风险候选绑定到新依据。
        if (
            risk_row.feedback_id in clarified_set
            or risk_row.feedback_id in corrected_set
            or risk_row.feedback_id in corrected_history_ids
        ):
            continue
        risk_feedback_row = await session.get(ManualPlanFeedbackRecord, risk_row.feedback_id)
        if risk_feedback_row is None:
            raise ManualPlanConflictError(
                "风险反馈不存在",
                code="plan_closed_feedback_incomplete",
            )
        try:
            risk_feedback = ExecutionFeedback.model_validate(risk_feedback_row.document)
        except (ValidationError, ValueError, TypeError) as error:
            raise ManualPlanConflictError(
                "风险反馈正文不合法",
                code="plan_closed_feedback_incomplete",
            ) from error
        identity = _feedback_identity(risk_feedback)
        if risk_feedback.executed is not True:
            raise ManualPlanConflictError(
                "未知执行风险必须先显式澄清",
                code="plan_closed_feedback_incomplete",
            )
        if risk_feedback.trade_ref is None and (
            risk_feedback.entry_at is None or risk_feedback.entry_quantity is None
        ):
            raise ManualPlanConflictError(
                "平仓依据未覆盖无入场事实的待协调风险",
                code="plan_closed_feedback_incomplete",
            )
        groups.setdefault(identity, []).append(risk_row)
        base = (
            risk_feedback.entry_at,
            risk_feedback.entry_price,
            risk_feedback.entry_quantity,
        )
        base_identities.setdefault(base, set()).add(identity)
    closed_identity = _feedback_identity(feedback)
    matched_group = groups.get(closed_identity)
    if matched_group is None and groups:
        raise ManualPlanConflictError(
            "平仓依据不能结算其他入场事实的风险",
            code="plan_closed_feedback_incomplete",
        )
    if groups and feedback.trade_ref is None:
        closed_base = (
            feedback.entry_at,
            feedback.entry_price,
            feedback.entry_quantity,
        )
        base_candidates = historical_bases.get(closed_base, set())
        if len(base_candidates) != 1 or closed_identity not in base_candidates:
            raise ManualPlanConflictError(
                "无成交引用的同参数风险归属不唯一，不能自动结算",
                code="plan_closed_feedback_incomplete",
            )
        if matched_group is not None and len(matched_group) > 1:
            raise ManualPlanConflictError(
                "无成交引用的同参数风险归属不唯一，不能自动结算",
                code="plan_closed_feedback_incomplete",
            )
    matched_rows = [*clarified_set, *corrected_set]
    # 历史数量与是否存在普通 open 风险行无关；即使本次只澄清未知，
    # 同一引用的历史完整数量仍必须被覆盖或显式更正。
    max_entry = history_entry_max.get(closed_identity)
    max_exit = history_exit_max.get(closed_identity)
    if max_entry is not None and feedback.entry_quantity < max_entry:
        raise ManualPlanConflictError(
            "平仓依据未覆盖历史累计入场数量",
            code="plan_closed_feedback_incomplete",
        )
    if max_exit is not None and feedback.exit_quantity < max_exit:
        raise ManualPlanConflictError(
            "平仓依据未覆盖历史累计退出数量",
            code="plan_closed_feedback_incomplete",
        )
    if matched_group is not None:
        # 检查该组的每笔风险都已被 closed 的退出时间覆盖。
        for risk_row in matched_group:
            risk_feedback_row = await session.get(ManualPlanFeedbackRecord, risk_row.feedback_id)
            if risk_feedback_row is None:
                raise ManualPlanConflictError(
                    "风险反馈不存在",
                    code="plan_closed_feedback_incomplete",
                )
            try:
                risk_feedback = ExecutionFeedback.model_validate(risk_feedback_row.document)
            except (ValidationError, ValueError, TypeError) as error:
                raise ManualPlanConflictError(
                    "风险反馈正文不合法",
                    code="plan_closed_feedback_incomplete",
                ) from error
            if risk_feedback.trade_ref is None and (
                risk_feedback.entry_at is None or risk_feedback.entry_quantity is None
            ):
                raise ManualPlanConflictError(
                    "平仓依据未覆盖无入场事实的待协调风险",
                    code="plan_closed_feedback_incomplete",
                )
            if (
                risk_feedback.entry_at is not None
                and (feedback.exit_at < risk_feedback.entry_at)
                or (risk_feedback.exit_at is not None and feedback.exit_at < risk_feedback.exit_at)
            ):
                raise ManualPlanConflictError(
                    "平仓依据未覆盖较晚发生的待协调成交",
                    code="plan_closed_feedback_incomplete",
                )
        matched_rows.extend(row.feedback_id for row in matched_group)
    return tuple(dict.fromkeys(matched_rows))


def carryover_is_covered(
    *,
    declared: Decimal,
    plan_notional: Decimal,
    used_notional: Decimal,
) -> bool:
    # 显式高精度避免 30+18 位金额在默认 Decimal 上下文中被舍入放行。
    with localcontext() as context:
        context.prec = CALCULATION_PRECISION
        return declared >= plan_notional + used_notional


async def _validate_carryover(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    plan_row: ManualPlanRecord,
    ref: object,
    plan_notional: Decimal,
    now: datetime,
    clarified_feedback_ids: tuple[UUID, ...] = (),
    corrected_feedback_ids: tuple[UUID, ...] = (),
) -> None:
    from app.shared.agent_types import VersionRef

    if not isinstance(ref, VersionRef):
        raise ManualPlanConflictError(
            "承接占用必须引用新资料",
            code="plan_carryover_incomplete",
        )
    profile_row = await session.scalar(
        select(PlanningProfileRecord).where(
            PlanningProfileRecord.id == ref.version_id,
            PlanningProfileRecord.workspace_id == workspace_id,
            PlanningProfileRecord.pool_id == plan_row.pool_id,
        )
    )
    if profile_row is None or profile_row.sha256 != ref.sha256:
        raise ManualPlanConflictError(
            "承接资料不存在或指纹不一致",
            code="plan_carryover_incomplete",
        )
    try:
        profile = PlanningProfileSnapshot.model_validate(profile_row.document)
    except ValidationError as error:
        raise ManualPlanConflictError(
            "承接资料正文不合法",
            code="plan_carryover_incomplete",
        ) from error
    if (
        profile.ref != ref
        or profile.pool_id != plan_row.pool_id
        or profile.product.venue != plan_row.venue
        or profile.product.symbol != plan_row.symbol
        or not profile.is_complete
        or profile.expires_at <= now
        or profile.daily_risk_as_of != now.date()
    ):
        raise ManualPlanConflictError(
            "承接资料不完整或不属于同一产品/资金池",
            code="plan_carryover_incomplete",
        )
    risk_rows = list(
        (
            await session.scalars(
                select(ManualPlanRiskFeedbackRecord).where(
                    ManualPlanRiskFeedbackRecord.plan_id == plan_row.id,
                    ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
                )
            )
        ).all()
    )
    commitment = await session.scalar(
        select(ManualPlanCommitmentRecord).where(ManualPlanCommitmentRecord.plan_id == plan_row.id)
    )
    if commitment is not None and commitment.risk_hold and not risk_rows:
        raise ManualPlanConflictError(
            "风险反馈缺失",
            code="plan_carryover_incomplete",
        )
    risk_by_feedback = {row.feedback_id: row for row in risk_rows}
    clarified_set = set(clarified_feedback_ids)
    corrected_set = set(corrected_feedback_ids)
    for clarified_feedback_id in clarified_feedback_ids:
        await _validate_clarified_unknown(
            session,
            workspace_id=workspace_id,
            plan_id=plan_row.id,
            feedback_id=clarified_feedback_id,
            risk_by_feedback=risk_by_feedback,
            code="plan_carryover_incomplete",
        )
    for corrected_feedback_id in corrected_feedback_ids:
        await _validate_corrected_feedback(
            session,
            workspace_id=workspace_id,
            plan_id=plan_row.id,
            feedback_id=corrected_feedback_id,
            risk_by_feedback=risk_by_feedback,
            code="plan_carryover_incomplete",
        )
    for risk_row in risk_rows:
        if risk_row.feedback_id in clarified_set or risk_row.feedback_id in corrected_set:
            continue
        risk_feedback = await session.get(ManualPlanFeedbackRecord, risk_row.feedback_id)
        if risk_feedback is None:
            raise ManualPlanConflictError(
                "风险反馈不存在",
                code="plan_carryover_incomplete",
            )
        try:
            risk_document = ExecutionFeedback.model_validate(risk_feedback.document)
        except (ValidationError, ValueError, TypeError) as error:
            raise ManualPlanConflictError(
                "风险反馈正文不合法",
                code="plan_carryover_incomplete",
            ) from error
        if risk_document.entry_at is None or profile.declared_at < risk_document.entry_at:
            raise ManualPlanConflictError(
                "承接资料的声明时间早于本次成交，不能覆盖新风险",
                code="plan_carryover_incomplete",
            )
    values = (
        profile.existing_position_notional,
        profile.existing_position_margin,
        profile.existing_position_risk,
        profile.open_order_notional,
        profile.open_order_margin,
        profile.open_order_risk,
    )
    if any(value is None for value in values):
        raise ManualPlanConflictError(
            "承接资料未完整声明仓位/挂单占用",
            code="plan_carryover_incomplete",
        )
    if (profile.existing_position_notional or 0) + (profile.open_order_notional or 0) <= 0:
        raise ManualPlanConflictError(
            "承接资料没有实际仓位/挂单占用",
            code="plan_carryover_incomplete",
        )
    with localcontext() as context:
        context.prec = CALCULATION_PRECISION
        declared_notional = (profile.existing_position_notional or Decimal("0")) + (
            profile.open_order_notional or Decimal("0")
        )
    prior_resolutions = list(
        (
            await session.scalars(
                select(ManualPlanCommitmentResolutionRecord).where(
                    ManualPlanCommitmentResolutionRecord.workspace_id == workspace_id,
                    ManualPlanCommitmentResolutionRecord.new_profile_version_id == ref.version_id,
                    ManualPlanCommitmentResolutionRecord.plan_id != plan_row.id,
                )
            )
        ).all()
    )
    with localcontext() as context:
        context.prec = CALCULATION_PRECISION
        used_notional = Decimal("0")
        for prior in prior_resolutions:
            prior_version = await session.scalar(
                select(ManualPlanVersionRecord)
                .where(ManualPlanVersionRecord.plan_id == prior.plan_id)
                .order_by(ManualPlanVersionRecord.version.desc())
                .limit(1)
            )
            if prior_version is not None:
                prior_plan, _, _ = _stored_payload(prior_version.document)
                used_notional += prior_plan.notional
        if not carryover_is_covered(
            declared=declared_notional,
            plan_notional=plan_notional,
            used_notional=used_notional,
        ):
            raise ManualPlanConflictError(
                "承接资料的名义占用未覆盖原计划或已被其他处理占用",
                code="plan_carryover_incomplete",
            )
    latest = await session.scalar(
        select(PlanningProfileRecord)
        .where(
            PlanningProfileRecord.workspace_id == workspace_id,
            PlanningProfileRecord.pool_id == plan_row.pool_id,
        )
        .order_by(
            PlanningProfileRecord.pool_generation.desc(),
            PlanningProfileRecord.created_at.desc(),
            PlanningProfileRecord.id.desc(),
        )
        .limit(1)
    )
    if latest is None or latest.id != profile_row.id:
        raise ManualPlanConflictError(
            "承接资料不是当前最新版本",
            code="plan_carryover_incomplete",
        )


def _material_refs_include(values: object, plan_ref: ArtifactRef) -> bool:
    if not isinstance(values, list):
        return False
    for item in cast(list[object], values):
        try:
            if ArtifactRef.model_validate(item) == plan_ref:
                return True
        except (ValidationError, ValueError, TypeError):
            continue
    return False


__all__ = [
    "AdoptionApplication",
    "carryover_is_covered",
    "SqlAlchemyManualPlanRepository",
    "apply_plan_adoption",
    "lock_manual_plan_pool",
]
