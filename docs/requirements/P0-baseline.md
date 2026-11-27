# P0 仓库收口

## 目标

做完 P0 后，仓库要满足四点：能安装，所有模块能导入，有离线可跑的测试，有 CI。P0 不新增业务功能，也不修问诊的业务逻辑（那是 P2 的事）。

## 现状（2026-11-28 核对代码所得）

| 编号 | 问题 | 位置 |
|---|---|---|
| S1 | `.gitignore` 忽略了 `docs` 和 `/test`，需求文档和测试都进不了仓库 | `.gitignore` 第 74 行、第 142 行 |
| S2 | 导入写法混用。大部分用 `src.xxx`，少数用 `agents.xxx`、`core.xxx`。同一模块会被加载两次，`lru_cache` 和模块级单例各有两份 | `src/agents/supervisor_agent.py` 第 6~11 行，`src/agents/workers/inquiry_agent.py` 第 6 行，`test/` 下两个测试 |
| S3 | `setup.py` 用了 `package_dir={"": "src"}`，所以 `import agents` 能成功，这是 S2 能跑起来的原因 | `setup.py` |
| S4 | 代码引用了 `Settings` 里不存在的配置项：`CHAT_MODEL`（10 处）、`EMBEDDING_MODEL`（9 处）、`BASE_URL_CHAT`（3 处）、`MINERU_API_URL`、`MINERU_TIMEOUT`、`MINERU_BACKEND`。运行到这些代码时会抛 `AttributeError` | 用 `grep -rn "settings\.\(CHAT_MODEL\|EMBEDDING_MODEL\|BASE_URL_CHAT\|MINERU_\)" src scripts` 查 |
| S5 | LLM 和 Embedding 在 16 个地方各自构造。问诊用 `ChatDeepSeek` 配上千问的模型名，模型名和服务商对不上 | `grep -rn "ChatDeepSeek(\|ChatOpenAI(\|DashScopeEmbeddings(" src scripts` |
| S6 | `.env.example` 和 `Settings` 字段对不上（例如 `.env.example` 里有 `CHAT_MODEL`，`Settings` 里没有） | `.env.example` |
| S7 | `worker_tools.py` 里 4 个工具函数和 `WORKER_TOOLS` 各定义了两遍，导入也重复了一遍 | `src/agents/tools/worker_tools.py` 第 84~147 行与第 150~215 行 |
| S8 | `inquiry_agent.py` 有三处错误：`from dataclasses import Field` 应为 pydantic 的 `Field`；`from core.base_model import BaseModel` 导入的是 SQLAlchemy 的 ORM 基类，应为 pydantic 的 `BaseModel`；用了 `uuid` 却没有导入。`AppointmentResult` 和 `mock_create_appointment` 定义了两遍 | `src/agents/workers/inquiry_agent.py` |
| S9 | `main.py` 没有注册任何业务路由，`/api/v1/chat` 访问不到 | `src/main.py` 第 85 行 |
| S10 | `data/eval/` 下三个 `.json.py` 文件都是 0 字节 | `data/eval/` |
| S11 | `data/raw/medical.json`（47 MB）进了 git | `git ls-files data` |
| S12 | 没有 lint 配置；测试不能离线运行；`test/neo4j111.py` 是临时脚本 | `test/` |

## 任务

### P0-1 修 `.gitignore` 并提交基线

1. `.gitignore` 删除 `docs` 和 `/test` 两行。新增这几项：`.vscode/`、`data/raw/`、`docker/`（已有，保留）、`.ruff_cache/`。
2. `data/raw/medical.json` 已经被 git 跟踪。执行 `git rm --cached data/raw/medical.json`，本地文件保留。P1-3 会提供下载脚本。同样，`git ls-files -ci --exclude-standard` 列出的其他已跟踪但被忽略的文件（如 `__pycache__`）也用 `git rm --cached` 从索引移除。
3. 删除 `data/eval/` 下三个 0 字节的 `.json.py` 文件。评测数据在 P6 由 `scripts/prepare_eval_dataset.py` 生成。
4. 删除 `test/neo4j111.py`。把 `test/gradio_rag_test.py` 移到 `demos/gradio_rag.py`，它依赖的 `src/rag/` 会在 P3 合并，在那之前允许它跑不通。
5. 检查密钥：`git add -A` 之后，执行 `git diff --cached --name-only | grep -E "(^|/)\.env$"` 和 `git grep --cached -nE "sk-[A-Za-z0-9]{10,}"`，两条都不能有输出。有输出就不要提交，把文件和行号记进 `docs/PROGRESS.md`，并把该文件从暂存区移除（不要删除本地文件）。
6. 把暂存的改动（含 `docs/requirements/`、`AGENTS.md`、`alembic/` 下新的迁移文件、`test/` 下的测试）作为一个 commit 提交，提交信息为 `P0-1: 基线提交`。
7. 新建 `docs/PROGRESS.md`，写上标题和 P0-1 的第一条记录（格式见 [README.md](README.md) 的"进度记录"）。

