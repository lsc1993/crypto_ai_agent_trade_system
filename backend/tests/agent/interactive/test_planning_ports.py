# T14 规划报价适配器测试：单端点读取只产生一个可计账传输尝试。
# 使用合成行情、内存预算与 httpx MockTransport，不访问网络、模型、账户或真实资金。
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import cast
from uuid import UUID, uuid4

import httpx
import pytest

from app.agent.interactive.adapters.planning_ports import (
    PublicMarketPlanningQuoteSource,
    SingleEndpointQuoteGateway,
)
from app.agent_runs.attempts import AttemptRequest, AttemptResult, AttemptStatus, StepAttempt
from app.agent_runs.budget import BudgetLimits, BudgetStatus, initial_budget_limits
from app.agent_runs.segments import RunFence
from app.market.binance_usdm import BINANCE_USDM_BASE_URL, BinanceUsdmPublicMarketGateway
from app.market.contracts import MarketDataUnavailableError
from app.shared.agent_types import ProductKey
from app.trade_planning.service import PlanningServiceError
from tests.agent.interactive import graph_fixtures

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


class RecordingBudget:
    def __init__(self) -> None:
        self.requests: list[AttemptRequest] = []
        self.results: list[AttemptResult] = []
        self.attempts: dict[UUID, StepAttempt] = {}

    async def reserve(self, fence: RunFence, request: AttemptRequest) -> StepAttempt:
        self.requests.append(request)
        attempt = StepAttempt(
            attempt_id=uuid4(),
            step_id=uuid4(),
            run_id=fence.run_id,
            revision=fence.revision,
            segment_id=fence.segment_id,
            attempt_number=1,
            category=request.category,
            action_sequence=request.action_sequence,
            input_sha256=request.input_sha256,
            status=AttemptStatus.PREPARED,
            reserved_input_tokens=0,
            reserved_output_tokens=0,
            created_at=NOW,
        )
        self.attempts[attempt.attempt_id] = attempt
        return attempt

    async def mark_sent(self, fence: RunFence, attempt_id: UUID) -> None:
        _ = fence
        attempt = self.attempts[attempt_id]
        self.attempts[attempt_id] = attempt.model_copy(
            update={"status": AttemptStatus.IN_FLIGHT, "sent_at": NOW}
        )

    async def settle(
        self,
        fence: RunFence,
        attempt_id: UUID,
        result: AttemptResult,
    ) -> None:
        _ = fence
        self.results.append(result)

    async def status(self, fence: RunFence) -> BudgetStatus:
        _ = fence
        limits: BudgetLimits = initial_budget_limits()
        return BudgetStatus(
            model_limit=limits.model_calls,
            tool_limit=limits.tool_calls,
            input_token_limit=limits.input_tokens,
            output_token_limit=limits.output_tokens,
            active_second_limit=limits.active_seconds,
            transport_limit=limits.transport_calls,
            model_calls=0,
            model_sent=0,
            tool_calls=0,
            tool_sent=0,
            transport_calls=len(self.requests),
            transport_sent=len(self.results),
            input_tokens=0,
            output_tokens=0,
            active_seconds=0,
        )

    async def record_activity(self, fence: RunFence, seconds: int) -> BudgetStatus:
        _ = fence, seconds
        raise NotImplementedError

    async def append_authorization(
        self,
        fence: RunFence,
        limits: BudgetLimits,
        *,
        authorization_ref: UUID,
        reason: str,
    ) -> BudgetStatus:
        _ = fence, limits, authorization_ref, reason
        raise NotImplementedError


# 旧式聚合网关：缺少 get_quote 时构造必须失败，不能退化成一次预算覆盖多次 HTTP。
class AggregatingMarket:
    def __init__(self) -> None:
        self.calls = 0

    async def get_market(self, symbol: object, timeframes: object) -> object:
        _ = symbol, timeframes
        self.calls += 1
        raise AssertionError("旧式聚合读取不应被调用")


def _product() -> ProductKey:
    return ProductKey(
        venue="binance_usdm",
        symbol="BTCUSDT",
        settlement="USDT",
        kind="linear_perpetual",
    )


