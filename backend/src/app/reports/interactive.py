# 定义交互式 Agent 的安全业务产物投影：市场报告、决策说明与计划引用。
# 本模块只保存模型已校验的定性文本、证据/事实引用和计划引用，不复制金额、数量、
# 保证金、费率、账户信息或原始 Prompt/隐藏推理；公开读取必须过滤内部 context_manifest。
# 产物正文由服务端构造并计算稳定指纹，数据库行只作为不可变版本，读取端重新校验归属与 SHA。
from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import Field, JsonValue, field_validator, model_validator

from app.shared.agent_types import (
    AgentModel,
    ArtifactRef,
    JsonObject,
    UtcDateTime,
    is_sha256,
    require_utc,
    sha256_json,
)

# 内部上下文清单不是业务报告；公开产物查询必须显式排除，避免把内部快照当用户结果。
INTERNAL_ARTIFACT_TYPE = "context_manifest"
# 本任务持久化的业务产物类型；计划正文保留在受限 planning 表，只投影 ArtifactRef。
MARKET_REPORT_ARTIFACT_TYPE = "market_report"
DECISION_ARTIFACT_TYPE = "decision"
PUBLIC_ARTIFACT_TYPES = (MARKET_REPORT_ARTIFACT_TYPE, DECISION_ARTIFACT_TYPE)

_SAFE_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")


# 产物类别；manual_plan 只携带引用，不内嵌完整计划。
class InteractiveArtifactKind(StrEnum):
    MARKET_REPORT = "market_report"
    DECISION = "decision"
    MANUAL_PLAN = "manual_plan"


# 报告/决策中的事实引用仍只保存目标与事实标识，数值由本地规划/证据渲染。
class ArtifactFactRef(AgentModel):
    target: str = Field(pattern=r"^[a-z][a-z0-9_.:-]{0,63}$")
    fact_id: str = Field(pattern=r"^[A-Za-z0-9._:-]{1,128}$")


# 单个定性块；文本有界、证据标识必须是 UUID，最多保留契约允许的引用数量。
class ArtifactBlock(AgentModel):
    text: str = Field(min_length=1, max_length=4_000)
    evidence_ids: tuple[UUID, ...] = Field(default=(), max_length=32)
    fact_refs: tuple[ArtifactFactRef, ...] = Field(default=(), max_length=16)

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or "\x00" in normalized:
            raise ValueError("产物文本必须有界且不能包含 NUL")
        return normalized

    @field_validator("evidence_ids")
    @classmethod
    def validate_evidence_ids(cls, value: tuple[UUID, ...]) -> tuple[UUID, ...]:
        if len(set(value)) != len(value):
            raise ValueError("产物证据标识不能重复")
        if any(item.int == 0 for item in value):
            raise ValueError("产物证据标识不能是全零 UUID")
        return value

    @model_validator(mode="after")
    def validate_fact_refs(self) -> ArtifactBlock:
        keys = tuple((item.target, item.fact_id) for item in self.fact_refs)
        if len(set(keys)) != len(keys):
            raise ValueError("同一产物块不能重复引用同一事实")
        return self


# 市场报告产物：只含定性市场结构、证据/事实引用和限制，不内嵌财务计划。
class MarketReportArtifact(AgentModel):
    contract_version: Literal["interactive_market_report_v1"] = "interactive_market_report_v1"
    blocks: tuple[ArtifactBlock, ...] = Field(default=(), max_length=12)
    limitations: tuple[str, ...] = Field(default=(), max_length=16)

    @field_validator("limitations")
    @classmethod
    def validate_limitations(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(value)) != len(value):
            raise ValueError("报告限制不能重复")
        if any(_SAFE_CODE.fullmatch(item) is None for item in value):
            raise ValueError("报告限制必须是稳定短码")
        return value