验收（`docs/PROGRESS.md` 的改动不计入）：
- `git status` 干净。
- `git ls-files | grep -E "^\.env$|medical\.json|__pycache__"` 无输出。
- `git ls-files docs/requirements AGENTS.md test` 能列出文件。
- `git grep -nE "sk-[A-Za-z0-9]{10,}"` 无输出。

### P0-2 统一导入路径和打包方式

1. `setup.py` 去掉 `package_dir={"": "src"}`，改成 `packages=find_packages(include=["src", "src.*"])`。`src/` 下每个子包都要有 `__init__.py`（`src/agents/knowledge/`、`src/rag/generation/`、`src/rag/ingestion/`、`src/rag/retrieval/` 目前缺）。
2. 把所有 `from agents.`、`from core.`、`from infra.`、`from modules.`、`from api.`、`from utils.` 开头的导入改成 `from src.` 开头。
3. 删除 `supervisor_agent.py` 里的 `load_dotenv()`。配置统一由 `Settings` 读取 `.env`。
4. `setup.py` 的 `extras_require["dev"]` 改为：`pytest`、`pytest-asyncio`、`httpx`、`ruff`、`fakeredis`。
5. 新建 `pyproject.toml`，只放 ruff 配置：
   - `target-version = "py313"`，`line-length = 120`
   - `select = ["E9", "F", "I", "TID251"]`
   - `TID251` 禁止的 API：`langchain_openai.ChatOpenAI`、`langchain_deepseek.ChatDeepSeek`、`langchain_community.embeddings.DashScopeEmbeddings`，提示信息写"请使用 src.core.llm 中的工厂函数"。
   - `src/core/llm.py` 对 `TID251` 豁免。
6. 执行 `ruff check --fix src scripts test`，手动修掉剩下的报错。P0-3 之前 `TID251` 会报错，先在 P0-2 里把 `TID251` 暂时注释掉，P0-3 再打开。

验收：
- `pip install -e ".[dev]"` 成功。
- `grep -rnE "^\s*from (agents|core|infra|modules|api|utils)\." src scripts test` 无输出。
- `python -c "import src.main, src.agents.supervisor_agent, src.agents.inquiry.graph, src.api.routers.chat, src.api.routers.knowledge"` 不报错。导入时不能连接任何外部服务。如果某个模块在导入时就连 Redis、Neo4j 或调用 API，改成首次使用时再初始化。
- `ruff check src scripts test` 通过。

### P0-3 配置项和模型工厂

1. `Settings` 改成下面这组 LLM 配置，删除代码里对 `CHAT_MODEL`、`EMBEDDING_MODEL`、`BASE_URL_CHAT` 的所有引用：

   | 字段 | 类型 | 默认值 |
   |---|---|---|
   | `LLM_PROVIDER` | `Literal["dashscope", "deepseek"]` | `"dashscope"` |
   | `DASHSCOPE_API_KEY` | `str` | `""` |
   | `DASHSCOPE_BASE_URL_CHAT` | `str` | `"https://dashscope.aliyuncs.com/compatible-mode/v1"` |
   | `DASHSCOPE_MODEL_FLASH` | `str` | 保留现值 |
   | `DASHSCOPE_MODEL_MAX` | `str` | 保留现值 |
   | `DASHSCOPE_EMBEDDINGS` | `str` | 保留现值 |
   | `EMBEDDING_DIM` | `int` | `1024` |
   | `DEEPSEEK_API_KEY` | `str` | `""` |
   | `DEEPSEEK_MODEL_FLASH` | `str` | 保留现值 |
   | `DEEPSEEK_MODEL_PRO` | `str` | 保留现值 |
   | `MINERU_API_URL` | `str` | `"http://localhost:8000"` |
   | `MINERU_TIMEOUT` | `int` | `300` |
   | `MINERU_BACKEND` | `str` | 看 `src/agents/knowledge/mineru_client.py` 里怎么用，取它期望的默认值 |

2. 新建 `src/core/llm.py`，提供两个函数：

   ```python
   def get_chat_model(tier: Literal["fast", "strong"] = "fast", temperature: float = 0.3) -> BaseChatModel: ...
   def get_embeddings() -> Embeddings: ...
   ```

   - `LLM_PROVIDER="dashscope"` 时用 `ChatOpenAI`，配上 `DASHSCOPE_BASE_URL_CHAT`。`fast` 对应 `DASHSCOPE_MODEL_FLASH`，`strong` 对应 `DASHSCOPE_MODEL_MAX`。
   - `LLM_PROVIDER="deepseek"` 时用 `ChatDeepSeek`。`fast` 对应 `DEEPSEEK_MODEL_FLASH`，`strong` 对应 `DEEPSEEK_MODEL_PRO`。
   - Embedding 始终用 DashScope。
   - 按参数缓存实例（`functools.lru_cache`），同样参数多次调用返回同一个对象。
   - 所选服务商的 API Key 为空时，调用这两个函数抛出 `ConfigError`，提示信息里写明缺哪个环境变量。不能等到第一次请求 API 时才失败。
