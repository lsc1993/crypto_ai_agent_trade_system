# T14 生产规划端口适配：从当前冻结证据/策略评估读取候选，从公开行情读取短时报价。
# 只使用服务端 RunSnapshot、ExecutionContext 和已登记策略版本；模型不能提交价格或候选内容。
# 不读取私有账户、订单、费率和保证金；报价引用是本次公开观测的确定性引用，不是成交保证。
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Protocol, cast
from uuid import NAMESPACE_URL, UUID, uuid5

from app.agent_runs.attempts import (
    AttemptCategory,
    AttemptRequest,
    AttemptResult,
    AttemptStatus,
)
from app.agent_runs.budget import BudgetLedger
from app.agent_runs.contracts import AgentRunError
from app.agent_runs.ports import AgentRunReader
from app.agent_runs.segments import ExecutionContext
from app.market.contracts import (
    MarketDataUnavailableError,
    PublicPriceQuote,
)
from app.market.symbols import ResearchSymbol
from app.research.evidence import EvidenceUnavailableError
from app.research.strategies.contracts import PriceCandidate
from app.research.strategies.service import StrategyService
from app.shared.agent_types import (
    ArtifactRef,
    JsonValue,
    ProductKey,
    require_utc,
    sha256_json,
)
from app.trade_planning.contracts import PlanningQuote
from app.trade_planning.service import PlanningServiceError

# 规划报价的短有效期；只使用单端点最新价，不读取 K 线结构。
QUOTE_VALIDITY = timedelta(seconds=60)
# 传输超时/连接失败无法确定上游是否已处理请求；账本只能记为 unknown。
# 其余公开行情错误（3xx/4xx/5xx、响应内容无效）表示已收到上游响应，应记为 failed。
_AMBIGUOUS_QUOTE_ERROR_CODES = frozenset({"market_data_timeout", "market_data_unavailable"})


# 规划报价网关的窄协议：只允许单端点 get_quote，不能用聚合 get_market 替代。
class SingleEndpointQuoteGateway(Protocol):
    async def get_quote(self, symbol: ResearchSymbol) -> PublicPriceQuote: ...


# 候选读取：重新执行当前策略的确定性评估，从候选集合中按稳定 ID 取出精确候选。
class StrategyPlanningCandidateSource:
    def __init__(
        self,
        *,
        runs: AgentRunReader,
        strategies: StrategyService,
    ) -> None:
        self._runs = runs
        self._strategies = strategies

    async def load_candidate(
        self,
        context: ExecutionContext,
        candidate_id: str,
    ) -> PriceCandidate:
        snapshot = await self._runs.get(context.fence.workspace_id, context.fence.run_id)
        if snapshot is None or snapshot.revision != context.fence.revision:
            raise PlanningServiceError("planning_run_unavailable")
        evidence = context.evidence_epoch
        if evidence is None:
            raise PlanningServiceError("planning_evidence_unavailable")
        try:
            evaluation = await self._strategies.evaluate(
                context.fence.workspace_id,
                context.strategy_ref,
                snapshot.input.parameters,
                evidence,
            )
        except EvidenceUnavailableError:
            raise PlanningServiceError("planning_evidence_unavailable") from None
        for candidate in evaluation.candidates:
            if str(candidate.candidate_id) == candidate_id:
                return candidate
        raise PlanningServiceError("planning_candidate_not_found")


# 公开报价读取：只读取一次公开摘要，保留观测/有效期；不缓存或用历史值冒充当前报价。
# 生产注入 C5 预算账本时，每次报价读取先预留一个 TRANSPORT 尝试，再发送并结算。
PLANNING_QUOTE_SEQUENCE_BASE = 4_000_000


