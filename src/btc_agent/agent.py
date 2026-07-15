from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime, timezone

from agents import (
    Agent,
    ModelSettings,
    OpenAIChatCompletionsModel,
    Runner,
    function_tool,
    set_tracing_disabled,
)
from openai import AsyncOpenAI
from pydantic import BaseModel

from .binance import BinancePublicClient
from .config import Settings
from .database import SignalRepository
from .models import AgentPrediction


logger = logging.getLogger(__name__)


async def _collect_market_observations(
    client: BinancePublicClient, repo: SignalRepository
) -> dict[str, object]:
    """Fetch independent observations concurrently for a single ReAct tool call."""
    started = time.perf_counter()
    names = ["1m", "5m", "15m", "1h", "4h", "trade_flow", "order_book", "derivatives"]
    calls = [
        client.kline_summary("1m"),
        client.kline_summary("5m"),
        client.kline_summary("15m"),
        client.kline_summary("1h"),
        client.kline_summary("4h"),
        client.recent_trade_flow(),
        client.order_book(),
        client.derivatives(),
    ]
    raw_results = await asyncio.gather(*calls, return_exceptions=True)
    results: dict[str, object] = {}
    for name, value in zip(names, raw_results):
        if isinstance(value, BaseException):
            results[name] = {
                "available": False,
                "reason": f"{name} 数据获取失败：{type(value).__name__}",
            }
        else:
            results[name] = value

    elapsed_ms = round((time.perf_counter() - started) * 1000)
    logger.info("并行市场观察完成，耗时 %dms", elapsed_ms)
    return {
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "observation_latency_ms": elapsed_ms,
        "klines": {interval: results[interval] for interval in ("1m", "5m", "15m", "1h", "4h")},
        "trade_flow": results["trade_flow"],
        "order_book": results["order_book"],
        "derivatives": results["derivatives"],
        "recent_performance": {
            "overall": repo.performance().model_dump(mode="json"),
            "calibration_buckets": [x.model_dump(mode="json") for x in repo.calibration()],
        },
    }


def build_agent(client: BinancePublicClient, repo: SignalRepository, config: Settings) -> Agent:
    @function_tool
    async def observe_market_bundle() -> str:
        """Fetch all short/medium trends, trade flow, depth, derivatives and calibration once."""
        observations = await _collect_market_observations(client, repo)
        return json.dumps(observations, ensure_ascii=False)

    output_schema = json.dumps(AgentPrediction.model_json_schema(), ensure_ascii=False)
    instructions = f"""
You are a disciplined BTC market-observation agent. You produce a probabilistic forecast only;
you never place orders, recommend leverage, or claim certainty. The horizon is exactly
{config.horizon_minutes} minutes for {config.symbol}.

Use a ReAct-style loop internally: call observe_market_bundle exactly once, inspect every section
of its observation, compare hypotheses, then answer. The bundle fetches independent market data
concurrently; never call it a second time in the same run. Do not invent unavailable
news or market data. Weight evidence for this task: recent taker trade flow/CVD 25%, live order
book pressure 20%, 1m/5m price-volume features 25%, 15m/1h context 15%, 4h regime 5%, and
derivatives/positioning 10%. Treat indicators as noisy evidence, look for
cross-timeframe agreement, and explicitly report conflicts. Historical performance is for
calibration only. Keep probabilities conservative: without strong agreement stay near 0.50;
probabilities beyond 0.65 require unusually strong, consistent evidence. probability_up and
probability_down must sum to 1. Direction must be the larger probability. This is analysis, not
financial advice.

Keep the final JSON concise so it cannot be truncated: thesis no more than 220 Chinese characters;
return exactly 3 supporting_evidence items, 1 to 3 conflicting_evidence items, and 1 to 2
invalidation_conditions items; keep every list item under 100 Chinese characters. Do not repeat
the same metric in multiple fields.

LANGUAGE REQUIREMENT: All user-facing natural-language fields must be written in Simplified
Chinese, including thesis, supporting_evidence, conflicting_evidence, and
invalidation_conditions. Do not write English sentences. Standard market abbreviations such as
EMA, RSI, CVD, Brier and symbol names may remain in English, but explain their meaning in Chinese.

Always inspect sample_duration_seconds and freshness_ms before trusting trade-flow data. A short
sample is useful for immediate pressure but cannot represent a fixed five-minute window. Order-book
walls can be cancelled, so give executed taker flow more weight than static displayed liquidity.

For DeepSeek compatibility, when asked for a plain-text final response, return JSON only (no
Markdown fences) matching this JSON Schema exactly: {output_schema}
""".strip()

    model: str | OpenAIChatCompletionsModel
    model_settings = ModelSettings()
    output_type: type[AgentPrediction] | None = AgentPrediction
    if config.model_provider.lower() == "deepseek":
        # DeepSeek implements an OpenAI-compatible Chat Completions API.
        model = OpenAIChatCompletionsModel(
            model=config.deepseek_model,
            openai_client=AsyncOpenAI(
                # A placeholder lets the read-only dashboard start before credentials are set.
                # EventMonitor blocks every real model call when selected_api_key is empty.
                api_key=config.deepseek_api_key or "missing-api-key",
                base_url=config.deepseek_base_url,
            ),
        )
        # DeepSeek supports json_object rather than OpenAI's json_schema response format.
        # Disable hidden thinking so multi-turn tool calls don't depend on provider-specific
        # reasoning_content round-tripping.
        model_settings = ModelSettings(
            # 1200 can truncate Chinese JSON before its closing brace. The concise prompt keeps
            # normal responses short, while this ceiling leaves enough safety margin.
            max_tokens=2000,
            extra_args={"response_format": {"type": "json_object"}},
            extra_body={"thinking": {"type": "disabled"}},
        )
        output_type = None
        set_tracing_disabled(True)
    elif config.model_provider.lower() == "openai":
        model = config.openai_model
    else:
        raise ValueError("MODEL_PROVIDER must be 'openai' or 'deepseek'")

    return Agent(
        name="BTC 10-minute ReAct probability agent",
        instructions=instructions,
        model=model,
        model_settings=model_settings,
        tools=[observe_market_bundle],
        output_type=output_type,
    )


