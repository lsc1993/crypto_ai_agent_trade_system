# 永久回归 T13 正式复审 NN1/NN2：反馈一经正式更正，就不得再参与后续结算。
# 覆盖依据选择、历史身份、历史数量、后续反馈失效判断和数据库候选计数，
# 并为每条放行规则保留未更正/未消歧的拒绝对照。另保留 MM2（真实 trade_ref
# 字符串与缺失引用在数据库身份键中可区分）、MM3（没有普通 open 风险行时仍
# 校验历史数量）以及 A/B 成交组分别结算和历史回执重放。
# 测试只使用合成计划与隔离测试 PostgreSQL，不访问模型、私有账户或交易执行。
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import DBAPIError

from app.infrastructure.persistence.manual_plan_repository import (
    SqlAlchemyManualPlanRepository,
)
from app.infrastructure.persistence.models.manual_plans import (
    ManualPlanCommitmentRecord,
    ManualPlanCommitmentResolutionRecord,
    ManualPlanResolutionClarificationRecord,
    ManualPlanRiskFeedbackRecord,
)
from app.infrastructure.persistence.models.planning_inputs import PlanningPoolRecord
from app.shared.agent_types import ArtifactRef
from app.trade_planning.commitments import (
    CommitmentResolution,
    CommitmentResolutionKind,
    CommitmentResolutionReceipt,
)
from app.trade_planning.contracts import PlanCommitmentState, PlanReadiness
from app.trade_planning.feedback import ExecutionFeedback, PlanningFeedbackReceipt
from app.trade_planning.ports import ManualPlanConflictError
from tests.conftest import MigratedDatabase
from tests.persistence.manual_plan_support import SQL_NOW as NOW
from tests.persistence.manual_plan_support import PlanFixture, build_fixture
from tests.persistence.manual_plan_support import build_sql_request as build_request
from tests.persistence.test_manual_plan_review_fixes import (
    _adopt_plan,  # pyright: ignore[reportPrivateUsage]
    _feedback,  # pyright: ignore[reportPrivateUsage]
    _plans,  # pyright: ignore[reportPrivateUsage]
)


# 未知反馈必须彻底不带成交字段；可保留稳定引用，供显式澄清时核对同一迟到成交。
def _unknown(
    plan_ref: ArtifactRef,
    *,
    expected_generation: int,
    trade_ref: str | None = None,
) -> ExecutionFeedback:
    return _feedback(
        plan_ref,
        executed=None,
        entry_quantity=None,
        entry_price=None,
        entry_fee=None,
        exit_quantity=None,
        exit_price=None,
        exit_fee=None,
        expected_generation=expected_generation,
        trade_ref=trade_ref,
    )


def _close(
    plan_ref: ArtifactRef,
    *,
    expected_generation: int,
    execution_feedback_id: UUID,
    clarified_feedback_ids: tuple[UUID, ...] = (),
    corrected_feedback_ids: tuple[UUID, ...] = (),
) -> CommitmentResolution:
    # closed 一律声明完整平仓、无挂单且已核对交易所状态；依据与关联由调用方指定。
    return CommitmentResolution(
        request_id=uuid4(),
        plan_ref=plan_ref,
        expected_pool_generation=expected_generation,
        kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION,
        user_statement="核对完整成交并确认无挂单",
        reported_fully_closed=True,
        reported_no_open_orders=True,
        checked_exchange_state=True,
        execution_feedback_id=execution_feedback_id,
        clarified_feedback_ids=clarified_feedback_ids,
        corrected_feedback_ids=corrected_feedback_ids,
    )


# 读取同一事务路径最终落库的占用、池代次、open 风险、处理记录和审计关联，
# 用于断言拒绝请求没有留下部分写入或新增关联。
async def _snapshot(
    database: MigratedDatabase,
    *,
    workspace_id: UUID,
    plan_id: UUID,
) -> tuple[
    ManualPlanCommitmentRecord,
    PlanningPoolRecord,
    list[UUID],
    list[ManualPlanCommitmentResolutionRecord],
    list[ManualPlanResolutionClarificationRecord],
]:
    async with database.session_factory() as session:
        commitment = await session.scalar(
            select(ManualPlanCommitmentRecord).where(
                ManualPlanCommitmentRecord.workspace_id == workspace_id,
                ManualPlanCommitmentRecord.plan_id == plan_id,
            )
        )
        assert commitment is not None
        pool = await session.get(PlanningPoolRecord, commitment.pool_id)
        assert pool is not None
        open_risk_ids = list(
            (
                await session.scalars(
                    select(ManualPlanRiskFeedbackRecord.feedback_id).where(
                        ManualPlanRiskFeedbackRecord.plan_id == plan_id,
                        ManualPlanRiskFeedbackRecord.resolved_at.is_(None),
                    )
                )
            ).all()
        )
        resolutions = list(
            (
                await session.scalars(
                    select(ManualPlanCommitmentResolutionRecord).where(
                        ManualPlanCommitmentResolutionRecord.plan_id == plan_id,
                    )
                )
            ).all()
        )
        relations = list(
            (
                await session.scalars(
                    select(ManualPlanResolutionClarificationRecord).where(
                        ManualPlanResolutionClarificationRecord.plan_id == plan_id,
                    )
                )
            ).all()
        )
    return commitment, pool, open_risk_ids, resolutions, relations


