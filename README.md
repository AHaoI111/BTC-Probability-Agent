<div align="center">

# ₿ BTC 10 分钟事件概率智能体

**让实时成交、盘口结构、跨周期趋势与大模型共同回答一个问题：未来 10 分钟，BTC 更可能上涨还是下跌？**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![OpenAI Agents SDK](https://img.shields.io/badge/OpenAI-Agents_SDK-111827?logo=openai&logoColor=white)
![DeepSeek](https://img.shields.io/badge/DeepSeek-Compatible-4D6BFE)
![FastAPI](https://img.shields.io/badge/FastAPI-Dashboard-009688?logo=fastapi&logoColor=white)
![Tests](https://img.shields.io/badge/tests-17_passed-25D695)
![Trading](https://img.shields.io/badge/trading-manual_only-F0B90B)

事件驱动 · ReAct 推理 · 概率输出 · 自动结算 · 可审计统计 · 单屏 Web 看板

</div>

---

这是一个基于 **OpenAI Agents SDK（Python）** 的只读行情智能体。它持续监听 Binance 公共行情，每 5 秒计算一次短线综合分数；只有市场出现足够强、连续一致的事件候选时，才调用 OpenAI 或 DeepSeek 进行 ReAct 复核，输出 `UP / DOWN` 概率，并在 10 分钟后自动结算与统计。

> [!IMPORTANT]
> 项目不会读取 Binance 账户、不会持有交易权限、不会自动下单。所有信号仅用于研究和手动决策，不构成投资建议。

## Web 看板预览

<div align="center">

![BTC 事件概率智能体 Web 看板](docs/images/dashboard.png)

<sub>实时综合分数、最新方向概率、中文判断证据、候选事件审计、概率校准与预测历史</sub>

</div>

## 为什么做这个项目

固定每 10 分钟询问一次模型，通常会制造大量没有交易价值的中性预测。这个项目改用事件驱动架构：

- **行情先触发，模型后分析**：没有达到门槛就不消耗模型额度；
- **概率而非口号**：同时给出看多、看空概率、支持证据、冲突和失效条件；
- **参考价靠近发布时间**：模型完成后重新读取现价，减少分析延迟造成的价格偏差；
- **每条结果可验证**：SQLite 保存候选、信号、结算价、命中结果和概率评分；
- **兼容双模型提供商**：支持 OpenAI，也支持 DeepSeek 的 OpenAI-compatible API；
- **适合长期观察**：Web 看板展示实时状态、最新信号、概率校准和历史记录。

## 运行效果：2026-07-14 实盘行情观察快照

以下数据直接来自项目本地 SQLite，统计时区为 `Asia/Shanghai`。这只是一天的工程验证样本，不代表长期表现或可实现收益。

| 指标 | 2026-07-14 结果 |
|---|---:|
| 运行时间范围 | 13:06–20:01 |
| 已发布并结算信号 | 13 条 |
| 命中 | 10 条 |
| 方向命中率 | **76.9%** |
| 历史多数类基准 | 69.2% |
| 相对基准提升 | +7.7 个百分点 |
| 平均 Brier Score | 0.216 |
| Mean Log Loss | 0.626 |
| 概率校准误差 ECE | 25.8% |
| 看多信号 | 7 条，命中 4 条 |
| 看空信号 | 6 条，命中 6 条 |

候选事件审计共记录 66 条状态变化：

| 状态 | 数量 | 含义 |
|---|---:|---|
| 等待连续确认 | 44 | 达到门槛，但仍处于连续方向确认阶段 |
| 发布信号 | 13 | 本地方向与模型方向一致，且概率达到门槛 |
| 模型拒绝 | 7 | 方向冲突或概率不足，不发布正式信号 |
| 异常 | 2 | 模型输出结构异常，已保留审计记录 |

候选综合分数绝对值均值为 `0.6725`，单次最高达到 `0.8631`。

<details>
<summary><strong>查看当天全部 13 条信号</strong></summary>

| 时间 | 方向 | 概率 | 参考价 | 10分钟结算价 | 结果 |
|---|---:|---:|---:|---:|---:|
| 13:06 | 看多 | 58% | 62,749.00 | 62,803.90 | ✅ 命中 |
| 13:24 | 看多 | 62% | 62,850.73 | 62,856.33 | ✅ 命中 |
| 13:37 | 看空 | 64% | 62,777.36 | 62,702.54 | ✅ 命中 |
| 13:56 | 看空 | 58% | 62,720.00 | 62,680.18 | ✅ 命中 |
| 15:18 | 看多 | 60% | 62,604.34 | 62,630.15 | ✅ 命中 |
| 15:30 | 看空 | 60% | 62,616.00 | 62,592.94 | ✅ 命中 |
| 16:04 | 看空 | 58% | 62,565.99 | 62,538.00 | ✅ 命中 |
| 16:39 | 看多 | 62% | 62,748.00 | 62,721.99 | ❌ 未命中 |
| 18:25 | 看多 | 68% | 62,707.28 | 62,630.04 | ❌ 未命中 |
| 18:38 | 看多 | 62% | 62,757.86 | 62,840.52 | ✅ 命中 |
| 19:27 | 看多 | 64% | 62,857.92 | 62,856.00 | ❌ 未命中 |
| 19:48 | 看空 | 62% | 62,864.98 | 62,856.96 | ✅ 命中 |
| 20:01 | 看空 | 62% | 62,832.01 | 62,790.01 | ✅ 命中 |

</details>

> [!NOTE]
> 13 条样本远不足以证明策略有效。当天多数类基准已经达到 69.2%，而 ECE 仍有 25.8%，说明概率校准需要更多数据。这里的“命中”只比较 10 分钟后价格方向，没有计算事件合约赔率、手续费、滑点、延迟或实际盈亏。

## 工作流程

```mermaid
flowchart LR
    A["Binance WebSocket<br/>成交 / 深度 / 最优报价"] --> B["每 5 秒计算<br/>本地综合分数"]
    B --> C{"|Score| ≥ 0.60?"}
    C -- 否 --> B
    C -- 是 --> D{"连续 2 次<br/>同方向?"}
    D -- 否 --> B
    D -- 是 --> E["ReAct 综合观察工具<br/>并发获取完整市场快照"]
    E --> F["OpenAI / DeepSeek<br/>比较多空证据"]
    F --> G{"方向一致且<br/>概率 ≥ 58%?"}
    G -- 否 --> H["记录拒绝原因"]
    G -- 是 --> I["锁定最新参考价<br/>发布手动信号"]
    I --> J["10 分钟后按原定时刻结算"]
    J --> K["命中率 / Brier / Log Loss / ECE"]
    H --> L["SQLite 候选审计"]
    K --> M["单屏 Web 看板"]
```

发布信号后进入 5 分钟冷却。由于每条信号在 10 分钟后结算，默认最多允许 2 条信号同时等待结算；冷却时间从数据库恢复，重启不能绕过。

## 本地综合分数

大模型不会每 5 秒运行。系统先使用确定性公式寻找值得分析的短线事件：

```text
Score =
  0.30 × 最近60秒主动成交流失衡
+ 0.20 × 最近10秒订单簿深度失衡
+ 0.20 × 最近60秒价格动量
+ 0.15 × 最近60秒大单成交失衡
+ 0.15 × 放量方向压力
```

分数被限制在 `[-1, 1]`：正值偏多，负值偏空。默认需要达到 `±0.60` 并连续出现两次，才会进入模型复核。

## 大模型会观察什么

智能体每次只调用一次综合观察工具，工具内部并发请求全部信息，再由模型统一推理。与让模型串行调用多个工具相比，这能显著减少往返延迟，同时保留 ReAct 的“观察 → 比较 → 输出”过程。

| 信息 | 主要字段 | 参考权重 |
|---|---|---:|
| 主动成交流 | 最新 1,000 笔成交、Taker 买卖额、CVD、大单方向、样本新鲜度 | 25% |
| 1m / 5m | EMA9/21/50、RSI、收益、波动、量能和短线结构 | 25% |
| 实时订单簿 | 点差、Top5/20/100 深度失衡、微价格偏移、买卖墙 | 20% |
| 15m / 1h | 中短期趋势、价格相对均线位置和跨周期冲突 | 15% |
| 合约仓位 | 资金费率、全市场多空比、Taker 比、持仓量变化 | 10% |
| 4h 环境 | 大级别趋势与超买超卖状态 | 5% |

历史命中率、Brier、Log Loss、ECE 和分桶校准数据仅用于约束概率，不用于追涨杀跌。衍生品接口不可用时，模型必须明确标记数据缺失并降低置信度。

模型最终输出经过 Pydantic 校验：

- `probability_up + probability_down ≈ 1`；
- 方向必须与较大概率一致；
- 概率超过 65% 必须有异常强且一致的证据；
- 摘要、证据、冲突和失效条件必须使用简体中文；
- DeepSeek 返回的 JSON 会进行兼容解析、完整性检查与一次纠正重试。

## Web 看板

运行 `python main.py` 后访问 `http://127.0.0.1:8000`：

- 实时显示监控状态、综合分数、确认次数、主动成交流和深度失衡；
- 最新信号突出显示方向、概率、参考价、结算倒计时和中文证据；
- 新信号发布时出现绿色/红色脉冲提醒，避免错过手动操作时机；
- 展示命中率、多数类基准、Brier、Log Loss、ECE 和概率校准；
- 候选事件审计保留模型拒绝、冷却、异常与发布原因；
- 最近 50 条预测历史在表格内部滚动，桌面端保持单屏布局。

## 快速开始

要求 Python 3.11+。下面命令直接使用系统 Python；如希望隔离依赖，也可以自行创建虚拟环境。

### Windows PowerShell

```powershell
python -m pip install -r requirements.txt
python -m pip install -e .
Copy-Item .env.example .env
```

### macOS / Linux

```bash
python -m pip install -r requirements.txt
python -m pip install -e .
cp .env.example .env
```

编辑 `.env`，选择模型提供商并填入对应密钥，然后启动：

```bash
# 默认启动事件监控和 Web 看板
python main.py

# 仅在终端常驻运行
python main.py run

# 强制立即生成一次预测
python main.py once

# 补结算已到期信号
python main.py settle

# 查看最近20条历史和统计
python main.py history --limit 20
```

项目统一使用 `main.py` 作为启动入口；无参数运行时等同于 `web` 子命令。

## Docker

构建镜像：

```bash
docker build -t btc-event-agent .
```

启动容器并持久化 SQLite 数据：

```bash
docker run --rm \
  --name btc-event-agent \
  -p 8000:8000 \
  --env-file .env \
  -e WEB_HOST=0.0.0.0 \
  -e DATABASE_PATH=/app/data/signals.db \
  -v "${PWD}/data:/app/data" \
  btc-event-agent
```

Windows PowerShell 可以使用单行命令：

```powershell
docker run --rm --name btc-event-agent -p 8000:8000 --env-file .env -e WEB_HOST=0.0.0.0 -e DATABASE_PATH=/app/data/signals.db -v "${PWD}/data:/app/data" btc-event-agent
```

启动后访问 `http://127.0.0.1:8000`，Docker 会通过 `/health` 自动检查服务状态。镜像构建上下文通过 `.dockerignore` 排除 `.env`、数据库、日志和本地虚拟环境，模型密钥不会被写入镜像。

## 模型配置

### DeepSeek

```dotenv
MODEL_PROVIDER=deepseek
DEEPSEEK_API_KEY=你的密钥
DEEPSEEK_MODEL=deepseek-v4-flash
DEEPSEEK_BASE_URL=https://api.deepseek.com
```

### OpenAI

```dotenv
MODEL_PROVIDER=openai
OPENAI_API_KEY=你的密钥
OPENAI_MODEL=gpt-5-mini
```

DeepSeek 通过 Agents SDK 的 OpenAI-compatible Chat Completions 适配层接入，使用 `json_object` 输出并在本地完成结构校验。`.env` 已被 `.gitignore` 排除，请勿将真实密钥提交到 GitHub。

## 关键参数

| 环境变量 | 默认值 | 说明 |
|---|---:|---|
| `SYMBOL` | `BTCUSDT` | 预测交易对 |
| `HORIZON_MINUTES` | `10` | 信号结算周期 |
| `SIGNAL_MODE` | `event` | `event` 事件驱动，`fixed` 固定时间 |
| `MONITOR_INTERVAL_SECONDS` | `5` | 本地综合分数计算间隔 |
| `CANDIDATE_SCORE_THRESHOLD` | `0.60` | 候选分数绝对值门槛 |
| `SIGNAL_CONFIRMATION_COUNT` | `2` | 同方向连续确认次数 |
| `MIN_SIGNAL_PROBABILITY` | `0.58` | 大模型正式发布概率门槛 |
| `SIGNAL_COOLDOWN_SECONDS` | `300` | 两条已发布信号的最短间隔 |
| `LLM_EVALUATION_COOLDOWN_SECONDS` | `60` | 模型拒绝后的再次评估冷却 |
| `MAX_ACTIVE_SIGNALS` | `2` | 最多同时等待结算的信号数 |
| `DATABASE_PATH` | `data/signals.db` | SQLite 数据库路径 |

完整中文注释见 [`.env.example`](.env.example)。

## 结算与评估

信号生成完成后，程序读取最新 Binance 现货价作为参考价，并记录固定到期时刻。到期后使用该时刻第一笔可得聚合成交价结算；即使程序延迟运行，也会尝试按原定时刻补结算。

| 指标 | 解释 |
|---|---|
| Accuracy | 方向命中率 |
| Baseline Accuracy | 始终猜历史多数方向的基准 |
| Brier Score | 概率预测质量，越小越好；恒定 50% 的参考值约为 0.25 |
| Log Loss | 对高置信度错误施加更大惩罚，越小越好 |
| ECE | 预测信心与实际命中率的加权偏差，越小越好 |

建议至少积累数百条信号，再比较不同策略版本、模型和概率区间。

## 项目结构

```text
src/btc_agent/
├── agent.py          # Agents SDK、ReAct 综合观察与结构化输出
├── market_stream.py  # Binance WebSocket 实时滚动窗口
├── event_monitor.py  # 候选检测、确认、冷却和发布门控
├── binance.py        # 只读 REST 行情、盘口和衍生品数据
├── indicators.py     # EMA、RSI、波动率等确定性特征
├── models.py         # Pydantic 数据模型
├── database.py       # SQLite 信号、结算、审计与统计
├── service.py        # 信号生成和到期结算
├── web.py            # FastAPI 服务
├── web_assets/       # 单屏 Web 看板
└── cli.py            # 命令行入口
```

## 测试

测试完全离线，不调用 OpenAI、DeepSeek 或 Binance：

```bash
pytest -q
```

当前覆盖数据库结算、概率校准、实时事件特征、市场成交流、模型输出解析、中文显示、候选门控、并发观察降级和主程序入口，共 `17 passed`。

## 安全与设计边界

- Binance 侧只调用无鉴权公共行情接口；
- 不包含下单、账户、仓位、提现或交易 API；
- 现货主域名遇到 `403/451` 时回退至官方只读行情域名；
- 合约数据不可用时降级运行，不虚构缺失数据；
- 不声称读取实时新闻、社交媒体或链上数据；
- API Key 仅用于所选大模型提供商；
- 所有模型输出都经过本地类型、概率和方向一致性校验；
- 网络或模型失败会写入候选审计，不会伪造正式信号。

## 后续方向

- [ ] 并行记录“纯综合分数 / 统计模型 / LLM 复核”三套结果；
- [ ] 增加策略版本对比与按时段统计；
- [ ] 增加可选的候选预警，但与正式信号明确区分；
- [ ] 导出 CSV / JSON 研究数据；
- [ ] 增加 Docker 与 GitHub Actions；
- [ ] 在样本量充足后进行可靠性图和滚动窗口回测。

---

<div align="center">

**先记录，后相信；先校准概率，再讨论策略。**

本项目仅用于技术研究和辅助判断，不构成任何投资建议。

</div>