# 决策说明产物：只含模型对候选/等待/放弃的定性解释和安全摘要。
# selected_candidate_id 与 plan_ref 是引用，不含数量、价格或资金值。
class DecisionArtifact(AgentModel):
    contract_version: Literal["interactive_decision_v1"] = "interactive_decision_v1"
    blocks: tuple[ArtifactBlock, ...] = Field(default=(), max_length=8)
    selected_candidate_id: str | None = Field(default=None, max_length=128)
    plan_ref: ArtifactRef | None = None
    no_plan_reasons: tuple[str, ...] = Field(default=(), max_length=8)
    limitations: tuple[str, ...] = Field(default=(), max_length=16)
    safe_summary: str = Field(min_length=1, max_length=2_000)

    @field_validator("selected_candidate_id")
    @classmethod
    def validate_candidate_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if len(value) > 128 or any(character.isspace() for character in value):
            raise ValueError("候选标识必须是有界非空标识")
        return value

    @field_validator("no_plan_reasons", "limitations")
    @classmethod
    def validate_codes(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(value)) != len(value):
            raise ValueError("决策原因/限制不能重复")
        if any(_SAFE_CODE.fullmatch(item) is None for item in value):
            raise ValueError("决策原因/限制必须是稳定短码")
        return value

    @field_validator("safe_summary")
    @classmethod
    def validate_summary(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or "\x00" in normalized:
            raise ValueError("决策摘要必须有界且不能包含 NUL")
        return normalized

    @model_validator(mode="after")
    def validate_shape(self) -> DecisionArtifact:
        if self.plan_ref is not None and self.selected_candidate_id is None:
            raise ValueError("携带计划引用的决策必须绑定候选标识")
        if self.plan_ref is not None and self.no_plan_reasons:
            raise ValueError("有计划决策不能同时声明无计划原因")
        if self.plan_ref is None and not self.no_plan_reasons:
            raise ValueError("无计划决策必须说明稳定原因")
        return self


# 数据库中的不可变业务产物；document 的 SHA 必须与行内 sha256 一致。
class StoredInteractiveArtifact(AgentModel):
    artifact_id: UUID
    workspace_id: UUID
    run_id: UUID
    revision: int = Field(ge=1)
    artifact_type: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    quality: str | None = Field(default=None, max_length=16)
    sha256: str
    document: JsonObject
    created_at: UtcDateTime

    @field_validator("sha256")
    @classmethod
    def validate_sha256(cls, value: str) -> str:
        if not is_sha256(value):
            raise ValueError("产物指纹必须是 64 位小写十六进制")
        return value

    @field_validator("created_at")
    @classmethod
    def validate_created_at(cls, value: datetime) -> datetime:
        return require_utc(value)

    @model_validator(mode="after")
    def validate_digest(self) -> StoredInteractiveArtifact:
        if sha256_json(self.document) != self.sha256:
            raise ValueError("产物正文与指纹不一致")
        return self

    # 转换为公开视图；内部 context_manifest 永远不会被当作业务报告。
    def public_view(self) -> InteractiveArtifactView:
        if self.artifact_type == MARKET_REPORT_ARTIFACT_TYPE:
            return InteractiveArtifactView(
                artifact_id=self.artifact_id,
                artifact_type=InteractiveArtifactKind.MARKET_REPORT,
                sha256=self.sha256,
                quality=self.quality,
                created_at=self.created_at,
                market_report=MarketReportArtifact.model_validate(self.document),
            )
        if self.artifact_type == DECISION_ARTIFACT_TYPE:
            return InteractiveArtifactView(
                artifact_id=self.artifact_id,
                artifact_type=InteractiveArtifactKind.DECISION,
                sha256=self.sha256,
                quality=self.quality,
                created_at=self.created_at,
                decision=DecisionArtifact.model_validate(self.document),
            )
        raise ValueError("该产物类型不能作为公开业务产物返回")


# 公开产物视图；manual_plan 只携带不可变引用，绝不内嵌完整财务计划。
class InteractiveArtifactView(AgentModel):
    artifact_id: UUID
    artifact_type: InteractiveArtifactKind
    sha256: str
    quality: str | None = Field(default=None, max_length=16)
    created_at: UtcDateTime
    market_report: MarketReportArtifact | None = None
    decision: DecisionArtifact | None = None
    plan_ref: ArtifactRef | None = None

    @field_validator("sha256")
    @classmethod
    def validate_sha256(cls, value: str) -> str:
        if not is_sha256(value):
            raise ValueError("产物指纹必须是 64 位小写十六进制")
        return value

    @field_validator("created_at")
    @classmethod
    def validate_created_at(cls, value: datetime) -> datetime:
        return require_utc(value)

    @model_validator(mode="after")
    def validate_shape(self) -> InteractiveArtifactView:
        payloads = sum(
            item is not None for item in (self.market_report, self.decision, self.plan_ref)
        )
        if payloads != 1:
            raise ValueError("公开产物必须且只能携带一种正文/引用")
        if self.artifact_type is InteractiveArtifactKind.MARKET_REPORT:
            valid = self.market_report is not None
        elif self.artifact_type is InteractiveArtifactKind.DECISION:
            valid = self.decision is not None
        else:
            valid = self.plan_ref is not None
        if not valid:
            raise ValueError("产物类型与正文/引用不一致")
        return self


# 计划产物公开投影；只验证引用形状，不读取或复制计划财务正文。
def manual_plan_artifact_view(
    *,
    plan_ref: ArtifactRef,
    created_at: datetime,
    quality: str | None = None,
) -> InteractiveArtifactView:
    return InteractiveArtifactView(
        artifact_id=plan_ref.artifact_id,
        artifact_type=InteractiveArtifactKind.MANUAL_PLAN,
        sha256=plan_ref.sha256,
        quality=quality,
        created_at=require_utc(created_at),
        plan_ref=plan_ref,
    )


# 把任意 JSON 文档校验成安全业务产物；未知类型/额外字段直接拒绝。
def parse_public_artifact(
    *,
    artifact_type: str,
    document: JsonValue,
) -> MarketReportArtifact | DecisionArtifact:
    if not isinstance(document, dict):
        raise ValueError("产物正文必须是 JSON 对象")
    payload = document
    if artifact_type == MARKET_REPORT_ARTIFACT_TYPE:
        return MarketReportArtifact.model_validate(payload)
    if artifact_type == DECISION_ARTIFACT_TYPE:
        return DecisionArtifact.model_validate(payload)
    raise ValueError("未知公开产物类型")


__all__ = [
    "DECISION_ARTIFACT_TYPE",
    "INTERNAL_ARTIFACT_TYPE",
    "MARKET_REPORT_ARTIFACT_TYPE",
    "PUBLIC_ARTIFACT_TYPES",
    "ArtifactBlock",
    "ArtifactFactRef",
    "DecisionArtifact",
    "InteractiveArtifactKind",
    "InteractiveArtifactView",
    "MarketReportArtifact",
    "StoredInteractiveArtifact",
    "manual_plan_artifact_view",
    "parse_public_artifact",
]
