# Rose AI Native Constraint Optimization Platform

Rose-AI-COP 是通用的 AI Native 约束优化平台第一版。业务人员用自然语言描述问题，平台生成可校验的优化模型，经人工审阅后交给 OR-Tools CP-SAT 做确定性求解，再把结果交回业务系统。

## 职责划分

| 角色 | 负责 | 不负责 |
| --- | --- | --- |
| AI 建模 | 理解业务，抽取变量、定义域、约束和目标，生成结构化模型 | 直接给出“最优业务决策”或绕过校验 |
| CP-SAT | 对已通过校验的模型做确定性求解，返回状态、目标值、赋值和不可行提示 | 理解业务语义、改写约束 |
| 平台 | 模型治理、人工审阅门禁、求解调度、结果持久化、REST / Webhook 集成 | 替代求解器做搜索，或在未审阅时自动落地 |

求解前有两道门：

1. 模型必须通过 IR 校验（变量引用、类型、定义域、约束字段）。
2. 模型必须经过人工审阅并批准。

## 架构

```
自然语言 / 演示场景 / 手工 IR
        │
        ▼
  AI 建模适配层  ── 有密钥：OpenAI 兼容 LLM
                 ── 无密钥：确定性演示建模器
        │
        ▼
  Model IR 校验（变量 / 定义域 / 约束 / 目标）
        │
        ▼
  人工审阅与版本治理（版本、校验状态、审计）
        │
        ▼
  求解队列 ──► CP-SAT 编译与求解 ──► 结果库
                                      │
                                      ▼
                               REST API / Webhook 桩 / Web UI
```

核心目录：

- `app/ir`：模型中间表示与校验
- `app/modeling`：LLM 适配器与无密钥回退建模器
- `app/solver`：IR 到 CP-SAT 的编译与求解
- `app/platform`：治理、调度、结果交付
- `app/static`：中文 Web 界面
- `app/demos`：护士排班、任务分配

## 本地运行

需要 Python 3.12+。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

浏览器打开 [http://127.0.0.1:8080](http://127.0.0.1:8080)。

建议路径：

1. 加载「护士排班」或「任务分配」，或粘贴示例业务描述后点击「生成模型」。
2. 在审阅区核对变量、约束和 JSON。
3. 点击「批准求解」，再「提交求解」。
4. 在「求解任务」查看状态、目标值和业务解读。

运行测试：

```bash
pytest -q
```

## 启用真实大模型

未配置密钥时，平台使用确定性演示建模器，可识别护士排班、任务分配等内置场景。要接入真实模型，设置 OpenAI 兼容接口：

```bash
export ROSE_LLM_API_KEY=your_key
export ROSE_LLM_BASE_URL=https://api.openai.com/v1
export ROSE_LLM_MODEL=gpt-4o-mini
```

也可使用 `OPENAI_API_KEY`。LLM 输出必须通过同一套 IR 校验；失败时回退到演示建模器。无论来源如何，求解前都要人工审阅。

## 内置演示

- **护士排班**：覆盖早班 / 中班 / 夜班，处理夜班后禁早班、工时上限和均衡目标。
- **任务分配**：五人五项一对一分配，避开技能不匹配，最小化成本。

两套场景都会真正调用 CP-SAT 求解。

## REST 接口摘要

- `POST /api/models/from-text` 从自然语言生成待审阅模型
- `POST /api/models/from-demo` 加载演示模型
- `POST /api/models/{id}/versions/{v}/review` 人工批准或驳回
- `POST /api/models/{id}/versions/{v}/solve` 入队求解
- `GET /api/jobs/{id}` 查询状态与结果
- `POST /api/webhooks` 登记结果回调地址
- `GET /api/audit` 查看治理审计

交互式文档：`/docs`。

## v1 范围

已打通建模、校验、审阅、求解、治理、调度和结果回传。以下能力有意保持轻量：

- 无登录与多租户，操作人仅作审计字段
- 调度为进程内队列，适合单机演示
- Webhook 为投递桩，失败只记账
- 无密钥时只能稳定覆盖内置场景，通用建模依赖 LLM
- 不可行提示在判定不可行后，再用 assumption core 诊断，复杂模型上可能只给出部分冲突约束