def _resolution_for(
    resolutions: list[ManualPlanCommitmentResolutionRecord],
    request_id: UUID,
) -> ManualPlanCommitmentResolutionRecord:
    matches = [row for row in resolutions if row.request_id == request_id]
    assert len(matches) == 1
    return matches[0]


# OO1 场景准备：释放计划 -> 记录 A 的迟到完整反馈 -> 用 B 平仓并正式更正 A
# -> 记录引用 A 的未知反馈。返回更正依据、原更正请求/回执和当前未知风险。
async def _prepare_corrected_unknown_scenario(
    database: MigratedDatabase,
    *,
    workspace_id: UUID,
    repository: SqlAlchemyManualPlanRepository,
) -> tuple[
    ArtifactRef,
    PlanFixture,
    PlanningFeedbackReceipt,
    CommitmentResolution,
    CommitmentResolutionReceipt,
    PlanningFeedbackReceipt,
]:
    _, plan_ref, fixture = await _adopt_plan(database, workspace_id, build_fixture())
    release = CommitmentResolution(
        request_id=uuid4(),
        plan_ref=plan_ref,
        expected_pool_generation=1,
        kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
        user_statement="A 未执行且无挂单",
        reported_unexecuted=True,
        reported_no_open_orders=True,
        checked_exchange_state=True,
    )
    await repository.resolve_commitment(workspace_id, release)
    corrected = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=12),
            trade_ref="trade-a",
        ),
    )
    other = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_at=NOW + timedelta(seconds=3),
            exit_at=NOW + timedelta(seconds=15),
            trade_ref="trade-b",
        ),
    )
    correction = _close(
        plan_ref,
        expected_generation=4,
        execution_feedback_id=other.feedback_id,
        corrected_feedback_ids=(corrected.feedback_id,),
    )
    correction_receipt = await repository.resolve_commitment(workspace_id, correction)
    unknown = await repository.record_feedback(
        workspace_id,
        _unknown(plan_ref, expected_generation=5, trade_ref="trade-a"),
    )
    return plan_ref, fixture, corrected, correction, correction_receipt, unknown


# 仅用于数据库回归：模拟具有表写权限的调用方直接提交同一业务事实。
# 不经过仓储的 corrected 依据检查，验证数据库自身在提交时的约束。
async def _direct_close_resolution(
    database: MigratedDatabase,
    *,
    workspace_id: UUID,
    plan_id: UUID,
    execution_feedback_id: UUID,
    clarified_feedback_id: UUID,
    pool_generation: int,
) -> UUID:
    timestamp = NOW + timedelta(seconds=41)
    async with database.session_factory() as session, session.begin():
        commitment = await session.scalar(
            select(ManualPlanCommitmentRecord).where(
                ManualPlanCommitmentRecord.workspace_id == workspace_id,
                ManualPlanCommitmentRecord.plan_id == plan_id,
            )
        )
        assert commitment is not None
        resolution_id = uuid4()
        await session.execute(
            insert(ManualPlanCommitmentResolutionRecord).values(
                id=resolution_id,
                workspace_id=workspace_id,
                pool_id=commitment.pool_id,
                commitment_id=commitment.id,
                plan_id=plan_id,
                sequence=3,
                request_id=uuid4(),
                request_sha256="c" * 64,
                kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION.value,
                user_statement="直接写库验证已更正依据",
                pool_generation=pool_generation,
                execution_feedback_id=execution_feedback_id,
                clarified_feedback_id=clarified_feedback_id,
                declared_settled_feedback_ids=[clarified_feedback_id],
                declared_clarified_feedback_ids=[clarified_feedback_id],
                remaining_risk=False,
                created_at=timestamp,
            )
        )
        await session.flush()
        await session.execute(
            update(ManualPlanRiskFeedbackRecord)
            .where(ManualPlanRiskFeedbackRecord.feedback_id == clarified_feedback_id)
            .values(resolution_id=resolution_id, resolved_at=timestamp)
        )
        await session.execute(
            insert(ManualPlanResolutionClarificationRecord).values(
                id=uuid4(),
                resolution_id=resolution_id,
                feedback_id=clarified_feedback_id,
                relation_kind="clarified",
                plan_id=plan_id,
                workspace_id=workspace_id,
                created_at=timestamp,
            )
        )
        await session.execute(
            update(ManualPlanCommitmentRecord)
            .where(ManualPlanCommitmentRecord.id == commitment.id)
            .values(
                resolution_id=resolution_id,
                resolved_at=timestamp,
                resolution_kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION.value,
                state=PlanCommitmentState.RESOLVED_AFTER_EXECUTION.value,
                risk_hold=False,
                risk_hold_feedback_id=None,
                risk_hold_feedback_sequence=None,
                updated_at=timestamp,
            )
        )
        await session.execute(
            update(PlanningPoolRecord)
            .where(PlanningPoolRecord.id == commitment.pool_id)
            .values(generation=pool_generation, updated_at=timestamp)
        )
    return resolution_id


