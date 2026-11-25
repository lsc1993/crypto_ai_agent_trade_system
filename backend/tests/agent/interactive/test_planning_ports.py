# T14 规划报价适配器测试：单端点读取只产生一个可计账传输尝试。
# 使用合成行情与内存预算，不访问网络、模型、账户或真实资金。
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import cast
from uuid import UUID, uuid4

import pytest

from app.agent.interactive.adapters.planning_ports import PublicMarketPlanningQuoteSource
from app.agent_runs.attempts import AttemptRequest, AttemptResult, AttemptStatus, StepAttempt
from app.agent_runs.budget import BudgetLimits, BudgetStatus, initial_budget_limits
from app.agent_runs.segments import RunFence
from app.market.contracts import PublicPriceQuote
from app.market.gateway import PublicMarketGateway
from app.shared.agent_types import ProductKey
from tests.agent.interactive import graph_fixtures

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


class QuoteMarket:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def get_quote(self, symbol: str) -> PublicPriceQuote:
        self.calls.append(symbol)
        return PublicPriceQuote(
            price=Decimal("42000"),
            observed_at=NOW,
            fetched_at=NOW,
            source="synthetic_public_quote",
        )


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


@pytest.mark.asyncio
async def test_planning_quote_uses_one_budgeted_single_endpoint_read() -> None:
    market = QuoteMarket()
    budget = RecordingBudget()
    source = PublicMarketPlanningQuoteSource(
        market=cast(PublicMarketGateway, market),
        budget=budget,
        clock=lambda: NOW,
    )
    product = ProductKey(
        venue="binance_usdm",
        symbol="BTCUSDT",
        settlement="USDT",
        kind="linear_perpetual",
    )

    quote = await source.load_quote(graph_fixtures.context(), product)

    assert market.calls == ["BTCUSDT"]
    assert len(budget.requests) == 1
    assert budget.requests[0].category.value == "transport"
    assert len(budget.results) == 1
    assert budget.results[0].status is AttemptStatus.SUCCEEDED
    assert quote.price == Decimal("42000")