class PublicMarketPlanningQuoteSource:
    def __init__(
        self,
        *,
        market: SingleEndpointQuoteGateway,
        budget: BudgetLedger | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._market = market
        self._budget = budget
        self._clock = clock or (lambda: datetime.now(UTC))

    async def load_quote(
        self,
        context: ExecutionContext,
        product: ProductKey,
    ) -> PlanningQuote:
        # 仅研究模式可能注入旧研究网关；此端口一旦被调用就必须有单端点方法。
        # 在预算预留前 fail-closed，不能退化为一次额度调用聚合行情。
        if not callable(getattr(self._market, "get_quote", None)):
            raise PlanningServiceError("planning_quote_unavailable")
        attempt = None
        if self._budget is not None:
            status = await self._budget.status(context.fence)
            attempt = await self._budget.reserve(
                context.fence,
                AttemptRequest(
                    action_sequence=PLANNING_QUOTE_SEQUENCE_BASE + status.transport_calls,
                    input_sha256=sha256_json(
                        {
                            "purpose": "planning_public_quote",
                            "product": product.model_dump(mode="json", by_alias=False),
                        }
                    ),
                    category=AttemptCategory.TRANSPORT,
                ),
            )
            try:
                await self._budget.mark_sent(context.fence, attempt.attempt_id)
            except Exception:
                await self._settle_quote(
                    context,
                    attempt.attempt_id,
                    AttemptStatus.FAILED,
                    "planning_quote_not_sent",
                )
                raise
        try:
            # 生产网关的单端点报价恰好一次 HTTP；预算只预留一次，冷缓存也不会
            # 像摘要+K线那样放大成多个请求。端口在构造时已拒绝缺少 get_quote 的网关。
            quote = await self._market.get_quote(product.symbol)
            price = quote.price
            observed_at = require_utc(quote.observed_at)
            source = quote.source
        except MarketDataUnavailableError as error:
            if attempt is not None:
                if error.response_received or error.code not in _AMBIGUOUS_QUOTE_ERROR_CODES:
                    # 已收到明确 3xx/4xx/5xx 或响应内容无效：属于已知失败，不记为未知。
                    await self._settle_quote(
                        context,
                        attempt.attempt_id,
                        AttemptStatus.FAILED,
                        "planning_quote_failed",
                    )
                else:
                    await self._settle_quote(
                        context,
                        attempt.attempt_id,
                        AttemptStatus.UNKNOWN,
                        "planning_quote_outcome_unknown",
                    )
            raise
        except AgentRunError:
            raise
        except Exception:
            if attempt is not None:
                await self._settle_quote(
                    context,
                    attempt.attempt_id,
                    AttemptStatus.UNKNOWN,
                    "planning_quote_outcome_unknown",
                )
            raise
        if attempt is not None:
            await self._settle_quote(
                context,
                attempt.attempt_id,
                AttemptStatus.SUCCEEDED,
                None,
            )
        now = require_utc(self._clock())
        if observed_at > now:
            raise PlanningServiceError("planning_quote_from_future")
        expires_at = min(observed_at + QUOTE_VALIDITY, now + QUOTE_VALIDITY)
        if expires_at <= now:
            raise PlanningServiceError("planning_quote_stale")
        payload: dict[str, JsonValue] = {
            "product": product.model_dump(mode="json", by_alias=False),
            "price": str(price),
            "observedAt": observed_at.isoformat(),
            "expiresAt": expires_at.isoformat(),
            "source": source,
        }
        digest = sha256_json(cast(JsonValue, payload))
        return PlanningQuote(
            artifact=ArtifactRef(
                artifact_id=uuid5(NAMESPACE_URL, f"public-quote:{digest}"),
                sha256=digest,
            ),
            price=price,
            observed_at=observed_at,
            expires_at=expires_at,
            source=source,
            max_adverse_price=price,
        )

    async def _settle_quote(
        self,
        context: ExecutionContext,
        attempt_id: UUID,
        status: AttemptStatus,
        reason: str | None,
    ) -> None:
        assert self._budget is not None
        if status is AttemptStatus.SUCCEEDED:
            result_ref = ArtifactRef(
                artifact_id=attempt_id,
                sha256=sha256_json({"planning_quote_transport": str(attempt_id)}),
            )
            result = AttemptResult(status=status, result_ref=result_ref)
        else:
            result = AttemptResult(status=status, reason_code=reason)
        await self._budget.settle(
            context.fence,
            attempt_id,
            result,
        )


# 保留显式证据端口检查：候选读取不接收调用方传入 evidence epoch 之外的替代快照。
__all__ = [
    "QUOTE_VALIDITY",
    "PublicMarketPlanningQuoteSource",
    "SingleEndpointQuoteGateway",
    "StrategyPlanningCandidateSource",
]