# OO1 反向：直接 SQL 事务以历史更正 A 为新平仓依据必须整体回滚。
# 池代次、未知风险、hold、处理和澄清关联数量保持原值，下一计划继续阻断。
@pytest.mark.asyncio
async def test_database_rejects_corrected_close_basis(
    migrated_database: MigratedDatabase,
) -> None:
    workspace_id = uuid4()
    repository = _plans(migrated_database)
    (
        plan_ref,
        fixture,
        corrected,
        correction,
        correction_receipt,
        unknown,
    ) = await _prepare_corrected_unknown_scenario(
        migrated_database,
        workspace_id=workspace_id,
        repository=repository,
    )

    command = _close(
        plan_ref,
        expected_generation=6,
        execution_feedback_id=corrected.feedback_id,
        clarified_feedback_ids=(unknown.feedback_id,),
    )
    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(workspace_id, command)
    assert error.value.code == "plan_closed_feedback_incomplete"

    (
        commitment_before,
        pool_before,
        open_before,
        resolutions_before,
        relations_before,
    ) = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    assert pool_before.generation == 6
    assert commitment_before.risk_hold is True
    assert commitment_before.risk_hold_feedback_id == unknown.feedback_id
    assert open_before == [unknown.feedback_id]
    assert len(resolutions_before) == 2
    assert {(row.feedback_id, row.relation_kind) for row in relations_before} == {
        (corrected.feedback_id, "corrected")
    }

    with pytest.raises(DBAPIError, match="corrected feedback cannot be a new close basis"):
        await _direct_close_resolution(
            migrated_database,
            workspace_id=workspace_id,
            plan_id=fixture.plan.plan_id,
            execution_feedback_id=corrected.feedback_id,
            clarified_feedback_id=unknown.feedback_id,
            pool_generation=7,
        )

    commitment_after, pool_after, open_after, resolutions_after, relations_after = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    assert pool_after.generation == 6
    assert commitment_after.risk_hold is True
    assert commitment_after.risk_hold_feedback_id == unknown.feedback_id
    assert open_after == [unknown.feedback_id]
    assert {row.id for row in resolutions_after} == {row.id for row in resolutions_before}
    assert {(row.feedback_id, row.relation_kind) for row in relations_after} == {
        (corrected.feedback_id, "corrected")
    }

    # 下一计划仍被未协调风险阻断。
    blocked_fixture = build_fixture(request=build_request(refs_generation=6))
    await _adopt_plan(migrated_database, workspace_id, blocked_fixture, seed=False)
    blocked_view = await repository.read(workspace_id, blocked_fixture.plan.plan_id)
    assert blocked_view is not None and blocked_view.adoption is None
    assert blocked_view.readiness is not PlanReadiness.READY_FOR_MANUAL_EXECUTION

    # 原更正请求仍按原请求键返回首次回执。
    assert await repository.resolve_commitment(workspace_id, correction) == correction_receipt


# OO1 正向：换成本轮新收到的有效完整反馈后，数据库事务可以结算并恢复采纳。
# 原更正关联保留，原更正请求仍返回首次回执。
@pytest.mark.asyncio
async def test_database_accepts_fresh_close_basis(
    migrated_database: MigratedDatabase,
) -> None:
    workspace_id = uuid4()
    repository = _plans(migrated_database)
    (
        plan_ref,
        fixture,
        corrected,
        correction,
        correction_receipt,
        unknown,
    ) = await _prepare_corrected_unknown_scenario(
        migrated_database,
        workspace_id=workspace_id,
        repository=repository,
    )
    fresh = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=6,
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=25),
            trade_ref="trade-a",
        ),
    )
    assert fresh.pool_generation == 7

    resolution_id = await _direct_close_resolution(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
        execution_feedback_id=fresh.feedback_id,
        clarified_feedback_id=unknown.feedback_id,
        pool_generation=8,
    )

    commitment, pool, open_risk_ids, resolutions, relations = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    assert pool.generation == 8
    assert open_risk_ids == []
    assert commitment.risk_hold is False
    resolution = next(row for row in resolutions if row.id == resolution_id)
    assert resolution.execution_feedback_id == fresh.feedback_id
    assert resolution.declared_settled_feedback_ids == [unknown.feedback_id]
    assert resolution.declared_clarified_feedback_ids == [unknown.feedback_id]
    assert {(row.feedback_id, row.relation_kind) for row in relations} == {
        (corrected.feedback_id, "corrected"),
        (unknown.feedback_id, "clarified"),
    }
    assert await repository.resolve_commitment(workspace_id, correction) == correction_receipt

    # 合法结算推进到代次 8 后，下一计划应能通过正常入口采纳。
    adopted_fixture = build_fixture(request=build_request(refs_generation=8))
    await _adopt_plan(migrated_database, workspace_id, adopted_fixture, seed=False)
    adopted_view = await repository.read(workspace_id, adopted_fixture.plan.plan_id)
    assert adopted_view is not None and adopted_view.adoption is not None
    assert adopted_view.commitment is not None
    assert adopted_view.commitment.state is PlanCommitmentState.ACTIVE