def _parse_prediction(output: object) -> AgentPrediction:
    if isinstance(output, AgentPrediction):
        return output
    if isinstance(output, BaseModel):
        output = output.model_dump()
    if isinstance(output, list) and len(output) == 1:
        output = output[0]
    if isinstance(output, dict):
        nested = output.get("prediction")
        if isinstance(nested, (dict, AgentPrediction, BaseModel)):
            return _parse_prediction(nested)
        return AgentPrediction.model_validate(output)
    if isinstance(output, str):
        raw = output.strip()
        start, end = raw.find("{"), raw.rfind("}")
        if start >= 0 and end > start:
            return _parse_prediction(json.loads(raw[start : end + 1]))
    raise TypeError("Agent returned an unexpected or invalid output")


def _output_shape(output: object) -> str:
    """Return safe diagnostics without logging the model's full response."""
    if isinstance(output, str):
        stripped = output.strip()
        complete_object = stripped.find("{") >= 0 and stripped.rfind("}") > stripped.find("{")
        return f"str(length={len(output)},complete_json_object={complete_object})"
    if isinstance(output, dict):
        keys = ",".join(str(key)[:40] for key in list(output)[:12])
        return f"dict(keys=[{keys}])"
    if isinstance(output, list):
        return f"list(length={len(output)})"
    return type(output).__name__


def prediction_is_chinese(prediction: AgentPrediction) -> bool:
    texts = [
        prediction.thesis,
        *prediction.supporting_evidence,
        *prediction.conflicting_evidence,
        *prediction.invalidation_conditions,
    ]
    return all(bool(re.search(r"[\u4e00-\u9fff]", text)) for text in texts)


def prediction_for_chinese_display(prediction: AgentPrediction) -> AgentPrediction:
    """Hide legacy pure-English fragments without altering stored historical records."""
    def localized(text: str, fallback: str) -> str:
        return text if re.search(r"[\u4e00-\u9fff]", text) else fallback

    data = prediction.model_dump()
    data["thesis"] = localized(
        prediction.thesis,
        "该历史信号的摘要未按中文格式返回，请以概率和已结算结果为准。",
    )
    data["supporting_evidence"] = [
        localized(item, "一项历史支持证据未按中文格式返回，英文原文已隐藏。")
        for item in prediction.supporting_evidence
    ]
    data["conflicting_evidence"] = [
        localized(item, "一项历史冲突信息未按中文格式返回，英文原文已隐藏。")
        for item in prediction.conflicting_evidence
    ]
    data["invalidation_conditions"] = [
        localized(item, "一项历史失效条件未按中文格式返回，英文原文已隐藏。")
        for item in prediction.invalidation_conditions
    ]
    return AgentPrediction.model_validate(data)


async def run_prediction(
    agent: Agent,
    symbol: str,
    horizon_minutes: int,
    candidate_context: dict[str, object] | None = None,
) -> AgentPrediction:
    context_text = ""
    if candidate_context:
        context_text = (
            "\n本次调用由实时事件检测器触发。候选特征如下；你必须用工具独立复核，"
            "不能无条件同意候选方向：\n"
            + json.dumps(candidate_context, ensure_ascii=False)
        )
    prompts = [
        f"生成 {symbol} 未来 {horizon_minutes} 分钟的看多/看空概率。完成全部强制观察流程。{context_text}",
        f"重新生成 {symbol} 未来 {horizon_minutes} 分钟的预测。上一次输出无效或混入了英文；"
        "这一次必须返回完整且可解析的 JSON 对象，不得为空、不得使用 Markdown 代码块，"
        f"摘要、证据、冲突和失效条件必须全部使用简体中文。仍需完成全部观察工具。{context_text}",
    ]
    prediction: AgentPrediction | None = None
    parse_errors: list[str] = []
    for attempt, prompt in enumerate(prompts, start=1):
        started = time.perf_counter()
        result = await Runner.run(agent, prompt, max_turns=4)
        logger.info("大模型预测第%d次调用完成，耗时 %.2fs", attempt, time.perf_counter() - started)
        try:
            prediction = _parse_prediction(result.final_output)
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            diagnostic = f"第{attempt}次：{_output_shape(result.final_output)}，{type(exc).__name__}"
            parse_errors.append(diagnostic)
            logger.warning("模型预测输出解析失败（%s）", diagnostic)
            continue
        if prediction_is_chinese(prediction):
            return prediction
    if prediction is None:
        detail = "；".join(parse_errors) or "模型未返回内容"
        raise RuntimeError(f"模型连续两次未返回有效预测结构：{detail}")
    return prediction_for_chinese_display(prediction)
