# 用 PostgreSQL 事务实现 C3 本地规划输入仓储：唯一资金池、代次递增、请求幂等和不可变版本。
# 写入顺序固定为请求锁 -> 资金池行锁 -> 时间采样 -> 版本构建 -> 请求结果；同一事务提交。
# 事务在持久化边界采样服务端时间；客户端时间、旧 ref 或旧 generation 不能推进业务。
# 该仓储不访问交易所、账户、模型或执行服务，只从本地资料和已冻结公开规则读取。
from __future__ import annotations

import copy
import re
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext
from typing import cast
from uuid import UUID, uuid4

from pydantic import JsonValue, ValidationError
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.infrastructure.persistence.models.planning_inputs import (
    PlanningCostRecord,
    PlanningInputRequestRecord,
    PlanningPoolRecord,
    PlanningProfileRecord,
    PlanningRiskPolicyRecord,
    PlanningVenueRuleRecord,
)
from app.shared.agent_types import (
    JsonObject,
    ProductKey,
    VersionRef,
    parse_decimal_text,
    require_utc,
    sha256_json,
)
from app.trade_planning.input_repository import (
    CurrentPlanningInputs,
    CurrentPlanningView,
    PlanningPool,
)
from app.trade_planning.inputs import (
    PROFILE_VALIDITY,
    VENUE_RULE_VALIDITY,
    CostAssumptions,
    CostAssumptionsDraft,
    MarginEvidence,
    MarginEvidenceDraft,
    PlanningGenerationConflictError,
    PlanningInputError,
    PlanningInputExpiredError,
    PlanningIntegrityError,
    PlanningLegacySnapshotError,
    PlanningProfileDraft,
    PlanningProfileSnapshot,
    PlanningRepositoryError,
    PlanningRequestConflictError,
    PlanningRiskPolicy,
    PlanningRiskPolicyDraft,
    QuantityUnit,
    VenueRuleSnapshot,
    _seal_snapshot,  # pyright: ignore[reportPrivateUsage]
)

_ACTION_CREATE_PROFILE = "create_profile"
_ACTION_CREATE_POLICY = "create_policy"
_ACTION_REFRESH_RULES = "refresh_venue_rules"


# 请求重放快照只保留已提交 JSON 结果，不暴露 ORM 会话或异常。
class _RequestSnapshot:
    def __init__(self, result: dict[str, object] | None) -> None:
        self.result = result