# NN1：已正式更正的 A 完整反馈不能再充当后续新结算的平仓依据。
# 拒绝后 hold、风险行、池代次和处理/关联计数都不变；换成新的完整依据后仍可协调。
@pytest.mark.asyncio
async def test_corrected_history_cannot_be_new_close_basis(
    migrated_database: MigratedDatabase,
) -> None:
    workspace_id = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace_id, build_fixture())

    release = CommitmentResolution(
        request_id=uuid4(),
        plan_ref=plan_ref,
        expected_pool_generation=1,
        kind=CommitmentResolutionKind.UNEXECUTED_NO_ORDERS,
        user_statement="A 未执行且无挂单",
        reported_unexecuted=True,
        reported_no_open_orders=True,
        checked_exchange_state=True,
    )
    release_receipt = await repository.resolve_commitment(workspace_id, release)
    assert release_receipt.pool_generation == 2

    # 释放后到达的迟到完整反馈仍是待协调风险；随后由另一笔完整成交正式更正。
    corrected = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=12),
            trade_ref="trade-a",
        ),
    )
    other = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_at=NOW + timedelta(seconds=3),
            exit_at=NOW + timedelta(seconds=15),
            trade_ref="trade-b",
        ),
    )
    correction = _close(
        plan_ref,
        expected_generation=4,
        execution_feedback_id=other.feedback_id,
        corrected_feedback_ids=(corrected.feedback_id,),
    )
    correction_receipt = await repository.resolve_commitment(workspace_id, correction)
    assert correction_receipt.remaining_risk is False
    assert correction_receipt.pool_generation == 5

    # 新的迟到未知反馈重新占用；它必须在本次请求中显式澄清，不能把已更正反馈当依据。
    unknown = await repository.record_feedback(
        workspace_id,
        _unknown(plan_ref, expected_generation=5, trade_ref="trade-a"),
    )
    assert unknown.pool_generation == 6
    commitment, pool, open_risk_ids, resolutions, relations = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    assert pool.generation == 6
    assert commitment.state == PlanCommitmentState.UNRESOLVED.value
    assert commitment.risk_hold is True
    assert commitment.risk_hold_feedback_id == unknown.feedback_id
    assert open_risk_ids == [unknown.feedback_id]
    assert len(resolutions) == 2
    assert {(row.feedback_id, row.relation_kind) for row in relations} == {
        (corrected.feedback_id, "corrected")
    }

    invalid = _close(
        plan_ref,
        expected_generation=6,
        execution_feedback_id=corrected.feedback_id,
        clarified_feedback_ids=(unknown.feedback_id,),
    )
    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(workspace_id, invalid)
    assert error.value.code == "plan_closed_feedback_incomplete"

    # 领域拒绝必须整体回滚：没有新处理、没有新澄清关联，风险与代次保持原值。
    commitment_after, pool_after, open_after, resolutions_after, relations_after = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    assert pool_after.generation == 6
    assert commitment_after.state == PlanCommitmentState.UNRESOLVED.value
    assert commitment_after.risk_hold is True
    assert commitment_after.risk_hold_feedback_id == unknown.feedback_id
    assert open_after == [unknown.feedback_id]
    assert len(resolutions_after) == 2
    assert {(row.feedback_id, row.relation_kind) for row in relations_after} == {
        (corrected.feedback_id, "corrected")
    }

    # 下一计划仍被池内未协调风险阻断。
    blocked_fixture = build_fixture(request=build_request(refs_generation=6))
    await _adopt_plan(migrated_database, workspace_id, blocked_fixture, seed=False)
    blocked_view = await repository.read(workspace_id, blocked_fixture.plan.plan_id)
    assert blocked_view is not None and blocked_view.adoption is None
    assert blocked_view.readiness is not PlanReadiness.READY_FOR_MANUAL_EXECUTION

    # 换成新的有效完整依据后可以完成协调；原更正请求仍返回首次回执。
    valid_basis = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=6,
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=20),
            trade_ref="trade-a",
        ),
    )
    valid = _close(
        plan_ref,
        expected_generation=7,
        execution_feedback_id=valid_basis.feedback_id,
        clarified_feedback_ids=(unknown.feedback_id,),
    )
    valid_receipt = await repository.resolve_commitment(workspace_id, valid)
    assert valid_receipt.remaining_risk is False
    assert valid_receipt.pool_generation == 8
    view = await repository.read_version(workspace_id, plan_ref)
    assert view is not None and view.commitment is not None
    assert view.commitment.risk_hold is False

    _, _, open_final, resolutions_final, relations_final = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    assert open_final == []
    assert len(resolutions_final) == 3
    assert {(row.feedback_id, row.relation_kind) for row in relations_final} == {
        (corrected.feedback_id, "corrected"),
        (unknown.feedback_id, "clarified"),
    }
    assert await repository.resolve_commitment(workspace_id, correction) == correction_receipt
    assert await repository.resolve_commitment(workspace_id, release) == release_receipt


