# AGENTS.md

本文件是给编码 Agent（Codex 等）的项目约定。需求文档在 [docs/requirements/](docs/requirements/README.md)，先读索引再动手。

## 项目

天宫医疗：医疗领域多 Agent 系统。FastAPI + LangChain 1.x / LangGraph 1.x，存储用 PostgreSQL、Redis Stack、Neo4j、Milvus、MinIO。Python 3.13。

## 环境与命令

```bash
docker compose up -d                       # 启动中间件
pip install -e ".[dev]"                    # 安装（开发模式）
alembic upgrade head                       # 建表
ruff check src scripts test                # 静态检查，必须通过
pytest -m "not integration"                # 单元测试，离线可跑，必须通过
pytest -m integration                      # 集成测试，需要 docker 中间件和 .env 中的 API Key
uvicorn src.main:app --reload              # 启动服务
```

Windows 环境下用 cmd 或 Git Bash 执行上面的命令。

## 代码约定

- 导入一律写绝对路径，以 `src.` 开头，例如 `from src.core.config import get_settings`。禁止 `from agents.xxx`、`from core.xxx` 这种写法。
- LLM 和 Embedding 只能通过 `src/core/llm.py` 的工厂函数获取。业务代码里不允许直接构造 `ChatOpenAI`、`ChatDeepSeek`、`DashScopeEmbeddings`。
- 配置只从 `src/core/config.py` 的 `Settings` 读取。新增配置项时，同时更新 `.env.example`。
- 需要 LLM 返回结构化数据时，用 `with_structured_output(<Pydantic 模型>)`，不要手工解析 JSON 字符串。
- 全链路异步：有 IO 的函数写成 `async def`，不要在异步代码里调用阻塞的同步 IO。
- 注释和面向用户的文案用中文，标识符用英文。
- 日志用 loguru。不要在日志里输出 API Key、密码、患者手机号、身份证号。

## 测试约定

- 单元测试不能调用真实的 LLM、数据库或网络。LLM 用 `test/conftest.py` 提供的假模型 fixture，外部存储用内存实现或替身对象。
- 需要真实中间件或真实 API 的测试，标记 `@pytest.mark.integration`。
- 新功能必须带测试。修 bug 时先写一个能复现该 bug 的测试。

## 安全与医疗边界

- 系统只做分诊建议，不做诊断。面向患者的结论文案必须带固定免责声明，并提示到医院就诊。免责声明文本在代码里写死，不交给 LLM 生成。
- 识别到急症时，立即提示拨打 120 或去急诊，不再继续追问。
- 接口出错时，返回给客户端的信息里不能有堆栈、SQL 或内部路径。完整错误只写日志。
- `.env` 禁止提交。代码里不能出现真实密钥。

## 提交

- 一个任务一个 commit，提交信息以任务编号开头，例如 `P2-4: 挂号确认阶段`。
- 提交前确认暂存区里没有 `.env`，也没有 `sk-` 开头的真实密钥。发现了就不要提交，先处理。
- 不要改写历史（`git reset --hard`、`git rebase`、`git push --force`），也不要删除不是你创建的文件。
- 不要修改 `docs/requirements/` 下的文件。需求与代码事实冲突时，在 `docs/PROGRESS.md` 里写明冲突点和你的处理方式。
- 每完成一个任务，在 `docs/PROGRESS.md` 追加记录，格式见 [docs/requirements/README.md](docs/requirements/README.md)。