3. 把 S5 列出的 16 处构造全部替换成工厂调用。选 `tier` 的规则：Supervisor 主模型、结论生成、NL2Cypher、NL2SQL 用 `strong`；其余（症状提取、口语化、摘要、意图判断）用 `fast`。
4. 打开 P0-2 里暂时注释掉的 `TID251`。
5. `.env.example` 改成与 `Settings` 一一对应，每个字段一行注释。API Key 写成 `your-key-here`。

验收：
- `grep -rn "settings\.\(CHAT_MODEL\|EMBEDDING_MODEL\|BASE_URL_CHAT\)" src scripts` 无输出。
- `ruff check src scripts test` 通过（包括 `TID251`）。
- 新增 `test/core/test_llm.py`，覆盖：两个服务商各自返回正确的类和模型名；缓存生效；Key 为空时抛 `ConfigError`。测试用 `monkeypatch` 设置环境变量，并清空 `get_settings` 的缓存。

### P0-4 清理重复代码和明显错误

1. `worker_tools.py`：删掉第二份重复的工具定义和重复的导入。`UserContext` 移到新文件 `src/agents/context.py`，字段为 `user_id: str`、`session_id: str`、`patient_id: int | None = None`。所有使用 `UserContext` 的地方改成从这里导入。
2. `inquiry_agent.py`：修 S8 列出的三处导入错误，删掉重复定义和注释掉的旧版 `handle_handoff`。只保留一份 `AppointmentResult`、`mock_create_appointment`、`handle_handoff`。
3. `supervisor_agent.py`：删掉末尾的 `chat_endpoint` 函数，它和 `src/api/routers/chat.py` 的功能重复。
4. `main.py`：注册 `chat` 和 `knowledge` 两个路由。

验收：
- `python -c "from src.agents.tools.worker_tools import WORKER_TOOLS; assert len(WORKER_TOOLS) == 5"` 通过。
- `uvicorn src.main:app` 能启动（中间件没起时允许打错误日志，但进程不能退出）。`GET /health` 返回 `{"status": "ok"}`，`GET /openapi.json` 里能看到 `/api/v1/chat`。

### P0-5 测试基础设施

1. `pytest.ini` 注册两个 marker：`integration`（需要 docker 中间件和真实 API Key）、`slow`。
2. 新建 `test/fakes.py`，实现 `FakeChatModel`，继承 `BaseChatModel`：
   - 构造时传入一个响应队列。队列元素可以是字符串（作为 `AIMessage` 的内容返回）或 Pydantic 对象（作为 `with_structured_output` 的结果返回）。
   - `with_structured_output(schema)` 返回一个 Runnable，`ainvoke` 时从队列取下一个元素。取到的是 `schema` 的实例就直接返回，取到的是 `dict` 就用 `schema.model_validate` 转换。
   - 队列空了还被调用时抛 `AssertionError`，错误信息里带上本次调用的 prompt 前 200 字，方便定位测试漏写了哪次响应。
   - 记录每次调用的输入，供测试断言。
3. `test/conftest.py` 提供 fixture：`fake_llm`（返回 `FakeChatModel` 的工厂）、`fake_redis`（用 `fakeredis.aioredis.FakeRedis`）。
4. 现有的 `test/test_supervisor_agent.py` 改用 `src.` 导入并标记为 `integration`，`test/test_inquiry_agent.py` 删除（P2 会写新的测试）。
5. 新增 `test/test_conventions.py`：扫描 `src/` 下所有 `.py` 文件，断言没有 S2 那种非 `src.` 开头的项目内导入。

验收：
- `pytest -m "not integration"` 通过，且在断网、没有 `.env` 的环境下也能通过。
- 新增 `test/test_fakes.py`，覆盖 `FakeChatModel` 的普通调用、结构化输出、队列耗尽三种情况。

### P0-6 CI

新建 `.github/workflows/ci.yml`：push 和 pull request 时触发，Python 3.13，执行 `pip install -e ".[dev]"`、`ruff check src scripts test`、`pytest -m "not integration"`。

验收：YAML 能被 `python -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml'))"` 解析。仓库推到 GitHub 后 CI 通过。

## 不做

- 不改问诊、知识库的业务逻辑，包括 `chat.py` 里调用 `run_inquiry` 传错参数的问题（P2-1 处理）。
- 不合并 `src/rag/` 和 `src/nl2sql/`（P3 处理）。
- 不改数据库表结构和迁移（P1 处理）。
- 不升级依赖版本。