# NN2①：已更正的 10 手误报不能再抬高历史入场上限，真实 1/1 完整成交必须能结算。
@pytest.mark.asyncio
async def test_corrected_history_quantity_does_not_block_valid_close(
    migrated_database: MigratedDatabase,
) -> None:
    workspace_id = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace_id, build_fixture())

    corrected = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=1,
            entry_quantity=Decimal("10"),
            exit_quantity=Decimal("0.1"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=6),
            trade_ref="trade-a",
        ),
    )
    correction_basis = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW + timedelta(seconds=3),
            exit_at=NOW + timedelta(seconds=15),
            trade_ref="trade-b",
        ),
    )
    correction = _close(
        plan_ref,
        expected_generation=3,
        execution_feedback_id=correction_basis.feedback_id,
        corrected_feedback_ids=(corrected.feedback_id,),
    )
    correction_receipt = await repository.resolve_commitment(workspace_id, correction)
    assert correction_receipt.remaining_risk is False

    # 真实 A 先报 1/0.2 的进度形成 open 风险，再以完整 1/1 结算。
    progress = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=4,
            entry_quantity=Decimal("1"),
            exit_quantity=Decimal("0.2"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=7),
            trade_ref="trade-a",
        ),
    )
    complete = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=5,
            entry_quantity=Decimal("1"),
            entry_price=Decimal("100"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=20),
            trade_ref="trade-a",
        ),
    )
    close = _close(
        plan_ref,
        expected_generation=6,
        execution_feedback_id=complete.feedback_id,
    )
    receipt = await repository.resolve_commitment(workspace_id, close)
    assert receipt.remaining_risk is False
    assert receipt.pool_generation == 7

    _, _, open_risk_ids, resolutions, relations = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    assert open_risk_ids == []
    correction_row = _resolution_for(resolutions, correction.request_id)
    close_row = _resolution_for(resolutions, close.request_id)
    assert correction_row.execution_feedback_id == correction_basis.feedback_id
    assert correction_row.declared_settled_feedback_ids == [corrected.feedback_id]
    assert close_row.execution_feedback_id == complete.feedback_id
    assert close_row.declared_settled_feedback_ids == [progress.feedback_id]
    assert {(row.feedback_id, row.relation_kind) for row in relations} == {
        (corrected.feedback_id, "corrected")
    }
    assert await repository.resolve_commitment(workspace_id, correction) == correction_receipt
    assert await repository.resolve_commitment(workspace_id, close) == receipt


# NN2① 反面对照：未更正的大数量仍是历史累计上限，1/1 依据继续被拒绝。
@pytest.mark.asyncio
async def test_uncorrected_history_quantity_still_blocks_close(
    migrated_database: MigratedDatabase,
) -> None:
    workspace_id = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace_id, build_fixture())

    await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=1,
            entry_quantity=Decimal("10"),
            exit_quantity=Decimal("0.1"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=6),
            trade_ref="trade-a",
        ),
    )
    await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_quantity=Decimal("1"),
            exit_quantity=Decimal("0.2"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=7),
            trade_ref="trade-a",
        ),
    )
    complete = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_quantity=Decimal("1"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=20),
            trade_ref="trade-a",
        ),
    )
    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace_id,
            _close(
                plan_ref,
                expected_generation=4,
                execution_feedback_id=complete.feedback_id,
            ),
        )
    assert error.value.code == "plan_closed_feedback_incomplete"

    commitment, pool, open_risk_ids, resolutions, relations = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    assert pool.generation == 4
    assert commitment.risk_hold is True
    assert len(open_risk_ids) == 2
    assert resolutions == [] and relations == []