# SQL 规划输入仓储；clock 可注入以稳定资料/规则时效和订单记录时间。
class SqlAlchemyPlanningInputRepository:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._factory = session_factory
        self._clock = clock or (lambda: datetime.now(UTC))

    # 服务端时间必须带时区 UTC；所有时效与审计判断使用同一时钟。
    def _now(self) -> datetime:
        return require_utc(self._clock())

    # 读取当前资金池；不存在返回 None，由调用方以 expected_generation=0 创建。
    async def get_pool(self, workspace_id: UUID) -> PlanningPool | None:
        try:
            async with self._factory() as session:
                row = await session.scalar(
                    select(PlanningPoolRecord).where(
                        PlanningPoolRecord.workspace_id == workspace_id
                    )
                )
        except SQLAlchemyError:
            raise PlanningRepositoryError("规划资金池读取不可用") from None
        if row is None:
            return None
        return PlanningPool(
            pool_id=row.id,
            workspace_id=row.workspace_id,
            generation=row.generation,
        )

    # 创建不可变资料版本；同一 request_id 重放返回原结果，generation 不符拒绝。
    async def create_profile(
        self,
        workspace_id: UUID,
        draft: PlanningProfileDraft,
        *,
        request_id: UUID,
        expected_generation: int,
    ) -> PlanningProfileSnapshot:
        draft_payload = _draft_payload(draft)
        request_shas = _profile_request_shas(
            workspace_id,
            draft_payload,
            expected_generation,
        )
        request_sha = request_shas[0]
        try:
            async with self._factory() as session, session.begin():
                await _lock_request(session, request_id)
                replay = await _load_request(
                    session,
                    request_id,
                    workspace_id,
                    _ACTION_CREATE_PROFILE,
                    request_shas,
                )
                if replay is not None:
                    return _profile_result(replay)
                # 重放未命中才进入新版首次写入；这里执行严格冷却语义。
                draft.require_current_semantics()
                pool = await _ensure_pool(session, workspace_id, self._now())
                if pool.generation != expected_generation:
                    raise PlanningGenerationConflictError("规划资金池代次已变化，请重新读取")
                now = self._now()
                cost = _build_cost(draft.costs, now)
                margin = _build_margin(draft.margin_evidence, now)
                profile_generation = pool.generation + 1
                expires_at = _profile_expiry(now, cost, margin)
                profile = PlanningProfileSnapshot.build(
                    version_id=uuid4(),
                    pool_id=pool.id,
                    pool_generation=profile_generation,
                    draft=draft,
                    margin_evidence=margin,
                    costs_ref=None if cost is None else cost.ref,
                    declared_at=now,
                    expires_at=expires_at,
                )
                if cost is not None:
                    session.add(
                        _cost_row(
                            cost,
                            workspace_id=workspace_id,
                            pool_id=pool.id,
                            pool_generation=profile_generation,
                            now=now,
                        )
                    )
                session.add(
                    _profile_row(
                        profile,
                        workspace_id=workspace_id,
                        pool_id=pool.id,
                        now=now,
                    )
                )
                pool.generation = profile_generation
                pool.updated_at = now
                _store_request(
                    session,
                    request_id=request_id,
                    workspace_id=workspace_id,
                    action=_ACTION_CREATE_PROFILE,
                    request_sha256=request_sha,
                    result=_snapshot_payload(profile),
                    now=now,
                )
            return profile
        except IntegrityError:
            replayed = await self._replay_request(
                request_id,
                workspace_id,
                _ACTION_CREATE_PROFILE,
                request_shas,
            )
            if replayed is not None:
                return _profile_result(replayed)
            raise PlanningGenerationConflictError("规划资料写入冲突，请重新读取") from None
        except SQLAlchemyError:
            raise PlanningRepositoryError("规划资料写入不可用") from None

    # 创建风险政策版本；政策缺项允许保存，但不会通过 resolve_refs 的完整检查。
    async def create_policy(
        self,
        workspace_id: UUID,
        draft: PlanningRiskPolicyDraft,
        *,
        request_id: UUID,
        expected_generation: int,
    ) -> PlanningRiskPolicy:
        draft_payload = _draft_payload(draft)
        request_sha = _request_sha(
            _ACTION_CREATE_POLICY,
            workspace_id,
            {"draft": draft_payload, "expectedGeneration": expected_generation},
        )
        try:
            async with self._factory() as session, session.begin():
                await _lock_request(session, request_id)
                replay = await _load_request(
                    session,
                    request_id,
                    workspace_id,
                    _ACTION_CREATE_POLICY,
                    request_sha,
                )
                if replay is not None:
                    return _policy_result(replay)
                pool = await _ensure_pool(session, workspace_id, self._now())
                if pool.generation != expected_generation:
                    raise PlanningGenerationConflictError("规划资金池代次已变化，请重新读取")
                now = self._now()
                policy_generation = pool.generation + 1
                policy = PlanningRiskPolicy.build(
                    version_id=uuid4(),
                    pool_id=pool.id,
                    pool_generation=policy_generation,
                    draft=draft,
                    declared_at=now,
                )
                session.add(
                    _policy_row(
                        policy,
                        workspace_id=workspace_id,
                        pool_id=pool.id,
                        now=now,
                    )
                )
                pool.generation = policy_generation
                pool.updated_at = now
                _store_request(
                    session,
                    request_id=request_id,
                    workspace_id=workspace_id,
                    action=_ACTION_CREATE_POLICY,
                    request_sha256=request_sha,
                    result=_snapshot_payload(policy),
                    now=now,
                )
            return policy
        except IntegrityError:
            replayed = await self._replay_request(
                request_id,
                workspace_id,
                _ACTION_CREATE_POLICY,
                request_sha,
            )
            if replayed is not None:
                return _policy_result(replayed)
            raise PlanningGenerationConflictError("风险政策写入冲突，请重新读取") from None
        except SQLAlchemyError:
            raise PlanningRepositoryError("风险政策写入不可用") from None

    # 在重新读取公开源之前检查已提交请求；锁与请求冲突检查保持和首次写入一致。
    # 该方法不替代 record_venue_rules 的写入锁，只用于避免已提交请求依赖当前上游可用性。
    async def replay_venue_rules(
        self,
        workspace_id: UUID,
        product: ProductKey,
        *,
        request_id: UUID,
    ) -> VenueRuleSnapshot | None:
        request_sha = _rule_request_sha(workspace_id, product)
        try:
            async with self._factory() as session, session.begin():
                await _lock_request(session, request_id)
                replay = await _load_request(
                    session,
                    request_id,
                    workspace_id,
                    _ACTION_REFRESH_RULES,
                    request_sha,
                )
                if replay is None:
                    return None
                return _rule_result(replay)
        except SQLAlchemyError:
            raise PlanningRepositoryError("公开规则重放读取不可用") from None

    # 冻结公开规则快照；新规则推进共享代次，使旧核验在读取时立即过期。
    async def record_venue_rules(
        self,
        workspace_id: UUID,
        snapshot: VenueRuleSnapshot,
        *,
        request_id: UUID,
    ) -> VenueRuleSnapshot:
        snapshot_payload = _snapshot_payload(snapshot)
        request_sha = _rule_request_sha(workspace_id, snapshot.product)
        try:
            async with self._factory() as session, session.begin():
                await _lock_request(session, request_id)
                replay = await _load_request(
                    session,
                    request_id,
                    workspace_id,
                    _ACTION_REFRESH_RULES,
                    request_sha,
                )
                if replay is not None:
                    return _rule_result(replay)
                pool = await _ensure_pool(session, workspace_id, self._now())
                now = self._now()
                if snapshot.expires_at <= now:
                    raise PlanningInputExpiredError("公开规则快照在写入前已过期")
                rule_generation = pool.generation + 1
                session.add(
                    _rule_row(
                        snapshot,
                        workspace_id=workspace_id,
                        pool_generation=rule_generation,
                        now=now,
                    )
                )
                pool.generation = rule_generation
                pool.updated_at = now
                _store_request(
                    session,
                    request_id=request_id,
                    workspace_id=workspace_id,
                    action=_ACTION_REFRESH_RULES,
                    request_sha256=request_sha,
                    result=snapshot_payload,
                    now=now,
                )
            return snapshot
        except IntegrityError:
            replayed = await self._replay_request(
                request_id,
                workspace_id,
                _ACTION_REFRESH_RULES,
                request_sha,
            )
            if replayed is not None:
                return _rule_result(replayed)
            raise PlanningRepositoryError("公开规则写入冲突") from None
        except SQLAlchemyError:
            raise PlanningRepositoryError("公开规则写入不可用") from None

    # 读取当前最新资料；不要求已有政策/规则，供 GET 在首次补录阶段显示精确版本。
    async def get_current_profile(
        self,
        workspace_id: UUID,
    ) -> PlanningProfileSnapshot | None:
        try:
            async with self._factory() as session:
                row = await session.scalar(
                    select(PlanningProfileRecord)
                    .where(PlanningProfileRecord.workspace_id == workspace_id)
                    .order_by(
                        PlanningProfileRecord.pool_generation.desc(),
                        PlanningProfileRecord.created_at.desc(),
                        PlanningProfileRecord.id.desc(),
                    )
                    .limit(1)
                )
                return None if row is None else _profile_from_row(row)
        except PlanningInputError:
            # legacy/完整性错误必须保留领域身份，不能被包装成 503 不可用。
            raise
        except (ValidationError, ValueError, TypeError) as error:
            raise PlanningRepositoryError("当前规划资料读取校验失败") from error
        except SQLAlchemyError:
            raise PlanningRepositoryError("当前规划资料读取不可用") from None

    # 读取当前最新政策；即使尚无 profile 也能重读已创建政策，避免组合查询吞掉状态。
    async def get_current_policy(
        self,
        workspace_id: UUID,
    ) -> PlanningRiskPolicy | None:
        try:
            async with self._factory() as session:
                row = await session.scalar(
                    select(PlanningRiskPolicyRecord)
                    .where(PlanningRiskPolicyRecord.workspace_id == workspace_id)
                    .order_by(
                        PlanningRiskPolicyRecord.pool_generation.desc(),
                        PlanningRiskPolicyRecord.created_at.desc(),
                        PlanningRiskPolicyRecord.id.desc(),
                    )
                    .limit(1)
                )
                return None if row is None else _policy_from_row(row)
        except PlanningInputError:
            # legacy/完整性错误必须保留领域身份，不能被包装成 503 不可用。
            raise
        except (ValidationError, ValueError, TypeError) as error:
            raise PlanningRepositoryError("当前风险政策读取校验失败") from error
        except SQLAlchemyError:
            raise PlanningRepositoryError("当前风险政策读取不可用") from None

    # 一致性读取当前池与资料视图；池代次和资料组合来自同一事务与同一读取锁。
    # 三态：无池（pool=None/current=None）、有池但无资料（pool!=None/current=None）、
    # 有资料（current 可能仍缺政策/规则/成本，由服务层按完整性判定 refs）。
    async def resolve_current_view(self, workspace_id: UUID) -> CurrentPlanningView:
        try:
            async with self._factory() as session, session.begin():
                pool_row = await session.scalar(
                    select(PlanningPoolRecord)
                    .where(PlanningPoolRecord.workspace_id == workspace_id)
                    .with_for_update(read=True)
                )
                if pool_row is None:
                    return CurrentPlanningView(pool=None, current=None)
                pool = PlanningPool(
                    pool_id=pool_row.id,
                    workspace_id=pool_row.workspace_id,
                    generation=pool_row.generation,
                )
                profile_row = await session.scalar(
                    select(PlanningProfileRecord)
                    .where(PlanningProfileRecord.workspace_id == workspace_id)
                    .order_by(
                        PlanningProfileRecord.pool_generation.desc(),
                        PlanningProfileRecord.created_at.desc(),
                        PlanningProfileRecord.id.desc(),
                    )
                    .limit(1)
                )
                if profile_row is None:
                    return CurrentPlanningView(pool=pool, current=None)
                legacy = False
                profile: PlanningProfileSnapshot | None = None
                raw_profile: dict[str, object] | None = None
                try:
                    profile = _profile_from_row(profile_row)
                except PlanningLegacySnapshotError:
                    # 保留已确认的 legacy 状态，但仍继续核对政策/规则/成本引用。
                    legacy = True
                    raw_profile, _ = _raw_snapshot_parts(profile_row)

                if profile is not None:
                    product = profile.product
                    costs_ref = profile.costs_ref
                else:
                    if raw_profile is None:
                        raise PlanningIntegrityError("规划资料正文缺失")
                    product_payload = raw_profile.get("product")
                    if not isinstance(product_payload, dict):
                        raise PlanningIntegrityError("规划资料产品字段无效")
                    try:
                        product = ProductKey.model_validate(product_payload)
                    except ValidationError:
                        raise PlanningIntegrityError("规划资料产品字段无效") from None
                    raw_costs_ref = raw_profile.get("costs_ref")
                    if raw_costs_ref is None:
                        costs_ref = None
                    else:
                        try:
                            costs_ref = VersionRef.model_validate(raw_costs_ref)
                        except ValidationError:
                            raise PlanningIntegrityError("规划资料成本引用无效") from None

                policy_row = await session.scalar(
                    select(PlanningRiskPolicyRecord)
                    .where(PlanningRiskPolicyRecord.workspace_id == workspace_id)
                    .order_by(
                        PlanningRiskPolicyRecord.pool_generation.desc(),
                        PlanningRiskPolicyRecord.created_at.desc(),
                        PlanningRiskPolicyRecord.id.desc(),
                    )
                    .limit(1)
                )
                policy = None
                if policy_row is not None:
                    try:
                        policy = _policy_from_row(policy_row)
                    except PlanningLegacySnapshotError:
                        legacy = True

                rules_row = await session.scalar(
                    select(PlanningVenueRuleRecord)
                    .where(
                        PlanningVenueRuleRecord.workspace_id == workspace_id,
                        PlanningVenueRuleRecord.venue == product.venue,
                        PlanningVenueRuleRecord.symbol == str(product.symbol),
                    )
                    .order_by(
                        PlanningVenueRuleRecord.pool_generation.desc(),
                        PlanningVenueRuleRecord.created_at.desc(),
                        PlanningVenueRuleRecord.id.desc(),
                    )
                    .limit(1)
                )
                rules = None
                if rules_row is not None:
                    try:
                        rules = _rule_from_row(rules_row)
                    except PlanningLegacySnapshotError:
                        legacy = True

                costs = None
                if costs_ref is not None:
                    cost_row = await session.get(PlanningCostRecord, costs_ref.version_id)
                    if cost_row is None or cost_row.workspace_id != workspace_id:
                        raise PlanningIntegrityError("规划资料引用的成本版本不存在")
                    try:
                        costs = _cost_from_row(cost_row)
                    except PlanningLegacySnapshotError:
                        legacy = True
                        _, raw_cost_ref = _raw_snapshot_parts(cost_row)
                        try:
                            stored_cost_ref = VersionRef.model_validate(raw_cost_ref)
                        except ValidationError:
                            raise PlanningIntegrityError("成本版本引用无效") from None
                        if stored_cost_ref != costs_ref:
                            raise PlanningIntegrityError("成本版本指纹与资料引用不一致")
                    else:
                        if costs.ref != costs_ref:
                            raise PlanningIntegrityError("成本版本指纹与资料引用不一致")

                if legacy or profile is None:
                    # 纯 legacy 或部分行 legacy 都不能生成 refs；池代次仍返回给页面。
                    return CurrentPlanningView(pool=pool, current=None, legacy=True)
                return CurrentPlanningView(
                    pool=pool,
                    current=CurrentPlanningInputs(
                        pool=pool,
                        profile=profile,
                        policy=policy,
                        venue_rules=rules,
                        costs=costs,
                    ),
                )
        except SQLAlchemyError:
            raise PlanningRepositoryError("规划资料读取不可用") from None

    # 保留原组合读取接口；没有池或资料时返回 None，调用方不能据此区分三态。
    # 旧版快照必须显式报错，不能让规划服务把“不可解码”误当成“尚未录入”。
    async def resolve_current(self, workspace_id: UUID) -> CurrentPlanningInputs | None:
        view = await self.resolve_current_view(workspace_id)
        if view.legacy:
            raise PlanningLegacySnapshotError("当前规划资料包含旧版不可变快照，请创建新版本")
        return view.current

    # 按精确 ref 读取历史资料版本；工作台不匹配按不存在处理。
    async def get_profile(
        self, workspace_id: UUID, ref: VersionRef
    ) -> PlanningProfileSnapshot | None:
        try:
            async with self._factory() as session:
                row = await session.get(PlanningProfileRecord, ref.version_id)
        except SQLAlchemyError:
            raise PlanningRepositoryError("规划资料读取不可用") from None
        if row is None or row.workspace_id != workspace_id:
            return None
        profile = _profile_from_row(row)
        if profile.ref != ref:
            raise PlanningIntegrityError("规划资料引用与历史版本不一致")
        return profile

    async def get_policy(self, workspace_id: UUID, ref: VersionRef) -> PlanningRiskPolicy | None:
        try:
            async with self._factory() as session:
                row = await session.get(PlanningRiskPolicyRecord, ref.version_id)
        except SQLAlchemyError:
            raise PlanningRepositoryError("风险政策读取不可用") from None
        if row is None or row.workspace_id != workspace_id:
            return None
        policy = _policy_from_row(row)
        if policy.ref != ref:
            raise PlanningIntegrityError("风险政策引用与历史版本不一致")
        return policy

    async def get_venue_rules(
        self, workspace_id: UUID, ref: VersionRef
    ) -> VenueRuleSnapshot | None:
        try:
            async with self._factory() as session:
                row = await session.get(PlanningVenueRuleRecord, ref.version_id)
        except SQLAlchemyError:
            raise PlanningRepositoryError("公开规则读取不可用") from None
        if row is None or row.workspace_id != workspace_id:
            return None
        rules = _rule_from_row(row)
        if rules.ref != ref:
            raise PlanningIntegrityError("公开规则引用与历史版本不一致")
        return rules

    async def get_costs(self, workspace_id: UUID, ref: VersionRef | None) -> CostAssumptions | None:
        if ref is None:
            return None
        try:
            async with self._factory() as session:
                row = await session.get(PlanningCostRecord, ref.version_id)
        except SQLAlchemyError:
            raise PlanningRepositoryError("成本资料读取不可用") from None
        if row is None or row.workspace_id != workspace_id:
            return None
        costs = _cost_from_row(row)
        if costs.ref != ref:
            raise PlanningIntegrityError("成本资料引用与历史版本不一致")
        return costs

    # 并发相同请求在唯一约束上失败后重读已提交结果；内容不同按冲突处理。
    async def _replay_request(
        self,
        request_id: UUID,
        workspace_id: UUID,
        action: str,
        request_sha: str | tuple[str, ...],
    ) -> _RequestSnapshot | None:
        try:
            async with self._factory() as session:
                return await _load_request(session, request_id, workspace_id, action, request_sha)
        except SQLAlchemyError:
            return None