def _ticker_payload() -> dict[str, object]:
    return {
        "lastPrice": "42000",
        "closeTime": _close_time(),
    }


def _close_time() -> int:
    return int(NOW.timestamp() * 1000)


@pytest.mark.asyncio
async def test_planning_quote_uses_one_budgeted_single_endpoint_read() -> None:
    # 用真实 Binance 网关 + 内存 HTTP 证明一次报价只发一次 GET、只预留一次预算。
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_ticker_payload())

    async with httpx.AsyncClient(
        base_url=BINANCE_USDM_BASE_URL,
        transport=httpx.MockTransport(handler),
    ) as client:
        gateway = BinanceUsdmPublicMarketGateway(client=client, clock=lambda: NOW)
        budget = RecordingBudget()
        source = PublicMarketPlanningQuoteSource(
            market=gateway,
            budget=budget,
            clock=lambda: NOW,
        )

        quote = await source.load_quote(graph_fixtures.context(), _product())

    assert len(requests) == 1
    assert requests[0].url.path == "/fapi/v1/ticker/24hr"
    assert requests[0].url.params["symbol"] == "BTCUSDT"
    assert len(budget.requests) == 1
    assert budget.requests[0].category.value == "transport"
    assert len(budget.results) == 1
    assert budget.results[0].status is AttemptStatus.SUCCEEDED
    assert quote.price == Decimal("42000")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "expected_status", "expected_reason"),
    (
        ("upstream_rejected", AttemptStatus.FAILED, "planning_quote_failed"),
        ("upstream_unavailable", AttemptStatus.FAILED, "planning_quote_failed"),
        ("zero_price", AttemptStatus.FAILED, "planning_quote_failed"),
        ("negative_price", AttemptStatus.FAILED, "planning_quote_failed"),
        ("network_unknown", AttemptStatus.UNKNOWN, "planning_quote_outcome_unknown"),
    ),
)
async def test_quote_settles_known_response_failure_and_unknown_transport_differently(
    mode: str,
    expected_status: AttemptStatus,
    expected_reason: str,
) -> None:
    # 400/503/非法价格是已收到的上游响应，属于已知失败；连接错误无法确定上游是否处理，记为未知。
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if mode == "upstream_rejected":
            return httpx.Response(400, json={"code": -1})
        if mode == "upstream_unavailable":
            return httpx.Response(503)
        if mode == "zero_price":
            return httpx.Response(200, json={"lastPrice": "0", "closeTime": _close_time()})
        if mode == "negative_price":
            return httpx.Response(200, json={"lastPrice": "-1", "closeTime": _close_time()})
        raise httpx.ConnectError("synthetic network failure", request=request)

    async with httpx.AsyncClient(
        base_url=BINANCE_USDM_BASE_URL,
        transport=httpx.MockTransport(handler),
    ) as client:
        gateway = BinanceUsdmPublicMarketGateway(client=client, clock=lambda: NOW)
        budget = RecordingBudget()
        source = PublicMarketPlanningQuoteSource(
            market=gateway,
            budget=budget,
            clock=lambda: NOW,
        )

        with pytest.raises(MarketDataUnavailableError):
            await source.load_quote(graph_fixtures.context(), _product())

    assert len(requests) == 1
    assert len(budget.requests) == 1
    assert len(budget.results) == 1
    assert budget.results[0].status is expected_status
    assert budget.results[0].reason_code == expected_reason


@pytest.mark.asyncio
async def test_quote_source_rejects_aggregating_gateway_before_budget_or_market_call() -> None:
    # 仅研究模式可构造端口，但真正读取报价时必须在预留预算前 fail-closed；
    # 不能用一次预算调用 get_market 聚合多个 HTTP 请求。
    market = AggregatingMarket()
    budget = RecordingBudget()
    source = PublicMarketPlanningQuoteSource(
        market=cast(SingleEndpointQuoteGateway, market),
        budget=budget,
        clock=lambda: NOW,
    )

    with pytest.raises(PlanningServiceError) as error:
        await source.load_quote(graph_fixtures.context(), _product())

    assert error.value.code == "planning_quote_unavailable"
    assert market.calls == 0
    assert budget.requests == []