# NN2②：已更正的带引用 A 误报不再占据身份候选，后来的同参数无引用成交可结算。
@pytest.mark.asyncio
async def test_corrected_history_identity_does_not_block_untagged_close(
    migrated_database: MigratedDatabase,
) -> None:
    workspace_id = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace_id, build_fixture())

    corrected = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.1"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=6),
            trade_ref="trade-a",
        ),
    )
    correction_basis = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW + timedelta(seconds=3),
            exit_at=NOW + timedelta(seconds=15),
            trade_ref="trade-b",
        ),
    )
    correction = _close(
        plan_ref,
        expected_generation=3,
        execution_feedback_id=correction_basis.feedback_id,
        corrected_feedback_ids=(corrected.feedback_id,),
    )
    correction_receipt = await repository.resolve_commitment(workspace_id, correction)
    assert correction_receipt.remaining_risk is False

    progress = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=4,
            exit_quantity=Decimal("0.2"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=7),
        ),
    )
    complete = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=5,
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=20),
        ),
    )
    close = _close(
        plan_ref,
        expected_generation=6,
        execution_feedback_id=complete.feedback_id,
    )
    receipt = await repository.resolve_commitment(workspace_id, close)
    assert receipt.remaining_risk is False
    assert receipt.pool_generation == 7

    _, _, open_risk_ids, resolutions, relations = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    assert open_risk_ids == []
    correction_row = _resolution_for(resolutions, correction.request_id)
    close_row = _resolution_for(resolutions, close.request_id)
    assert correction_row.execution_feedback_id == correction_basis.feedback_id
    assert correction_row.declared_settled_feedback_ids == [corrected.feedback_id]
    assert close_row.execution_feedback_id == complete.feedback_id
    assert close_row.declared_settled_feedback_ids == [progress.feedback_id]
    assert {(row.feedback_id, row.relation_kind) for row in relations} == {
        (corrected.feedback_id, "corrected")
    }
    assert await repository.resolve_commitment(workspace_id, correction) == correction_receipt
    assert await repository.resolve_commitment(workspace_id, close) == receipt


# NN2② 反面对照：未更正的带引用与无引用同参数成交仍属不同身份，不能自动归属。
@pytest.mark.asyncio
async def test_uncorrected_mixed_identity_still_blocks_untagged_close(
    migrated_database: MigratedDatabase,
) -> None:
    workspace_id = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace_id, build_fixture())

    await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.1"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=6),
            trade_ref="trade-a",
        ),
    )
    await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=2,
            exit_quantity=Decimal("0.2"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=7),
        ),
    )
    complete = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=20),
        ),
    )
    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace_id,
            _close(
                plan_ref,
                expected_generation=4,
                execution_feedback_id=complete.feedback_id,
            ),
        )
    assert error.value.code == "plan_closed_feedback_incomplete"

    commitment, pool, open_risk_ids, resolutions, relations = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    assert pool.generation == 4
    assert commitment.risk_hold is True
    assert len(open_risk_ids) == 2
    assert resolutions == [] and relations == []


# NN2② 的半程对照：同一请求内声明的更正也必须在身份候选中排除。
# 旧误报带引用 A，真实成交无引用但入场参数相同；显式更正后应能唯一归属。
@pytest.mark.asyncio
async def test_current_request_correction_excludes_identity_candidate(
    migrated_database: MigratedDatabase,
) -> None:
    workspace_id = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace_id, build_fixture())

    corrected = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.1"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=6),
            trade_ref="trade-a",
        ),
    )
    progress = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=2,
            exit_quantity=Decimal("0.2"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=7),
        ),
    )
    complete = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=20),
        ),
    )
    close = _close(
        plan_ref,
        expected_generation=4,
        execution_feedback_id=complete.feedback_id,
        corrected_feedback_ids=(corrected.feedback_id,),
    )
    receipt = await repository.resolve_commitment(workspace_id, close)
    assert receipt.remaining_risk is False
    assert receipt.pool_generation == 5

    _, _, open_risk_ids, resolutions, relations = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    assert open_risk_ids == []
    close_row = _resolution_for(resolutions, close.request_id)
    assert close_row.execution_feedback_id == complete.feedback_id
    assert close_row.declared_corrected_feedback_ids == [corrected.feedback_id]
    assert set(close_row.declared_settled_feedback_ids) == {
        corrected.feedback_id,
        progress.feedback_id,
    }
    assert {(row.feedback_id, row.relation_kind) for row in relations} == {
        (corrected.feedback_id, "corrected")
    }
    assert await repository.resolve_commitment(workspace_id, close) == receipt


# NN2③：同参数旧误报已更正时，数据库唯一性触发器只应统计剩余有效风险与身份。
# 该用例的仓储历史集合本身只有一个无引用身份，成功依赖触发器排除历史 corrected 行。
@pytest.mark.asyncio
async def test_corrected_same_parameter_history_uses_only_valid_database_candidates(
    migrated_database: MigratedDatabase,
) -> None:
    workspace_id = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace_id, build_fixture())

    corrected = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=1,
            exit_quantity=Decimal("0.1"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=6),
        ),
    )
    correction_basis = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=2,
            entry_at=NOW + timedelta(seconds=3),
            exit_at=NOW + timedelta(seconds=15),
            trade_ref="trade-a",
        ),
    )
    correction = _close(
        plan_ref,
        expected_generation=3,
        execution_feedback_id=correction_basis.feedback_id,
        corrected_feedback_ids=(corrected.feedback_id,),
    )
    correction_receipt = await repository.resolve_commitment(workspace_id, correction)
    assert correction_receipt.remaining_risk is False

    progress = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=4,
            exit_quantity=Decimal("0.2"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=7),
        ),
    )
    complete = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=5,
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=20),
        ),
    )
    close = _close(
        plan_ref,
        expected_generation=6,
        execution_feedback_id=complete.feedback_id,
    )
    receipt = await repository.resolve_commitment(workspace_id, close)
    assert receipt.remaining_risk is False
    assert receipt.pool_generation == 7

    _, _, open_risk_ids, resolutions, relations = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    # 更正后同参数只剩 progress 一条 open 风险；若触发器仍把 corrected 计入，
    # 提交会以 multiple risk facts 失败，而不是返回本回执。
    assert open_risk_ids == []
    correction_row = _resolution_for(resolutions, correction.request_id)
    close_row = _resolution_for(resolutions, close.request_id)
    assert correction_row.execution_feedback_id == correction_basis.feedback_id
    assert correction_row.declared_settled_feedback_ids == [corrected.feedback_id]
    assert close_row.execution_feedback_id == complete.feedback_id
    assert close_row.declared_settled_feedback_ids == [progress.feedback_id]
    assert {(row.feedback_id, row.relation_kind) for row in relations} == {
        (corrected.feedback_id, "corrected")
    }
    assert await repository.resolve_commitment(workspace_id, correction) == correction_receipt
    assert await repository.resolve_commitment(workspace_id, close) == receipt