# 创建或锁定工作台资金池；INSERT ... ON CONFLICT 处理并发首建，随后行锁串行化代次。
async def _ensure_pool(
    session: AsyncSession,
    workspace_id: UUID,
    now: datetime,
) -> PlanningPoolRecord:
    await session.execute(
        pg_insert(PlanningPoolRecord)
        .values(
            id=uuid4(),
            workspace_id=workspace_id,
            generation=0,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(index_elements=["workspace_id"])
    )
    row = await session.scalar(
        select(PlanningPoolRecord)
        .where(PlanningPoolRecord.workspace_id == workspace_id)
        .with_for_update()
    )
    if row is None:
        raise PlanningRepositoryError("规划资金池创建后不可读取")
    return row


# 冻结成本版本；用户声明有效期与本地 15 分钟取较早者。
def _build_cost(draft: CostAssumptionsDraft | None, now: datetime) -> CostAssumptions | None:
    if draft is None:
        return None
    if draft.valid_until <= now:
        raise PlanningInputExpiredError("成本资料已过期")
    expires_at = min(now + PROFILE_VALIDITY, draft.valid_until)
    return CostAssumptions.build(
        version_id=uuid4(),
        draft=draft,
        declared_at=now,
        expires_at=expires_at,
    )


# 冻结保证金证据；用户声明有效期与本地 15 分钟取较早者。
def _build_margin(
    draft: MarginEvidenceDraft | None,
    now: datetime,
) -> MarginEvidence | None:
    if draft is None:
        return None
    if draft.valid_until <= now:
        raise PlanningInputExpiredError("保证金证据已过期")
    expires_at = min(now + PROFILE_VALIDITY, draft.valid_until)
    return MarginEvidence.build(
        draft=draft,
        declared_at=now,
        expires_at=expires_at,
    )


# 资料整体有效期取本地 15 分钟、成本与保证金证据的较早者。
def _profile_expiry(
    now: datetime,
    cost: CostAssumptions | None,
    margin: MarginEvidence | None,
) -> datetime:
    candidates = [now + PROFILE_VALIDITY]
    if cost is not None:
        candidates.append(cost.expires_at)
    if margin is not None:
        candidates.append(margin.expires_at)
    return min(candidates)


# 资料行构造；document 保存完整快照，sha256/时间列用于索引和触发器一致性。
def _profile_row(
    profile: PlanningProfileSnapshot,
    *,
    workspace_id: UUID,
    pool_id: UUID,
    now: datetime,
) -> PlanningProfileRecord:
    return PlanningProfileRecord(
        id=profile.ref.version_id,
        workspace_id=workspace_id,
        pool_id=pool_id,
        pool_generation=profile.pool_generation,
        document=_snapshot_payload(profile),
        sha256=profile.ref.sha256,
        declared_at=profile.declared_at,
        expires_at=profile.expires_at,
        created_at=now,
    )


def _policy_row(
    policy: PlanningRiskPolicy,
    *,
    workspace_id: UUID,
    pool_id: UUID,
    now: datetime,
) -> PlanningRiskPolicyRecord:
    return PlanningRiskPolicyRecord(
        id=policy.ref.version_id,
        workspace_id=workspace_id,
        pool_id=pool_id,
        pool_generation=policy.pool_generation,
        document=_snapshot_payload(policy),
        sha256=policy.ref.sha256,
        declared_at=policy.declared_at,
        created_at=now,
    )


def _cost_row(
    costs: CostAssumptions,
    *,
    workspace_id: UUID,
    pool_id: UUID,
    pool_generation: int,
    now: datetime,
) -> PlanningCostRecord:
    return PlanningCostRecord(
        id=costs.ref.version_id,
        workspace_id=workspace_id,
        pool_id=pool_id,
        pool_generation=pool_generation,
        document=_snapshot_payload(costs),
        sha256=costs.ref.sha256,
        declared_at=costs.declared_at,
        expires_at=costs.expires_at,
        created_at=now,
    )


def _rule_row(
    rules: VenueRuleSnapshot,
    *,
    workspace_id: UUID,
    pool_generation: int,
    now: datetime,
) -> PlanningVenueRuleRecord:
    return PlanningVenueRuleRecord(
        id=rules.ref.version_id,
        workspace_id=workspace_id,
        venue=rules.product.venue,
        symbol=str(rules.product.symbol),
        pool_generation=pool_generation,
        document=_snapshot_payload(rules),
        sha256=rules.ref.sha256,
        observed_at=rules.observed_at,
        expires_at=rules.expires_at,
        created_at=now,
    )


# 当前 DecimalText 会规范化负零并收紧绝对值上界；旧版合法快照需要可验证的恢复入口。
# 恢复前必须同时核对：原文去 ref 的 SHA256、ref 中的版本 ID/指纹、以及适用行索引列。
# 只有已知旧十进制格式且其余结构仍能通过当前模型校验时才允许恢复；否则按篡改拒绝。
_LEGACY_DECIMAL_PATTERN = re.compile(r"-?[0-9]{1,30}(?:\.[0-9]{1,18})?\Z")
_LEGACY_MAX_ABSOLUTE = Decimal("1" * 30)
_LEGACY_MAX_TEXT = "1" * 30
_LEGACY_ZERO_PATTERN = re.compile(r"-0(?:\.0+)?\Z")
_POLICY_DECIMAL_FIELDS = frozenset(
    {
        "max_risk_per_trade",
        "max_notional",
        "max_quantity",
        "max_leverage",
        "min_reward_risk_ratio",
        "max_daily_loss",
        "max_portfolio_risk",
    }
)
_PROFILE_DECIMAL_FIELDS = frozenset(
    {
        "planning_capital",
        "available_margin",
        "remaining_single_trade_risk",
        "remaining_daily_loss",
        "remaining_portfolio_risk",
        "existing_position_notional",
        "existing_position_margin",
        "existing_position_risk",
        "open_order_notional",
        "open_order_margin",
        "open_order_risk",
        "leverage",
        "applicable_notional",
        "applicable_entry_price",
        "applicable_quantity",
        "maintenance_margin_rate",
        "maintenance_margin_amount",
        "required_margin",
        "liquidation_price_reference",
    }
)
_COST_DECIMAL_FIELDS = frozenset(
    {
        "entry_fee_rate",
        "stop_exit_fee_rate",
        "target_exit_fee_rate",
        "slippage_rate",
        "spread_rate",
        "holding_cost_rate",
        "slippage_upper_bound",
        "spread_upper_bound",
        "holding_cost_upper_bound",
    }
)
_RULE_DECIMAL_FIELDS = frozenset(
    {
        "contract_multiplier",
        "price_tick",
        "min_price",
        "max_price",
        "quantity_step",
        "min_quantity",
        "max_quantity",
        "market_min_quantity",
        "market_max_quantity",
        "market_quantity_step",
        "min_notional",
    }
)


def _decimal_fields(kind: str) -> frozenset[str]:
    if kind == "规划资料":
        return _PROFILE_DECIMAL_FIELDS
    if kind == "风险政策":
        return _POLICY_DECIMAL_FIELDS
    if kind == "成本资料":
        return _COST_DECIMAL_FIELDS
    return _RULE_DECIMAL_FIELDS


def _raw_snapshot_parts(row: object) -> tuple[dict[str, object], dict[str, object]]:
    document = getattr(row, "document", None)
    if not isinstance(document, dict):
        raise PlanningIntegrityError("规划版本正文不是对象")
    raw = copy.deepcopy(cast(dict[str, object], document))
    reference = raw.pop("ref", None)
    if not isinstance(reference, dict):
        raise PlanningIntegrityError("规划版本缺少 ref")
    return raw, cast(dict[str, object], reference)


def _verify_raw_snapshot(
    row: (
        PlanningProfileRecord
        | PlanningRiskPolicyRecord
        | PlanningCostRecord
        | PlanningVenueRuleRecord
    ),
    kind: str,
) -> dict[str, object]:
    raw, reference = _raw_snapshot_parts(row)
    try:
        VersionRef.model_validate(reference)
    except ValidationError:
        raise PlanningIntegrityError(f"{kind}行 ref 结构无效") from None
    if (
        str(reference.get("version_id")) != str(row.id)
        or reference.get("sha256") != row.sha256
        or sha256_json(cast(JsonValue, raw)) != row.sha256
    ):
        raise PlanningIntegrityError(f"{kind}行与原始正文不一致")
    return raw


def _doc_datetime(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        return None
    return parsed.astimezone(UTC)


def _legacy_row_bindings_match(
    row: (
        PlanningProfileRecord
        | PlanningRiskPolicyRecord
        | PlanningCostRecord
        | PlanningVenueRuleRecord
    ),
    raw: dict[str, object],
    kind: str,
) -> bool:
    # ref 版本 ID/指纹已由 _verify_raw_snapshot 校验；这里补充各表索引列。
    if kind == "规划资料":
        profile_row = cast(PlanningProfileRecord, row)
        return (
            raw.get("pool_id") == str(profile_row.pool_id)
            and raw.get("pool_generation") == profile_row.pool_generation
            and _doc_datetime(raw.get("declared_at")) == profile_row.declared_at
            and _doc_datetime(raw.get("expires_at")) == profile_row.expires_at
        )
    if kind == "风险政策":
        policy_row = cast(PlanningRiskPolicyRecord, row)
        return (
            raw.get("pool_id") == str(policy_row.pool_id)
            and raw.get("pool_generation") == policy_row.pool_generation
            and _doc_datetime(raw.get("declared_at")) == policy_row.declared_at
        )
    if kind == "成本资料":
        cost_row = cast(PlanningCostRecord, row)
        return (
            _doc_datetime(raw.get("declared_at")) == cost_row.declared_at
            and _doc_datetime(raw.get("expires_at")) == cost_row.expires_at
        )
    rule_row = cast(PlanningVenueRuleRecord, row)
    product = raw.get("product")
    if not isinstance(product, dict):
        return False
    product_payload = cast(dict[str, object], product)
    return (
        product_payload.get("venue") == rule_row.venue
        and str(product_payload.get("symbol")) == rule_row.symbol
        and _doc_datetime(raw.get("observed_at")) == rule_row.observed_at
        and _doc_datetime(raw.get("expires_at")) == rule_row.expires_at
    )


def _legacy_decimal_string(value: str) -> bool:
    # 负零在新序列化中会变成 "0"，即使当前解析成功也属于旧格式。
    if _LEGACY_ZERO_PATTERN.fullmatch(value) is not None:
        return True
    if _LEGACY_DECIMAL_PATTERN.fullmatch(value) is None:
        return False
    try:
        parsed = Decimal(value)
    except ArithmeticError:
        return False
    try:
        parse_decimal_text(value)
    except ValueError:
        pass
    else:
        return False
    # 旧版 parse_decimal_text 使用默认 28 位 Decimal 上下文做 abs 比较；
    # 这里复现其可接受范围，避免把旧版本身也会拒绝的超界值误判为可恢复。
    with localcontext() as context:
        context.prec = 28
        if abs(parsed) > _LEGACY_MAX_ABSOLUTE:
            return False
    exponent = parsed.as_tuple().exponent
    return not (isinstance(exponent, int) and exponent < -18)


def _iter_named_values(value: object, names: frozenset[str]) -> Iterator[object]:
    if isinstance(value, dict):
        for key, item in cast(dict[str, object], value).items():
            if key in names:
                yield item
            yield from _iter_named_values(item, names)
    elif isinstance(value, list):
        for item in cast(list[object], value):
            yield from _iter_named_values(item, names)


def _contains_legacy_decimal(value: object, kind: str) -> bool:
    names = _decimal_fields(kind)
    return any(
        isinstance(item, str) and _legacy_decimal_string(item)
        for item in _iter_named_values(value, names)
    )


def _normalize_decimal(value: str) -> str:
    if _LEGACY_ZERO_PATTERN.fullmatch(value) is not None:
        return "0"
    try:
        parse_decimal_text(value)
        # 当前已接受的值保持原样，避免把 1e-18 或 >1 的费率缩放到掩盖问题。
        return value
    except ValueError:
        pass
    if _legacy_decimal_string(value):
        return f"-{_LEGACY_MAX_TEXT}" if value.startswith("-") else _LEGACY_MAX_TEXT
    return value


def _normalize_legacy_decimals(value: object, names: frozenset[str]) -> object:
    if isinstance(value, dict):
        return {
            key: (
                _normalize_decimal(item)
                if key in names and isinstance(item, str)
                else _normalize_legacy_decimals(item, names)
            )
            for key, item in cast(dict[str, object], value).items()
        }
    if isinstance(value, list):
        return [_normalize_legacy_decimals(item, names) for item in cast(list[object], value)]
    return value


def _allowed_document_fields(kind: str) -> frozenset[str]:
    model = (
        PlanningProfileSnapshot
        if kind == "规划资料"
        else PlanningRiskPolicy
        if kind == "风险政策"
        else CostAssumptions
        if kind == "成本资料"
        else VenueRuleSnapshot
    )
    return frozenset(model.model_fields) - {"ref"}


def _historical_decimal(value: object) -> Decimal | None:
    # 旧 DecimalText 的原文格式：最多 30 位整数、18 位小数，默认 28 位上下文比较上界。
    # 不经过 float/字符串重写，保留 1e-18 级别的精确次序。
    if not isinstance(value, str):
        return None
    if _LEGACY_DECIMAL_PATTERN.fullmatch(value) is None:
        return None
    try:
        parsed = Decimal(value)
    except ArithmeticError:
        return None
    with localcontext() as context:
        context.prec = 28
        if abs(parsed) > _LEGACY_MAX_ABSOLUTE:
            return None
    exponent = parsed.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -18:
        return None
    return parsed


def _historical_decimal_text(parsed: Decimal) -> str:
    if parsed.is_zero() and parsed.is_signed():
        return "-0"
    text = format(parsed, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _historical_utc_text(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _iter_named_pairs(
    value: object,
    names: frozenset[str],
) -> Iterator[tuple[str, object]]:
    if isinstance(value, dict):
        for key, item in cast(dict[str, object], value).items():
            if key in names:
                yield key, item
            yield from _iter_named_pairs(item, names)
    elif isinstance(value, list):
        for item in cast(list[object], value):
            yield from _iter_named_pairs(item, names)


def _historical_decimal_fields_valid(raw: dict[str, object], kind: str) -> bool:
    for _name, value in _iter_named_pairs(raw, _decimal_fields(kind)):
        if value is None:
            continue
        parsed = _historical_decimal(value)
        if parsed is None:
            return False
        if _historical_decimal_text(parsed) != value:
            return False
    return True


def _profile_legacy_cross_fields_valid(raw: dict[str, object]) -> bool:
    evidence = raw.get("margin_evidence")
    if not isinstance(evidence, dict):
        return True
    evidence_payload = cast(dict[str, object], evidence)
    profile_leverage = raw.get("leverage")
    evidence_leverage = evidence_payload.get("leverage")
    if profile_leverage is not None and evidence_leverage is not None:
        profile_value = _historical_decimal(profile_leverage)
        evidence_value = _historical_decimal(evidence_leverage)
        if profile_value is None or evidence_value is None:
            return False
        if profile_value != evidence_value:
            return False
    profile_mode = raw.get("margin_mode")
    evidence_mode = evidence_payload.get("margin_mode")
    if profile_mode is not None and evidence_mode is not None:
        if profile_mode != evidence_mode:
            return False
    return True


def _canonical_policy_hash(raw: dict[str, object]) -> str | None:
    payload: dict[str, object] = {}
    for name in PlanningRiskPolicy.model_fields:
        if name == "ref":
            continue
        if name in _POLICY_DECIMAL_FIELDS:
            value = raw.get(name)
            if value is None:
                payload[name] = None
                continue
            parsed = _historical_decimal(value)
            if parsed is None:
                return None
            payload[name] = _historical_decimal_text(parsed)
        elif name == "declared_at":
            declared_at = _doc_datetime(raw.get(name))
            if declared_at is None:
                return None
            payload[name] = _historical_utc_text(declared_at)
        elif name == "pool_id":
            pool_id = raw.get(name)
            if not isinstance(pool_id, str):
                return None
            payload[name] = pool_id
        elif name == "pool_generation":
            pool_generation = raw.get(name)
            if isinstance(pool_generation, bool) or not isinstance(pool_generation, int):
                return None
            payload[name] = pool_generation
        elif name in {
            "stop_loss_required",
            "enforce_cooldown",
            "enforce_circuit_breaker",
        }:
            value = raw.get(name)
            if value is not None and not isinstance(value, bool):
                return None
            payload[name] = value
        elif name == "source":
            source = raw.get(name, "user_declared")
            if not isinstance(source, str):
                return None
            payload[name] = source
        else:
            payload[name] = raw.get(name)
    return sha256_json(cast(JsonValue, payload))


def _canonical_cost_hash(raw: dict[str, object]) -> str | None:
    payload: dict[str, object] = {}
    for name in CostAssumptions.model_fields:
        if name == "ref":
            continue
        if name in _COST_DECIMAL_FIELDS:
            parsed = _historical_decimal(raw.get(name))
            if parsed is None:
                return None
            payload[name] = _historical_decimal_text(parsed)
        elif name in {"valid_until", "declared_at", "expires_at"}:
            parsed_time = _doc_datetime(raw.get(name))
            if parsed_time is None:
                return None
            payload[name] = _historical_utc_text(parsed_time)
        elif name == "source":
            source = raw.get(name)
            if not isinstance(source, str):
                return None
            payload[name] = source.strip()
        else:
            payload[name] = raw.get(name)
    return sha256_json(cast(JsonValue, payload))


def _canonical_non_rule_hash_matches(
    kind: str,
    raw: dict[str, object],
    expected_sha: str,
) -> bool:
    if kind == "风险政策":
        canonical = _canonical_policy_hash(raw)
    elif kind == "成本资料":
        canonical = _canonical_cost_hash(raw)
    else:
        return True
    return canonical is not None and canonical == expected_sha


def _legacy_rule_shape_valid(raw: dict[str, object], expected_sha: str) -> bool:
    # 规则按原始十进制值直接核对，不做缩放/量化；这样倒置区间、1e-18 步长和
    # 非旧格式字符串都按历史契约精确判断。
    product = raw.get("product")
    if not isinstance(product, dict):
        return False
    try:
        ProductKey.model_validate(product)
    except ValidationError:
        return False
    quantity_unit = raw.get("quantity_unit")
    if not isinstance(quantity_unit, str):
        return False
    try:
        QuantityUnit(quantity_unit)
    except ValueError:
        return False
    decimal_names = (
        "contract_multiplier",
        "price_tick",
        "min_price",
        "max_price",
        "quantity_step",
        "min_quantity",
        "max_quantity",
        "market_min_quantity",
        "market_max_quantity",
        "market_quantity_step",
        "min_notional",
    )
    values: dict[str, Decimal] = {}
    for name in decimal_names:
        parsed = _historical_decimal(raw.get(name))
        if parsed is None:
            return False
        values[name] = parsed
    for name in (
        "contract_multiplier",
        "price_tick",
        "quantity_step",
        "market_quantity_step",
        "min_quantity",
        "min_notional",
    ):
        if values[name] <= 0:
            return False
    for minimum, maximum in (
        ("min_price", "max_price"),
        ("min_quantity", "max_quantity"),
        ("market_min_quantity", "market_max_quantity"),
    ):
        if values[minimum] <= 0 or values[maximum] < values[minimum]:
            return False
    observed_at = _doc_datetime(raw.get("observed_at"))
    expires_at = _doc_datetime(raw.get("expires_at"))
    if observed_at is None or expires_at is None:
        return False
    if observed_at >= expires_at:
        return False
    if expires_at > observed_at + VENUE_RULE_VALIDITY:
        return False
    for name in ("order_types", "time_in_force"):
        items = raw.get(name)
        if not isinstance(items, list) or not items:
            return False
        if not all(isinstance(item, str) for item in cast(list[object], items)):
            return False
    for name, max_length in (("trading_status", 32), ("source", 200)):
        text = raw.get(name)
        if not isinstance(text, str) or not text.strip() or len(text) > max_length:
            return False
    canonical = dict(raw)
    for name in decimal_names:
        canonical[name] = _historical_decimal_text(values[name])
    canonical["observed_at"] = _historical_utc_text(observed_at)
    canonical["expires_at"] = _historical_utc_text(expires_at)
    canonical["trading_status"] = cast(str, canonical["trading_status"]).strip()
    canonical["source"] = cast(str, canonical["source"]).strip()
    return sha256_json(cast(JsonValue, canonical)) == expected_sha


def _legacy_shape_valid(
    row: (
        PlanningProfileRecord
        | PlanningRiskPolicyRecord
        | PlanningCostRecord
        | PlanningVenueRuleRecord
    ),
    raw: dict[str, object],
    kind: str,
) -> bool:
    # ref 已由 _verify_raw_snapshot 的 VersionRef 校验；这里拒绝额外顶层字段，
    # 再只把已声明 DecimalText 字段的旧值替换为合法占位值，检查其余字段/业务约束。
    if set(raw) - _allowed_document_fields(kind):
        return False
    if kind == "场所规则":
        return _legacy_rule_shape_valid(raw, row.sha256)
    if not _historical_decimal_fields_valid(raw, kind):
        return False
    if kind in {"风险政策", "成本资料"} and not _canonical_non_rule_hash_matches(
        kind, raw, row.sha256
    ):
        return False
    if kind == "规划资料" and not _profile_legacy_cross_fields_valid(raw):
        return False
    names = _decimal_fields(kind)
    normalized = cast(dict[str, object], _normalize_legacy_decimals(raw, names))
    if kind in {"规划资料", "风险政策"} and normalized.get("source") != "user_declared":
        return False
    if kind == "风险政策":
        payload = {
            key: value
            for key, value in normalized.items()
            if key in PlanningRiskPolicyDraft.model_fields
        }
        policy_row = cast(PlanningRiskPolicyRecord, row)
        declared_at = _doc_datetime(normalized.get("declared_at"))
        if declared_at is None:
            return False
        try:
            PlanningRiskPolicy.build(
                version_id=row.id,
                pool_id=policy_row.pool_id,
                pool_generation=policy_row.pool_generation,
                draft=PlanningRiskPolicyDraft.model_validate(payload),
                declared_at=declared_at,
            )
        except (ValidationError, TypeError, ValueError):
            return False
        return True
    if kind == "规划资料":
        try:
            _seal_snapshot(
                PlanningProfileSnapshot,
                version_id=row.id,
                content=cast(JsonObject, normalized),
            )
        except (ValidationError, TypeError, ValueError):
            return False
        return True
    if kind == "成本资料":
        payload = {
            key: value
            for key, value in normalized.items()
            if key in CostAssumptionsDraft.model_fields
        }
        cost_row = cast(PlanningCostRecord, row)
        declared_at = _doc_datetime(normalized.get("declared_at"))
        expires_at = _doc_datetime(normalized.get("expires_at"))
        if declared_at is None or expires_at is None:
            return False
        try:
            CostAssumptions.build(
                version_id=cost_row.id,
                draft=CostAssumptionsDraft.model_validate(payload),
                declared_at=declared_at,
                expires_at=expires_at,
            )
        except (ValidationError, TypeError, ValueError):
            return False
        return True
    return False


def _legacy_snapshot_error(
    row: (
        PlanningProfileRecord
        | PlanningRiskPolicyRecord
        | PlanningCostRecord
        | PlanningVenueRuleRecord
    ),
    kind: str,
    raw: dict[str, object],
) -> PlanningLegacySnapshotError:
    if not _legacy_row_bindings_match(row, raw, kind):
        raise PlanningIntegrityError(f"{kind}行与原始正文不一致")
    if not _contains_legacy_decimal(raw, kind) or not _legacy_shape_valid(row, raw, kind):
        raise PlanningIntegrityError(f"{kind}不是可恢复的历史十进制格式")
    return PlanningLegacySnapshotError(
        f"{kind}是旧版不可变快照，无法按当前契约解码；原记录保留，请创建新版本"
    )


# 从行解析并核对标识/指纹/代次，防止正文列与索引列被分别改写。
def _profile_from_row(row: PlanningProfileRecord) -> PlanningProfileSnapshot:
    raw = _verify_raw_snapshot(row, "规划资料")
    try:
        profile = _parse_profile(row.document)
    except (ValidationError, PlanningIntegrityError):
        raise _legacy_snapshot_error(row, "规划资料", raw) from None
    if (
        profile.ref.version_id != row.id
        or profile.ref.sha256 != row.sha256
        or profile.pool_id != row.pool_id
        or profile.pool_generation != row.pool_generation
        or profile.declared_at != row.declared_at
        or profile.expires_at != row.expires_at
    ):
        raise PlanningIntegrityError("规划资料行与内容不一致")
    return profile


def _policy_from_row(row: PlanningRiskPolicyRecord) -> PlanningRiskPolicy:
    raw = _verify_raw_snapshot(row, "风险政策")
    try:
        policy = _parse_policy(row.document)
    except (ValidationError, PlanningIntegrityError):
        raise _legacy_snapshot_error(row, "风险政策", raw) from None
    if (
        policy.ref.version_id != row.id
        or policy.ref.sha256 != row.sha256
        or policy.pool_id != row.pool_id
        or policy.pool_generation != row.pool_generation
        or policy.declared_at != row.declared_at
    ):
        raise PlanningIntegrityError("风险政策行与内容不一致")
    return policy


def _cost_from_row(row: PlanningCostRecord) -> CostAssumptions:
    raw = _verify_raw_snapshot(row, "成本资料")
    try:
        costs = _parse_costs(row.document)
    except (ValidationError, PlanningIntegrityError):
        raise _legacy_snapshot_error(row, "成本资料", raw) from None
    if (
        costs.ref.version_id != row.id
        or costs.ref.sha256 != row.sha256
        or costs.declared_at != row.declared_at
        or costs.expires_at != row.expires_at
    ):
        raise PlanningIntegrityError("成本资料行与内容不一致")
    return costs


def _rule_from_row(row: PlanningVenueRuleRecord) -> VenueRuleSnapshot:
    raw = _verify_raw_snapshot(row, "场所规则")
    try:
        rules = _parse_rules(row.document)
    except (ValidationError, PlanningIntegrityError):
        raise _legacy_snapshot_error(row, "场所规则", raw) from None
    if (
        rules.ref.version_id != row.id
        or rules.ref.sha256 != row.sha256
        or rules.product.venue != row.venue
        or str(rules.product.symbol) != row.symbol
        or rules.observed_at != row.observed_at
        or rules.expires_at != row.expires_at
    ):
        raise PlanningIntegrityError("公开规则行与内容不一致")
    return rules


def _parse_profile(document: dict[str, object]) -> PlanningProfileSnapshot:
    try:
        return PlanningProfileSnapshot.model_validate(document)
    except ValidationError as error:
        raise PlanningIntegrityError("规划资料内容校验失败") from error


def _parse_policy(document: dict[str, object]) -> PlanningRiskPolicy:
    try:
        return PlanningRiskPolicy.model_validate(document)
    except ValidationError as error:
        raise PlanningIntegrityError("风险政策内容校验失败") from error


def _parse_costs(document: dict[str, object]) -> CostAssumptions:
    try:
        return CostAssumptions.model_validate(document)
    except ValidationError as error:
        raise PlanningIntegrityError("成本资料内容校验失败") from error


def _parse_rules(document: dict[str, object]) -> VenueRuleSnapshot:
    try:
        return VenueRuleSnapshot.model_validate(document)
    except ValidationError as error:
        raise PlanningIntegrityError("公开规则内容校验失败") from error


# 解析请求重放结果；损坏的历史结果不能被当作成功响应。
def _profile_result(snapshot: _RequestSnapshot) -> PlanningProfileSnapshot:
    if snapshot.result is None:
        raise PlanningIntegrityError("规划资料请求缺少已保存结果")
    return _parse_profile(snapshot.result)


def _policy_result(snapshot: _RequestSnapshot) -> PlanningRiskPolicy:
    if snapshot.result is None:
        raise PlanningIntegrityError("风险政策请求缺少已保存结果")
    return _parse_policy(snapshot.result)


def _rule_result(snapshot: _RequestSnapshot) -> VenueRuleSnapshot:
    if snapshot.result is None:
        raise PlanningIntegrityError("公开规则请求缺少已保存结果")
    return _parse_rules(snapshot.result)


# 请求级事务锁：同一 request_id 并发调用串行化，重放读取已提交结果。
async def _lock_request(session: AsyncSession, request_id: UUID) -> None:
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:request_key, 0))"),
        {"request_key": str(request_id)},
    )


# 读取并校验请求幂等记录；同一 request_id 不能对应不同工作台、操作或内容。
async def _load_request(
    session: AsyncSession,
    request_id: UUID,
    workspace_id: UUID,
    action: str,
    request_sha: str | tuple[str, ...],
) -> _RequestSnapshot | None:
    record = await session.get(PlanningInputRequestRecord, request_id)
    if record is None:
        return None
    candidates = (request_sha,) if isinstance(request_sha, str) else request_sha
    if (
        record.workspace_id != workspace_id
        or record.action != action
        or record.request_sha256 not in candidates
    ):
        raise PlanningRequestConflictError("请求键已用于不同操作或内容")
    return _RequestSnapshot(record.result)


# 写入请求结果；result 为 None 表示成功但没有返回体。
def _store_request(
    session: AsyncSession,
    *,
    request_id: UUID,
    workspace_id: UUID,
    action: str,
    request_sha256: str,
    result: JsonObject,
    now: datetime,
) -> None:
    session.add(
        PlanningInputRequestRecord(
            request_id=request_id,
            workspace_id=workspace_id,
            action=action,
            request_sha256=request_sha256,
            result=cast(dict[str, object], result),
            created_at=now,
        )
    )


# 规范化请求指纹覆盖操作、工作台和业务参数，不把 request_id 自身计入内容。
def _request_sha(action: str, workspace_id: UUID, payload: JsonObject) -> str:
    body: JsonObject = {
        "action": action,
        "workspaceId": str(workspace_id),
        "payload": payload,
    }
    return sha256_json(cast(JsonValue, body))


# 规则刷新请求指纹只覆盖产品；重新抓取得到的 version_id/observed_at 不参与幂等键。
def _rule_request_sha(workspace_id: UUID, product: ProductKey) -> str:
    return _request_sha(
        _ACTION_REFRESH_RULES,
        workspace_id,
        {"product": product.model_dump(mode="json", by_alias=False)},
    )


# 快照持久化载荷；资料快照使用 versioned_payload 保持历史字段集合。
def _snapshot_payload(
    value: PlanningProfileSnapshot | PlanningRiskPolicy | CostAssumptions | VenueRuleSnapshot,
) -> JsonObject:
    if isinstance(value, PlanningProfileSnapshot):
        return copy.deepcopy(value.versioned_payload())
    dumped = value.model_dump(mode="json", by_alias=False)
    return cast(JsonObject, copy.deepcopy(dumped))


# 草稿持久化载荷；与快照相同，使用内部字段名并保留 None。
def _draft_payload(value: PlanningProfileDraft | PlanningRiskPolicyDraft) -> JsonObject:
    dumped = value.model_dump(mode="json", by_alias=False)
    # T12 新增的保证金预览绑定字段按 fields_set 决定是否进入请求指纹；历史请求
    # 没有这两个字段，不能因默认 None 被物化而让旧 request_id 重放误报冲突。
    if isinstance(value, PlanningProfileDraft) and value.margin_evidence is not None:
        nested = dumped.get("margin_evidence")
        if isinstance(nested, dict):
            nested_payload = cast(dict[str, object], nested)
            for field in (
                "applicable_entry_price",
                "applicable_quantity",
                "applicable_product",
                "applicable_direction",
            ):
                if field not in value.margin_evidence.model_fields_set:
                    nested_payload.pop(field, None)
    return cast(JsonObject, copy.deepcopy(dumped))


# 资料请求指纹兼容两代历史格式：
# - 第二轮请求显式包含 cooldown_status（未知时为 null）；
# - 首轮请求没有该字段。
# 当前新写入使用显式字段格式；重放同时接受旧格式，其他内容变化仍由 SHA 拒绝。
def _profile_request_shas(
    workspace_id: UUID,
    draft_payload: JsonObject,
    expected_generation: int,
) -> tuple[str, ...]:
    candidates: list[JsonObject] = [draft_payload]
    if draft_payload.get("cooldown_status") is None:
        candidates.append(
            {key: value for key, value in draft_payload.items() if key != "cooldown_status"}
        )
    hashes: list[str] = []
    for candidate in candidates:
        digest = _request_sha(
            _ACTION_CREATE_PROFILE,
            workspace_id,
            {"draft": candidate, "expectedGeneration": expected_generation},
        )
        if digest not in hashes:
            hashes.append(digest)
    return tuple(hashes)


__all__ = ["SqlAlchemyPlanningInputRepository"]