# MM2：真实字符串 untagged/null/ref:null 与缺失引用使用不同身份键。
# 仓储先拒绝无引用依据的混合归属；直接写处理行再触发数据库延迟校验，确认
# 数据库也不会把这些字符串当成 NULL 而把两笔成交合并为唯一候选。
@pytest.mark.asyncio
@pytest.mark.parametrize("trade_ref", ["untagged", "null", "ref:null"])
async def test_untagged_literal_is_distinct_from_missing_reference_in_database(
    migrated_database: MigratedDatabase,
    trade_ref: str,
) -> None:
    workspace_id = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace_id, build_fixture())

    await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=1,
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=15),
            trade_ref=trade_ref,
        ),
    )
    progress = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=2,
            exit_quantity=Decimal("0.2"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=7),
        ),
    )
    complete = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=3,
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=20),
        ),
    )
    with pytest.raises(ManualPlanConflictError) as error:
        await repository.resolve_commitment(
            workspace_id,
            _close(
                plan_ref,
                expected_generation=4,
                execution_feedback_id=complete.feedback_id,
            ),
        )
    assert error.value.code == "plan_closed_feedback_incomplete"

    resolution_id = uuid4()
    timestamp = NOW + timedelta(seconds=41)
    with pytest.raises(DBAPIError, match="multiple trade identities"):
        async with migrated_database.session_factory() as session:
            commitment = await session.scalar(
                select(ManualPlanCommitmentRecord).where(
                    ManualPlanCommitmentRecord.plan_id == fixture.plan.plan_id
                )
            )
            assert commitment is not None
            await session.execute(
                insert(ManualPlanCommitmentResolutionRecord).values(
                    id=resolution_id,
                    workspace_id=workspace_id,
                    pool_id=commitment.pool_id,
                    commitment_id=commitment.id,
                    plan_id=fixture.plan.plan_id,
                    sequence=1,
                    request_id=uuid4(),
                    request_sha256="a" * 64,
                    kind=CommitmentResolutionKind.CLOSED_AFTER_EXECUTION.value,
                    user_statement="直接写库验证身份键",
                    pool_generation=5,
                    execution_feedback_id=complete.feedback_id,
                    declared_settled_feedback_ids=[progress.feedback_id],
                    remaining_risk=False,
                    created_at=timestamp,
                )
            )
            await session.execute(
                update(ManualPlanRiskFeedbackRecord)
                .where(ManualPlanRiskFeedbackRecord.feedback_id == progress.feedback_id)
                .values(resolution_id=resolution_id, resolved_at=timestamp)
            )
            await session.commit()

    # 延迟触发器失败后整个直接写库事务回滚，风险行和池代次保持原值。
    async with migrated_database.session_factory() as session:
        resolved_at = await session.scalar(
            select(ManualPlanRiskFeedbackRecord.resolved_at).where(
                ManualPlanRiskFeedbackRecord.feedback_id == progress.feedback_id
            )
        )
        resolution_count = await session.scalar(
            select(func.count())
            .select_from(ManualPlanCommitmentResolutionRecord)
            .where(ManualPlanCommitmentResolutionRecord.plan_id == fixture.plan.plan_id)
        )
    assert resolved_at is None
    assert resolution_count == 0


# MM3：即使没有普通 open 风险行（或只有本次显式澄清的未知），历史累计数量仍必须被覆盖。
# 1 手依据继续拒绝且不推进代次；10/10 依据可结算，显式澄清同时留下审计关联。
@pytest.mark.asyncio
@pytest.mark.parametrize("clarify", [False, True])
@pytest.mark.parametrize("covered", [False, True])
async def test_history_quantity_applies_without_ordinary_open_risk(
    migrated_database: MigratedDatabase,
    clarify: bool,
    covered: bool,
) -> None:
    workspace_id = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace_id, build_fixture())

    history = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=1,
            entry_quantity=Decimal("10"),
            exit_quantity=Decimal("10"),
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=12),
            trade_ref="trade-a",
        ),
    )
    generation = history.pool_generation
    clarified = None
    if clarify:
        clarified = await repository.record_feedback(
            workspace_id,
            _unknown(plan_ref, expected_generation=generation, trade_ref="trade-a"),
        )
        generation = clarified.pool_generation
    quantity = Decimal("10") if covered else Decimal("1")
    complete = await repository.record_feedback(
        workspace_id,
        _feedback(
            plan_ref,
            expected_generation=generation,
            entry_quantity=quantity,
            exit_quantity=quantity,
            entry_at=NOW + timedelta(seconds=2),
            exit_at=NOW + timedelta(seconds=20),
            trade_ref="trade-a",
        ),
    )
    generation = complete.pool_generation
    clarified_ids = () if clarified is None else (clarified.feedback_id,)
    command = _close(
        plan_ref,
        expected_generation=generation,
        execution_feedback_id=complete.feedback_id,
        clarified_feedback_ids=clarified_ids,
    )

    if not covered:
        with pytest.raises(ManualPlanConflictError) as error:
            await repository.resolve_commitment(workspace_id, command)
        assert error.value.code == "plan_closed_feedback_incomplete"
        commitment, pool, open_risk_ids, resolutions, relations = await _snapshot(
            migrated_database,
            workspace_id=workspace_id,
            plan_id=fixture.plan.plan_id,
        )
        assert pool.generation == generation
        assert resolutions == [] and relations == []
        if clarified is None:
            # 该分支没有任何 open 风险行，仍由历史累计数量拒绝。
            assert open_risk_ids == []
        else:
            assert commitment.risk_hold is True
            assert open_risk_ids == [clarified.feedback_id]
        return

    receipt = await repository.resolve_commitment(workspace_id, command)
    assert receipt.remaining_risk is False
    assert receipt.pool_generation == generation + 1
    _, _, open_risk_ids, _, relations = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    assert open_risk_ids == []
    expected_relations: set[tuple[UUID, str]] = set()
    if clarified is not None:
        expected_relations.add((clarified.feedback_id, "clarified"))
    assert {(row.feedback_id, row.relation_kind) for row in relations} == expected_relations
    assert await repository.resolve_commitment(workspace_id, command) == receipt


# A/B 回归：任一笔先平都只结算本组，首笔保留 hold、末笔解除，两个历史回执均可重放。
@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["trade-a", "trade-b"])
async def test_two_trade_groups_settle_independently_and_replay(
    migrated_database: MigratedDatabase,
    first: str,
) -> None:
    workspace_id = uuid4()
    repository = _plans(migrated_database)
    _, plan_ref, fixture = await _adopt_plan(migrated_database, workspace_id, build_fixture())

    progress: dict[str, UUID] = {}
    complete: dict[str, UUID] = {}
    for index, trade_ref in enumerate(("trade-a", "trade-b")):
        partial = await repository.record_feedback(
            workspace_id,
            _feedback(
                plan_ref,
                expected_generation=1 + index * 2,
                exit_quantity=Decimal("0.1"),
                entry_at=NOW + timedelta(seconds=1 + index * 2),
                exit_at=NOW + timedelta(seconds=5 + index),
                trade_ref=trade_ref,
            ),
        )
        full = await repository.record_feedback(
            workspace_id,
            _feedback(
                plan_ref,
                expected_generation=2 + index * 2,
                entry_at=NOW + timedelta(seconds=2 + index * 2),
                exit_at=NOW + timedelta(seconds=20 + index),
                trade_ref=trade_ref,
            ),
        )
        progress[trade_ref] = partial.feedback_id
        complete[trade_ref] = full.feedback_id

    order = (first, "trade-b" if first == "trade-a" else "trade-a")
    history: list[tuple[str, CommitmentResolution, CommitmentResolutionReceipt]] = []
    for position, trade_ref in enumerate(order):
        command = _close(
            plan_ref,
            expected_generation=5 + position,
            execution_feedback_id=complete[trade_ref],
        )
        receipt = await repository.resolve_commitment(workspace_id, command)
        assert receipt.remaining_risk is (position == 0)
        view = await repository.read_version(workspace_id, plan_ref)
        assert view is not None and view.commitment is not None
        assert view.commitment.risk_hold is (position == 0)
        history.append((trade_ref, command, receipt))

    _, _, open_risk_ids, resolutions, _ = await _snapshot(
        migrated_database,
        workspace_id=workspace_id,
        plan_id=fixture.plan.plan_id,
    )
    assert open_risk_ids == []
    settled_by_resolution = {
        row.request_id: row.declared_settled_feedback_ids for row in resolutions
    }
    for trade_ref, command, _ in history:
        assert settled_by_resolution[command.request_id] == [progress[trade_ref]]
    for _, command, receipt in history:
        assert await repository.resolve_commitment(workspace_id, command) == receipt
