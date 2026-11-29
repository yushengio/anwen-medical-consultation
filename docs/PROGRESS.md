# 实施进度

## P0-1：修 `.gitignore` 并提交基线

- Commit：`f46ca0aad639386aae3f45fc0b0e51c1823ab7c7`。
- 验收：已暂存扫描 `.env` 文件名和 `sk-` 密钥，均无命中。首次扫描发现 `scripts/init_public_datasets.py:46` 硬编码凭据，已替换为从 `Settings` 读取的 `DASHSCOPE_API_KEY`，复扫无命中。
- 验收命令：暂存密钥扫描 `git diff --cached --name-only | Select-String '(^|/)\.env$'`、`git grep --cached -nE 'sk-[A-Za-z0-9]{10,}'` 均无输出。提交后运行状态检查、索引文件过滤、需求/测试文件列表和密钥扫描均通过。
- 未验证：无环境依赖验收项。
- 与文档不一致：发现基线草稿含有硬编码 DashScope 凭据；按安全约定改为读取配置，避免将凭据提交。
- 审查留意：`data/raw/medical.json` 已从 Git 索引移除，本地原文件保留；空评测占位文件及临时 Neo4j 脚本已删除，Gradio 示例已移动至 `demos/gradio_rag.py`。

## P0-2：统一导入路径和打包方式

- Commit：`c8fb419ad858d130ddfc234e71f419f989fd7d30`。
- 验收命令：`conda run -n tiangong python -m pip install -e '.[dev]'` 成功；`rg -n '^[[:space:]]*from (agents|core|infra|modules|api|utils)\.' src scripts test` 无输出；指定五个模块的 `python -c` 导入通过；`ruff check src scripts test` 通过。
- 未验证：无环境依赖验收项。
- 与文档不一致：P0-2 lint 发现 NL2SQL 的 SQL 返回值与消费者约定不一致且 `search_sql` 引用了未定义的 `validated`。为使错误可静态检查并保持已有消费者接口一致，改为返回查询数据与已校验 SQL，并适配融合检索；另外提前修复重复预约函数和其 `uuid`/Pydantic 导入问题，确保本任务要求的全仓 lint 和导入验收通过。
- 审查留意：Ruff `TID251` 在本阶段保持关闭，待 P0-3 模型工厂接入后启用。

## P0-3：配置项和模型工厂

- Commit：`5385a2b2053e33b1c82131e3a75ccdee278d466f`。
- 验收命令：`rg -n 'settings\.(CHAT_MODEL|EMBEDDING_MODEL|BASE_URL_CHAT)' src scripts` 无输出；`ruff check src scripts test` 通过（含 `TID251`）；`pytest test/core/test_llm.py -q` 通过（6 passed）。另检查 `.env.example` 与 `Settings.model_fields` 完全对应，无缺少或多余字段。
- 未验证：无真实模型 API 调用；该项由单元测试替身覆盖，实际 API Key 连通性本任务不要求。
- 与文档不一致：`mineru_client.py` 仅从配置读取 `MINERU_BACKEND`，代码中没有可沿用的后端默认值；按 MinerU 常用解析入口设置为 `pipeline`，后续应与部署版本核对。
- 审查留意：所有模型与 Embedding 的直接构造仅保留在 `src/core/llm.py`，业务代码统一走缓存工厂。

## P0-4：清理重复代码和明显错误

- Commit：`1282209285e1c26561e1963771ed20cc1958bf62`。
- 验收命令：`python -c "from src.agents.tools.worker_tools import WORKER_TOOLS; assert len(WORKER_TOOLS) == 5"` 通过；启动 `uvicorn src.main:app` 后，`GET /health` 返回 `{"status":"ok"}`，`GET /openapi.json` 包含 `/api/v1/chat`。
- 未验证：无环境依赖验收项。当前健康接口本身不依赖中间件，已通过真实 HTTP 请求验证。
- 与文档不一致：P0-2 已提前处理 `inquiry_agent.py` 中重复的预约定义及导入错误；本任务继续清理残留注释旧实现并集中 `UserContext`。
- 审查留意：`UserContext` 现位于 `src/agents/context.py`，包含可空 `patient_id`；chat 与 knowledge 路由已注册到 FastAPI 应用。

## P0-5：测试基础设施

- Commit：`9a7130669504c65e26c6bca8367aa7e409f4582e`。
- 验收命令：`pytest -m "not integration"` 在 `tiangong` 环境通过（10 passed，4 deselected）；`ruff check src scripts test` 通过。`FakeChatModel` 三类行为测试均通过。
- 未验证：集成测试需要真实 API Key 和中间件，按任务标记为 `integration`，默认离线验收中未运行。
- 与文档不一致：`conda run` 在 Windows GBK 输出包装时因无法编码 pytest 的 Unicode 输出而报错；改用同一 `tiangong` 环境下的 `Scripts/pytest.exe` 直接运行，测试成功。首次新建 FakeChatModel 测试发现 LangChain 要求 `_generate` 接收 `run_manager`，且 `RunnableLambda` 需要同步函数参数，已修复后复验通过。
- 审查留意：旧问诊测试已删除；Supervisor 用例整体标记为集成测试；导入规范测试扫描 `src/` 下所有 Python 文件。

## P0-6：CI

- Commit：`de09c05ead371da2801405a9986aca285ee91adc`。
- 验收命令：`python -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml'))"` 通过；额外断言工作流包含 `jobs.test`。
- 未验证：GitHub 托管的 workflow 只有推送仓库后才能实际执行；本地未推送，也未伪造远端运行结果。
- 与文档不一致：无。
- 审查留意：CI 使用 Ubuntu、Python 3.13，并执行依赖安装、Ruff 和离线测试。

## P1-1：docker-compose

- Commit：`df04e827cfe6647aa03b79b6111c9725a232a0b0`。
- 验收命令：在系统临时目录创建全新 `docker/` 和隔离 Compose 项目，运行 `docker compose up -d --wait` 成功（退出码 0）；`docker compose ps` 显示 PostgreSQL、Redis、etcd、MinIO、Milvus、Neo4j 全部 healthy，Attu running。
- 未验证：无环境依赖验收项。
- 与文档不一致：没有。Attu 使用 v2.6 系列已发布的最新标签 `v2.6.5`。
- 审查留意：本机其它项目占用了 Redis、MinIO 默认端口，验收通过宿主机端口环境变量覆盖避免冲突；隔离副本中移除了固定 `container_name`，未变更仓库 Compose 文件的命名行为。

## P1-2：合并为一个初始迁移

- Commit：`b05ffec3b6cb35201b3da0b6ea3f8e888f0d402e`。
- 验收命令：`alembic upgrade head` 通过；`alembic check` 输出 `No new upgrade operations detected.`；`alembic downgrade base` 后再次 `alembic upgrade head` 通过；使用 SQLAlchemy Inspector 核对共创建 11 张业务表。
- 未验证：无环境依赖验收项；使用本轮 P1-1 创建的干净 PostgreSQL 容器。
- 与文档不一致：无。
- 审查留意：自增 BigInteger 主键序列由 PostgreSQL 自动生成；`alembic check` 已确认 ORM 和迁移定义无差异。

## P1-3：数据下载

- Commit：`fb3501e39fd77d892c13516ba9b986699a7678d4`。
- 验收命令：删除 `data/raw/medical.json` 后运行 `python scripts/download_data.py`，下载并校验 8,808 条 JSONL 记录成功；再次运行脚本显示有效数据已存在并跳过；独立计数断言通过。
- 未验证：无环境依赖验收项。
- 与文档不一致：使用 `conda run` 包装脚本时，conda 的 GBK 输出包装对脚本中文输出发生 Unicode 编码错误；改为直接调用 `tiangong` 环境 Python，并设定 UTF-8 stdout 后按要求重新删除、下载、二次跳过验证。
- 审查留意：下载先写入同目录临时文件，完整 JSONL 校验至少 8,000 条后通过原子替换更新目标文件。

## P1-4：导入脚本整改

- Commit：`f691ec7fe7b589b7420cf00c5848241a0ccdd0a3`。
- 验收命令：PostgreSQL 导入脚本连续运行两次，六类数据总数保持 `departments=54, symptoms=5998, drugs=3828, diseases=8807, disease_symptoms=54707, disease_drugs=74119`；`pytest -m integration test/test_init_postgres.py -q` 通过（1 passed）；Neo4j 导入脚本连续运行两次，七类节点及八类关系的数量相同；症状索引连续运行两次，索引为 5,998 条，第二次新增 0 条且未调用 Embedding；Ruff 通过。
- 未验证：无环境依赖验收项；本轮运行时 Docker 和 DashScope Key 均可用。
- 与文档不一致：首次症状向量化发现 DashScope 单次最多接受 20 条，原脚本 100 条请求被拒（400）；已缩小为 20 条并完成全部 5,998 条导入。该失败命令及修复后的重复运行结果均如实记录。
- 审查留意：Neo4j 默认不清库，只有 `--reset` 显式请求后打印待删除节点数并清理；实体/关系统计基于数据库实时计数。

## P1-5：演示用患者数据

- Commit：`90d3c9ed78d9a1cfbfbc8d3d17cca2264a2f8051`。
- 验收命令：`python scripts/seed_demo_data.py` 连续运行两次均成功；SQL 断言确认 `patients=203`、`session_id LIKE 'seed-%'` 的 `consultations=2000`，紧急等级为 normal=1,700、urgent=240、emergency=60。
- 未验证：无环境依赖验收项；使用本轮 PostgreSQL。
- 与文档不一致：首次执行暴露患者自增序列未跟随固定 ID 1、2、3，随后在插入演示档案后同步序列；另修正将 tuple 传给随机 shuffle 的类型错误，之后两次重跑及数量断言通过。
- 审查留意：病史疾病名在已导入 `diseases` 表中存在；全部诊断及科室均从真实表读取，脚本仅删除带演示名称前缀和 `seed-` 标记的数据。

## P1-6：一键初始化和数据校验

- Commit：`b161d6424d8e2c8f289eaf297c7d31a5f70ff4db`。
- 验收命令：隔离 Docker 环境中 `python scripts/bootstrap.py` 连续两次均退出 0；两次均打印各步骤耗时，最终检查疾病/症状表与图谱数量一致、必需关系非空、演示患者存在、感冒的症状/科室/检查存在、Milvus 向量数量相等。结果为疾病 8,807、症状 5,998、Milvus 5,998；演示患者 203、seed 问诊 2,000。`python scripts/verify_data.py --skip-embedding` 也退出 0 并明确跳过向量数量项。离线测试与 Ruff 复验通过。
- 未验证：无；五种中间件、数据导入、Embedding 和完整校验均在本机 Docker 环境实际执行。
- 与文档不一致：首次直接运行 bootstrap 发现 `scripts/` 不是可导入 Python 包；按文档要求的 `python scripts/bootstrap.py` 运行路径，改为脚本同目录导入 `verify_data` 后完整执行通过。验证时当前 `.env` 指向的 Redis/MinIO 与隔离 Compose 使用不同端口及凭据，因此只对本进程设置环境变量连接本轮临时容器，不修改 `.env`。
- 审查留意：README 已记录实际实体、关联、图谱节点和关系数量；脚本错误时会打印失败步骤并停止后续操作。

## P2-1：数据层

- Commit：`485377764537786f8cc58cd3de3c10fc51522100`。
- 验收命令：`alembic upgrade head` 完成 `0002`；`alembic check` 无差异；`python scripts/seed_demo_data.py` 成功保留 203 个患者与 2,000 个 seed 问诊；`pytest -m integration test/inquiry/test_consultation_repo.py -q` 通过（1 passed），验证患者甲病史、匿名记录创建、挂号状态和 JSONB 结果更新可读。
- 未验证：无；使用本轮 PostgreSQL 环境。
- 与文档不一致：无。
- 审查留意：数据访问方法每次自己管理异步 Session；创建及更新错误只写日志且不向问诊调用方抛出。seed 状态比例按 P2 文档更新为 booked 70%、declined 25%、emergency 5%。

## P2-2：纯逻辑

- Commit：`ac12f3886289fb5fa6f68d49e7bd67602d32038d`。
- 验收命令：`pytest test/inquiry/test_rules.py test/inquiry/test_messages.py -q` 通过（26 passed）；`ruff check src scripts test` 通过；`pytest -m "not integration"` 待提交前复验。
- 未验证：无环境依赖验收项；纯逻辑不访问外部服务。
- 与文档不一致：无。测试确认同分排序按 Python 默认字符串比较，疾病名/症状名均保持稳定排序。
- 审查留意：纯规则文件仅依赖标准库；患者固定文案、结论标记、免责声明、科室回退均集中在 `messages.py`。

## P2-3：适配器和会话存储

- Commit：`3dd9e8822e3120eb800e4a19ac1aba60ce84ff82`。
- 验收命令：`pytest test/inquiry/test_session_store.py test/inquiry/test_adapters.py test/core/test_llm.py -q` 通过；`pytest -m integration test/inquiry/test_adapters.py -q` 通过（2 passed，覆盖真实 Neo4j 查询排序、全部症状信息、精确匹配和 Milvus 症状语义匹配）；`pytest -m "not integration"` 通过（40 passed，8 deselected）；`ruff check src scripts test` 通过；`.env.example` 字段与 Settings 一一对应。
- 未验证：模拟挂号的 Redis 序号和日期规则用 fakeredis 单测，不需真实 Redis；真实 Milvus 和 Neo4j 集成项已运行。
- 与文档不一致：实际 PostgreSQL/Neo4j 医学数据不含精确症状名“发热”，含“发烧”；集成精确匹配断言改用已入库的“头痛”，发烧/发热的术语映射由 Milvus 语义向量适配器验证，不伪造精确节点。
- 审查留意：Milvus 同步查询通过 `asyncio.to_thread` 避免阻塞事件循环；依赖工厂缓存模型、适配器和编译后的图。

## P2-4：状态图

- Commit：`d1d1cb5a8cc3f49404b64f96a779b59dc279f0d2`。
- 验收命令：`pytest test/inquiry/test_graph_scenarios.py -q` 通过（20 passed）；`pytest -m "not integration"` 通过（60 passed，8 deselected）；`ruff check src scripts test` 通过；`from src.agents.tools.worker_tools import WORKER_TOOLS` 且长度为 5 通过。
- 未验证：状态图使用 FakeChatModel 和内存仓库覆盖场景；真实模型问诊端到端由 P2-6 集成验收负责。
- 与文档不一致：实际图谱中不存在精确术语“发热”，P2-3 已记录并在本地场景图使用需求指定的术语；集成图谱精确匹配使用实际存在的“头痛”，语义标准化可映射发热/发烧。其余场景按设计文档实现。
- 审查留意：兼容入口 `run_inquiry` 暂时保留供尚未完成的 P2-5 工具/路由接入；问诊核心状态阶段已收敛到五个持久化阶段。

## P2-5：服务、接口和 Supervisor 接入

- Commit：`a66b96a440de006b32af095dc2290abcdb187481`。
- 验收命令：`pytest test/api/test_chat.py -q` 通过（9 passed），覆盖活跃问诊旁路、Supervisor context、首次启动问诊模式、APP_DEBUG 字段、固定 500、非法 session/user ID、空/超长消息、SSE 元数据和 return_direct；`pytest -m "not integration"` 通过（69 passed，8 deselected）；`ruff check src scripts test` 通过；指定应用模块导入通过。
- 未验证：无本任务要求的 Docker/API 验收项；HTTP 行为由 FastAPI TestClient 和依赖替身验证。
- 与文档不一致：无。
- 审查留意：Supervisor factory 延迟到空闲模式才初始化，活跃问诊由 Redis state key 直接分流；流式 Supervisor 调用显式传 `context`，问诊结果作为单个 token 发出。

## P2-6：端到端验证和演示脚本

- Commit：`922ff301738eadf83ed8c49da36100b276e2f771`。
- 验收命令：在 P1 bootstrapped 的五种中间件上运行 `pytest -m integration test/inquiry/test_e2e.py -s -q` 成功（1 passed）；真实演示患者乙在 10 轮内进入 AWAIT_BOOKING 并同意挂号，问诊状态 END、数据库记录 booked 且科室非空。另实际运行 `python scripts/demo_inquiry.py --patient-id 2` 并把真实对话写入 README；离线套件、Ruff、CI YAML 解析和 Alembic check 待提交前最终复验。
- 未验证：DashScope Key 在本机返回 403 `Free quota exhausted`，其真实模型 e2e 未能通过；相同流程通过已配置的 DeepSeek 供应商实际验证。
- 与文档不一致：DeepSeek V4 默认 thinking 模式与 LangChain 强制结构化输出的 `tool_choice` 不兼容，实际返回 400。依据 DeepSeek 官方 API 参数，在 DeepSeek 工厂请求中禁用 thinking 后结构化输出和端到端流程通过。医学词表中确有“情绪性感冒”等可疑症状节点，README 保留真实输出并提醒数据审查，不伪称为规范医学术语。
- 审查留意：模拟预约使用虚构门诊医生；演示脚本可通过 `Ctrl+D`/输入结束退出，且可选 `--patient-id`。

## P2 完成后的复验（2026-11-28）

- DashScope 调整后，使用真实 `LLM_PROVIDER=dashscope` 再跑 `pytest -m integration test/inquiry/test_e2e.py -s -q`：通过（1 passed，约 75 秒）。真实患者乙完成症状描述、追问、结论、免责声明、预约确认和 booked 数据库写入。
- 全量 `pytest -m integration -q` 通过（9 passed，69 deselected）。本次测试的 Redis 指向隔离栈 16379，Milvus 指向隔离栈 19530；此前一次失败是误连宿主机其它 Compose 的 Redis/Milvus 端口，故已改用一致端口重跑。
- 首次合并运行暴露 SQLAlchemy AsyncEngine 连接池跨 pytest event loop 复用问题；e2e 测试清理后 dispose 全局 engine，并将 pytest async test/fixture loop scope 统一为 session 后，全量 integration 通过。
- 最终离线验收：`pytest -m "not integration"` 通过（69 passed，9 deselected）；`ruff check src scripts test` 通过。
- 仍未验证：GitHub 托管 CI 实际运行需要将提交推送到 Gitee/GitHub 配置的远端触发；本轮未推送，CI YAML 已本地解析。

## GitHub Actions CI 修复（2026-11-29）

- 触发于提交：`0c394fd8f3b59efb3fa8b7793faf45e73ee52291`；Actions 首次运行因 Ubuntu 无法安装 `pywin32==311` 失败。作业其余 Ruff/pytest 步骤因依赖安装失败而未执行。
- 根因与处理：`requirements.txt` 将 Windows-only 的 `pywin32` 和 `pywin32-ctypes` 无条件安装；现添加 `sys_platform == "win32"` 环境标记，并新增 `test/test_platform_requirements.py` 验证两个包仅在 Windows 解析。
- 验收：平台标记测试先失败后通过（1 passed）；`pip install --dry-run -e ".[dev]"` 成功；`ruff check src scripts test` 通过；`pytest -m "not integration"` 通过（70 passed，9 deselected）。
- 未验证：修复提交需推送至 GitHub 后，才能确认托管 CI 全步骤通过。
- 与文档不一致：无。

## FIX-1：拒绝优先的挂号意图

- Commit：`390c0b6`。
- 验收：`pytest test/inquiry/test_rules.py -q` 首次 12 failed / 38 passed；修复后 50 passed；`pytest -m "not integration" -q` 98 passed / 9 deselected；`ruff check src scripts test` 通过。
- 过程：一次完整套件命令因 cmd 引号解析失败（未运行测试），一次 Bash 被环境解析成 WSL、找不到 Python；改用 PowerShell 直接调用 tiangong 的 python.exe 后正常运行。LLM 失败和第二次不明确的处理原已存在，保持不变。
- 未验证：无本项外部环境验收。
- 与文档不一致：无；“帮我挂号”按验收表明确纳入同意整句。用户已有的需求文件修改不纳入提交。

## FIX-2：第四条消息先提取，模拟响应耗尽检查

- Commit：`e3070c9`。
- 红灯：场景+假模型测试 3 failed / 22 passed，T2b 错误 END；补上耗尽方法后 T2 明确剩余 1 个响应。追加耗尽检查后 T8/T11/T13/T18 暴露响应准备问题。
- 处理：T11/T18 原来用 12/10 个 AnswerParse 代替解析与口语化的交替调用，实际只需三轮解析和两轮口语化，改为准确脚本；T13 未收敛，不应预置结论，改为下一次口语化响应；T8 保留首轮响应哨兵和零调用断言，故不检查 fast 队列耗尽。没有修改任何原断言。
- 验收：`pytest test/inquiry/test_graph_scenarios.py test/test_fakes.py -q` 25 passed；`pytest -m "not integration" -q` 100 passed / 9 deselected；`ruff check src scripts test` 通过；完整 `pytest test/inquiry test/test_fakes.py -q` 87 passed（402 秒，真实 DashScope e2e 通过）。
- 环境：首次完整命令 7 failed / 80 passed，包含当时的四个耗尽失败、缺 Milvus 索引、缺演示患者及 e2e 写入失败。现有数据库 revision 为仓库不存在的 `24a6b7ecd98f`，未改写它；新建独立 `tiangong_fix_validation` 库，运行 alembic upgrade head、init_postgres.py、seed_demo_data.py，建立 5998 条症状向量后重跑通过。后续数据库验收显式使用 `DB_NAME=tiangong_fix_validation`。
- 未验证：无。与文档不一致：采用独立验证库保护现有数据库；T2 原已准备四条空症状响应，保持原数量。

## FIX-3：适配器收纳查询逻辑，删除旧模块

- Commit：`e8a3c50`。
- 红灯：新增适配器契约边界测试 2 failed，证明仍依赖平层旧查询模块；搬迁后通过。
- 验收：Git Bash 运行两条需求指定的 git ls-files/grep 检查，无输出（grep 无匹配退出 1 属于预期）；首次 grep 命中旧 pyc，清除相应退役模块缓存后无输出。`pytest -m "not integration" -q` 102 passed / 9 deselected；`pytest -m integration test/inquiry/test_adapters.py test/inquiry/test_consultation_repo.py -q` 3 passed / 2 deselected；`ruff check src scripts test` 通过。
- 未验证：无。与文档不一致：旧 save_consultation_record 已被适配器 create 完整替代，无引用，不保留重复实现；无引用的 get_pending_symptoms 一并移除。删除动作按本项明确要求执行。

## FIX-4：删除标准化死代码并集中提示词

- Commit：`11be414`。
- 红灯：六个集中提示词输入测试 6 failed；搬迁后逐字核对通过。只保留 SymptomsOutput，删除其余未使用的标准化函数、旧提示词和导入。
- 验收：`pytest -m "not integration" -q` 108 passed / 9 deselected；`ruff check src scripts test` 通过（首次导入顺序错误已修）；Git Bash 执行需求 grep 无输出（清理重建前的旧标准化 pyc）。
- 未验证：无本项额外外部验收。与文档不一致：无，保留原结构化模型模块路径，所有运行中提示词文字保持不变。

## FIX-5：演示数据状态和紧急程度独立抽样

- Commit：`664a44c`。
- 红灯：独立抽样测试 1 failed；实现纯规划函数后通过，固定种子重复规划一致。
- 验收：独立验证库连续运行两次 `python scripts/seed_demo_data.py`，均 203 患者 / 2000 seed 问诊；SQL 紧急程度 normal=1640、urgent=260、emergency=100，总数 2000，急症互为充要的反例数 0；booked/declined 都包含 normal 和 urgent。`pytest -m "not integration" -q` 109 passed / 9 deselected；`ruff check src scripts test` 通过。
- 未验证：无。与文档不一致：独立抽样按紧急状态的必需约束，在非急症集合中分别打乱两列；日期仍沿用原脚本相对当前时间，固定种子保证状态/紧急程度计划一致。

## FIX-6：挂号时补建丢失记录

- Commit：`26cbd72`。
- 红灯：新增成功/拒绝/持续创建失败三场景全部失败，均暴露 update_status(0)；修复后 3 passed。补建 pending_booking 后才更新；补建失败只记 warning，用户仍收到挂号结果。
- 验收：`pytest test/inquiry/test_booking_recovery.py -q` 3 passed；`pytest -m "not integration" -q` 112 passed / 9 deselected；`ruff check src scripts test` 通过。
- 未验证：无本项外部验收。与文档不一致：无；同时覆盖拒绝时的补建要求。

## FIX-7：GraphRAG 与 NL2SQL 使用 strong

- Commit：`ea63d18`。
- 红灯：工具依赖模型档位测试 2 failed（fast），修复后 2 passed；知识 Agent `_build_deps` 提供 GraphRAG/Cypher 生成依赖，改 strong；`create_knowledge_agent` 的普通回答/工具选择模型保持 fast；运营 Agent 及 SQL 工具依赖使用 strong。
- 验收：`pytest test/test_worker_model_tiers.py -q` 2 passed；`pytest -m "not integration" -q` 114 passed / 9 deselected；`ruff check src scripts test` 通过；Git Bash 指定 get_chat_model grep 确认各档位。
- 未验证：无本项真实模型验收要求。与文档不一致：无，按说明仅修改知识 Agent 的 GraphRAG 模型实例。

## FIX-8：同会话 Redis 并发锁

- Commit：`235a44b`。
- 红灯：锁接口/过期测试 2 failed；两个并发场景均因第二条错误进入执行而超时失败。修复后四项通过，覆盖 start=True、保持 Redis 状态、异常释放、60 秒 TTL 和过期重取、旧 token 不可删除新锁。
- 验收：`pytest test/inquiry/test_concurrency.py -q` 4 passed；`pytest -m "not integration" -q` 118 passed / 9 deselected；`ruff check src scripts test` 通过。
- 未验证：无需求规定的真实 Redis 验收。与文档不一致：使用 Redis WATCH/MULTI 事务原子比较 token 后删除（等价安全方案），避免比较与删除间的竞态；固定 EX 60。

## FIX-9：等待挂号时退出和急症更新原记录

- Commit：`658e72e`。
- 红灯：两个场景 2 failed（退出仍 pending_booking；急症创建第二条）；修复后 2 passed，记录数始终为 1，状态和紧急程度正确。
- 验收：`pytest test/inquiry/test_booking_interruptions.py -q` 2 passed；`pytest -m "not integration" -q` 120 passed / 9 deselected；`ruff check src scripts test` 通过。Protocol、PostgreSQL 及内存仓库同步增加可选 urgency_level；未改变原测试断言。
- 未验证：无本项额外外部验收要求。与文档不一致：无；等待挂号但原 ID 为空时不新建记录，符合“不新建”要求。

## FIX-10：知识路由和依赖健康检查错误脱敏

- Commit：`bffd62f`。
- 红灯：9 failed，两个知识路由的初始化/操作异常及五种依赖异常均复现；修复后 9 passed，异常原文不进入响应。
- 验收：`pytest test/api/test_error_privacy.py -q` 9 passed；`pytest -m "not integration" -q` 129 passed / 9 deselected；`ruff check src scripts test` 通过。
- 未验证：无本项外部验收。与文档不一致：无；把 _get_deps 初始化纳入同一异常处理边界，知识路由固定 500，health/deps 仅保留异常类型名。

## FIX-11：README 项目名称与架构入口

- Commit：`b89b821`。
- 红灯：一次性 Python 文档验收断言标题失败；更新后标题、无架构占位、架构链接三项通过。此为文档验证脚本，不增加永久 prose 单测。
- 验收：Python 读取 README 断言通过；`pytest -m "not integration" -q` 129 passed / 9 deselected；`ruff check src scripts test` 通过。
- 未验证：无。与文档不一致：无；仅介绍已有问诊及存储实现，不宣称未交付的报告、评估或 GIF。

## FIX-12：拆分真实状态图与最终验收

- Commit：本节和 `docs/inquiry_graph.md` 所在的 `FIX-12:` 提交，可用 `git log -1 --format=%H -- docs/inquiry_graph.md` 精确取得。自引用提交的 hash 无法预先写进同一个 commit；FIX-1～FIX-11 的实际 hash 已逐项补齐。
- 开始门禁：FIX-1～FIX-11 全部已提交，离线 129 passed。首次裸 `pytest -q --tb=short` 为 137 passed / 1 failed（783 秒），唯一失败是既有 `test_agent_store`；单独重跑仍失败。只读检查确认固定用户 2244 在原长期记忆集合累计 31 条记录（13 条含新冠、16 条含樱桃），重复过敏史挤占 Top-5，未删除或修改这些历史数据。新建专用真实 Milvus 记忆集合后完整套件 138 passed（727 秒），此时才开始 FIX-12。
- 环境隔离执行：`DB_NAME=tiangong_fix_validation`；通过临时脚本 `python -u %TEMP%/tiangong_isolated_suite.py` 调用 `pytest.main(["-q", "--tb=short"])`，执行前只将 `src.infra.milvus_store.COLLECTION_NAME` 指向 `fixes_memory_<uuid>`，finally 删除自己创建的集合。所有测试与断言照常执行，模型和五种中间件均为真实依赖。没有改长期记忆业务实现，未扩展到 P4。
- 红灯：新增三项节点执行/分支测试均失败，实际只有 process_turn；拆分后保留所有既有断言通过。首次分节点测试发现空更新在 LangGraph stream 中表现为 None，节点改为显式返回 phase 部分更新后通过，没有改测试断言。
- 实现：12 个独立异步节点、四个独立 route 函数；节点入口统一日志，节点仅返回所需字段和新增消息，不原地修改输入。临时路由字段仅在内部图状态中存在，返回 InquiryState 时丢弃。生产 deps.py 的缓存编译方式及 run_inquiry_turn 签名保持不变。拆分前先编译目标拓扑生成 Mermaid，完成后以实际图重新生成并逐字核对；README 链接已添加。
- 验收：`pytest -m "not integration" -q` 132 passed / 9 deselected；重构后完整隔离套件 141 passed（776 秒，包含 9 个 integration）。`python -c "from src.agents.inquiry.graph import build_inquiry_graph"` 通过；Mermaid 与实际编译图一致；`ruff check src scripts test` 通过；逐项 git/grep 旧模块和死代码验收无输出。额外运行消息无重复、输入状态不变、内部路由字段不持久化检查通过。
- 独立审查：只读审查确认锁 token 比较、挂号补建、等待挂号更新原记录和图节点实现；发现 FIX-10 的 Milvus Depends 初始化异常发生在 health_deps 的 try 之前。追加正确的失败替身后复现 HTTP 500；把初始化移入 try 后 10 个错误脱敏测试通过，最终离线 133 passed / 9 deselected。最初替身误带可变参数导致 422，已修正为无参数依赖并重新确认真实红灯 500。未修改任何已有断言；本提交包含此最终审查补漏及两处 EOF 空行清理。
- 额外真实验证：Redis 锁互斥、过期重取、旧 token 不删除新锁通过；PostgreSQL update_status 同时更新 status/urgency_level 后读回通过，均清理自己创建的验证数据；`alembic check` 无新迁移操作。
- 原断言保护：对修复前 `5826e4d` 的全部测试 AST 核对，216 条原有 assert 均原样保留；T1～T18 和 T2b 全绿。对 FIX-12 开始前的 `b89b821` 同样核查，已有 assert 不变；只新增测试或调整依赖替身。
- 未验证：无要求中的验收遗漏。原数据库版本不匹配及原长期记忆污染未在原数据上修复，属于保护现有数据的环境差异，验收使用独立数据库/集合。完整套件存在 5 条上游 Pydantic context 序列化 warning，未改上下文/长期记忆业务来消除警告。
- 与文档不一致：上述环境隔离、最终审查在 FIX-12 提交内补齐 FIX-10 初始化边界；其余按清单执行，不涉及鉴权、patient_id 校验、知识库重构或需求文件改动。

## VERIFY-1：真实模糊描述被错误当作具体未知症状

- 本次补验证对话 B 首次失败：真实 DashScope 将“不舒服”提取成“不适”，流程直接 no_match / END，round=0，无法输入后续三条。
- 先新增 `test/inquiry/test_vague_symptoms.py`，`pytest test/inquiry/test_vague_symptoms.py -q` 实际 5 failed（期望 CLARIFY，实际 END）；在症状提取后仅过滤“不适、不舒服、身体不适、全身不适、难受”五个泛化词，其余具体但未知症状仍走原无匹配路径，不修改提示词或既有断言。
- 修复后 5 passed；`pytest -m "not integration" -q` 138 passed / 9 deselected；`ruff check src scripts test` All checks passed。
- 真实重跑 `scripts/demo_inquiry.py --patient-id 2`（自动输入原脚本，真实模型/存储）：CLARIFY round=1 → CLARIFY round=2 → CLARIFY round=3 → SYMPTOM_CONFIRM round=4；确认“发烧、头痛”，没有记录写入或提前结束。完整输出在末尾补验证第 6 步保留。
- Commit：本节所在 `VERIFY-1:` 提交。环境：独立数据库 tiangong_v2，所有端口和凭据只通过进程环境变量传入，未修改 .env。

## 补验证（2026-11-29）

本轮范围仅为真实环境补验证；唯一代码修复是对话 B 实际暴露的泛化症状边界，已先复现、后修复，单独提交 `d1ecbe01c1524738daee742b5a118a7e0f463da0`（VERIFY-1）。本记录及输出附件所在的最终提交以 `VERIFY:` 开头，可用 `git log -1 --format=%H -- docs/verification/2026-11-29` 精确定位。

原目录 `D:/Desktop/项目/tiangong-agent` 有用户维护的需求文档改动；没有提交、覆盖或暂存这些内容。为满足步骤 0 的干净工作区要求，从 HEAD `48aae3f` 建立干净 worktree `C:/Users/14343/.codex/worktrees/verify-tiangong/tiangong-agent`，分支 `codex/verify-tiangong-20261129`。所有下述命令均在该目录执行，Python 来自 `D:/App/miniconda3/envs/tiangong/python.exe`。

`V` 是临时命令包装：显式读取原 `.env` 到 Settings，再仅向子进程环境传递配置，覆盖 `DB_NAME=tiangong_v2`，等价于逐条设置进程环境变量后运行 Python；没有把 `.env` 复制到 worktree，更没有修改它。具体包装及非交互驱动说明见 [environment-runner.md](verification/2026-11-29/environment-runner.md)。以下结论仅针对实际执行范围；环境失败保留原结果。

### 0. 前置检查 — 通过

实际命令：

```powershell
git status --porcelain
git switch -c codex/verify-tiangong-20261129
D:/App/miniconda3/envs/tiangong/python.exe -m ruff check src scripts test
D:/App/miniconda3/envs/tiangong/python.exe -m pytest -m 'not integration' -q
```

输出节选（执行先后顺序）：

```text
[git status --porcelain 无输出，工作区干净]
Switched to a new branch 'codex/verify-tiangong-20261129'
All checks passed!
133 passed, 9 deselected in 7.28s
```

代码修复后又运行同一组离线命令，结果 `138 passed, 9 deselected in 6.53s`，Ruff `All checks passed!`。

### 1. 新数据库 — 通过

```powershell
docker exec tiangong-postgres psql -U medical -d postgres -tAc "SELECT datname FROM pg_database WHERE datname='tiangong_v2'"
docker exec tiangong-postgres psql -U medical -d postgres -c 'CREATE DATABASE tiangong_v2'
```

输出：存在检查无行，创建命令返回 `CREATE DATABASE`。全部需要数据库的后续命令显式使用 `DB_NAME=tiangong_v2`，没有在 medical_db 上执行迁移、seed 或清理。

### 2. 迁移往返 — 通过

实际命令：`V -m alembic upgrade head` → `V -m alembic check` → `V -m alembic downgrade base` → `V -m alembic upgrade head`；各命令退出 0。

```text
Running upgrade  -> 0001, initial
Running upgrade 0001 -> 0002, consultation status
No new upgrade operations detected.
Running downgrade 0002 -> 0001, consultation status
Running downgrade 0001 -> , initial
Running upgrade  -> 0001, initial
Running upgrade 0001 -> 0002, consultation status
```

运行 `docker exec tiangong-postgres psql -U medical -d tiangong_v2 -c "SELECT column_name,data_type,is_nullable FROM information_schema.columns WHERE table_name='consultations' AND column_name IN ('status','inquiry_result','appointment_info','patient_id') ORDER BY column_name"`：

```text
appointment_info | jsonb             | YES
inquiry_result   | jsonb             | YES
patient_id       | bigint            | YES
status           | character varying | NO
(4 rows)
```

对旧 medical_db 仅执行只读 `SELECT version_num FROM alembic_version`，开始及结束都返回 `24a6b7ecd98f`，未更改旧库。

### 3. 一键初始化与比例 — 通过（复用已有完整症状索引）

依次实际运行：`V scripts/bootstrap.py` → 数量快照 → `V scripts/bootstrap.py` → 数量快照 → `V scripts/verify_data.py`。两次 bootstrap 和 verify_data 都退出 0，未使用 --skip-embedding。

完整输出：[第一次 bootstrap](verification/2026-11-29/bootstrap-1.log)、[第二次 bootstrap](verification/2026-11-29/bootstrap-2.log)、[第一次数量](verification/2026-11-29/counts-1.log)、[第二次数量](verification/2026-11-29/counts-2.log)。数量快照用真实 SQL 表计数、Neo4j label/type 计数和 Milvus get_collection_stats，JSON 比较结果 `两次数量快照完全一致：True`。没有清除共享图谱或已有索引。

| 步骤 | 第一次耗时 | 第二次耗时 |
|---|---:|---:|
| 检查五个中间件 | 0.34s | 0.34s |
| 数据库迁移 | 2.47s | 2.16s |
| 下载医学数据 | 5.43s | 0.52s |
| 导入 PostgreSQL | 122.61s | 38.91s |
| 导入 Neo4j | 66.87s | 48.68s |
| 建立症状向量索引 | 6.05s | 6.66s |
| 生成演示数据 | 1.35s | 1.41s |
| 校验数据 | 0.35s | 0.33s |

实际向量步骤输出（两次相同）：

```text
[INFO] collection 'symptom_index' 已存在，跳过创建。
[INFO] 从 Neo4j 获取到 5998 个症状节点。
[INFO] 已存在 5998 个症状，待新增 0 个。
Symptom | 5998
初始化完成
```

因此本项证明两次 bootstrap 的索引复用、完整数量和真实查询可用；没有删除索引来强行验证从空建立，也没有假称这两次执行了 5,998 条新 Embedding 请求。第 4 步 Milvus 真实语义查询测试另有实际 Embedding 调用。

两次之后各业务表/节点/关系/向量数量（完全一致）：

| PostgreSQL 表 | 第一次 | 第二次 |
|---|---:|---:|
| alembic_version | 1 | 1 |
| consultations | 2000 | 2000 |
| departments | 54 | 54 |
| disease_drugs | 74119 | 74119 |
| disease_symptoms | 54707 | 54707 |
| diseases | 8807 | 8807 |
| drug_details | 0 | 0 |
| drugs | 3828 | 3828 |
| knowledge_feedback | 0 | 0 |
| knowledge_notifications | 0 | 0 |
| patients | 203 | 203 |
| symptoms | 5998 | 5998 |

| Neo4j 节点 | 第一次 | 第二次 |
|---|---:|---:|
| Check | 3353 | 3353 |
| Department | 54 | 54 |
| Disease | 8807 | 8807 |
| Drug | 3828 | 3828 |
| Food | 4746 | 4746 |
| Symptom | 5998 | 5998 |

| Neo4j 关系 | 第一次 | 第二次 |
|---|---:|---:|
| ACOMPANY_WITH | 12024 | 12024 |
| BELONGS_TO | 16781 | 16781 |
| COMMON_DRUG | 14647 | 14647 |
| DO_EAT | 40221 | 40221 |
| HAS_SYMPTOM | 54710 | 54710 |
| NEED_CHECK | 39418 | 39418 |
| NO_EAT | 22239 | 22239 |
| RECOMMEND_DRUG | 59465 | 59465 |

| Milvus 向量 | 第一次 | 第二次 |
|---|---:|---:|
| symptom_index | 5998 | 5998 |

独立 `V scripts/verify_data.py` 实际输出：

```text
通过 | PostgreSQL 与 Neo4j 疾病数一致且均大于 8000 | PostgreSQL=8807, Neo4j=8807
通过 | PostgreSQL 与 Neo4j 症状数一致 | PostgreSQL=5998, Neo4j=5998
通过 | 四类必需关系均大于 0 | {'HAS_SYMPTOM': 54710, 'BELONGS_TO': 16781, 'NEED_CHECK': 39418, 'ACOMPANY_WITH': 12024}
通过 | 演示患者 1、2、3 均存在 | [1, 2, 3]
通过 | 常见疾病的症状、科室、检查均有结果 | 疾病=感冒
通过 | Redis 可连接
通过 | MinIO 可连接
通过 | Milvus 症状索引数量与症状表一致 | Milvus=5998, PostgreSQL=5998
```

SQL 命令：`docker exec tiangong-postgres psql -U medical -d tiangong_v2 -c "SELECT count(*) AS patients FROM patients; SELECT status,urgency_level,count(*) FROM consultations WHERE session_id LIKE 'seed-%' GROUP BY status,urgency_level ORDER BY status,urgency_level; SELECT count(*) AS seed_total,count(*) FILTER (WHERE (status='emergency') <> (urgency_level='emergency')) AS emergency_mismatch FROM consultations WHERE session_id LIKE 'seed-%'"`。

```text
patients = 203
booked    | normal    | 1206
booked    | urgent    | 194
declined  | normal    | 434
declined  | urgent    | 66
emergency | emergency | 100
seed_total = 2000
emergency_mismatch = 0
```

由实际分组结果：normal=1206+434=1640，urgent=194+66=260，emergency=100；急症状态互为充要，declined 中 urgency 并非全 urgent。

### 4. 集成测试 — 失败（8 passed / 1 failed，失败如实保留）

实际命令：`V -m pytest -m integration -q -rA --junitxml=<临时目录>/integration.xml`，不隔离或替换原长期记忆集合、不改任何测试，退出 1。

```text
1 failed, 8 passed, 133 deselected, 5 warnings in 814.48s (0:13:34)
FAILED test/test_supervisor_agent.py::test_agent_store
```

完整输出及逐项机器结果：[integration.log](verification/2026-11-29/integration.log)、[integration.xml](verification/2026-11-29/integration.xml)。

| 用例 | 结论 | 实测耗时 |
|---|---|---:|
| `test.inquiry.test_adapters::test_neo4j_graph_repo_returns_jaccard_ranked_candidates` | 通过 | 0.051s |
| `test.inquiry.test_adapters::test_milvus_symptom_index_maps_fever_to_standard_term` | 通过 | 1.082s |
| `test.inquiry.test_consultation_repo::test_consultation_repo_loads_patient_and_updates_anonymous_record` | 通过 | 0.196s |
| `test.inquiry.test_e2e::test_real_inquiry_books_for_demo_patient_two` | 通过 | 400.571s |
| `test.test_init_postgres::test_postgres_import_is_idempotent` | 通过 | 70.255s |
| `test.test_supervisor_agent::test_supervisor_agent` | 通过 | 18.788s |
| `test.test_supervisor_agent::test_agent_memory` | 通过 | 146.732s |
| `test.test_supervisor_agent::test_agent_summarization_middleware` | 通过 | 129.637s |
| `test.test_supervisor_agent::test_agent_store` | 失败 | 38.628s |

失败输出节选：

```text
AssertionError: 长期记忆应能跨会话检索到新冠病史
实际回复：根据我的记录，您的历史信息如下：
- **过敏史**：您对**樱桃**过敏。
目前暂未记录到其他病史信息。
```

失败分析：真实模型已执行病史/过敏史写入，但固定测试用户 `2244` 的共享长期记忆积累重复记录，向量 Top-5 被过敏史占满；只读真实查询见 [memory-diagnosis.log](verification/2026-11-29/memory-diagnosis.log)：

```text
共享测试用户2244历史条数：33 新冠：14 樱桃：17
Top 1 score 0.556137204170227 content 用户张三对樱桃过敏
Top 2 score 0.5507311820983887 content 用户张三对樱桃过敏
Top 3 score 0.5441374778747559 content 张三对樱桃过敏
Top 4 score 0.5432012677192688 content 张三对樱桃过敏
Top 5 score 0.5413327217102051 content 张三对樱桃过敏
```

结论是本轮现有共享数据下确实失败；没有改模型/测试绕过，没有清理历史记忆，没有改长期记忆业务逻辑。5 条警告为已有 Pydantic context 序列化 warning，非本轮功能改动。

### 5. 独立真实模型 e2e — 通过（DashScope）

命令：`V -m pytest -m integration test/inquiry/test_e2e.py -s -q`，退出 0。[完整真实对话和测试输出](verification/2026-11-29/e2e.log)。

```text
LLM_PROVIDER=dashscope
[真实问诊完成，进入 AWAIT_BOOKING，患者回复“需要”]
预约号：APT5B604A38
就诊科室：内科
挂号费：30 元
（演示系统，模拟挂号）
1 passed in 348.64s (0:05:48)
```

该测试实际断言 booked 数据库记录及非空科室，并清理自身 e2e 记录。未遇到 403，因此没有切换 DeepSeek。此命令在 VERIFY-1 修复前运行；修复后真实 B 和完整 HTTP 问诊链路另已验证，未把旧运行伪称为修复后 e2e。

### 6. 两个已修 bug 的真实回归 — A 通过；B 首次失败、修复后通过

命令：`V <临时目录>/demo_driver.py A`、`V <临时目录>/demo_driver.py B`。驱动非交互运行原 `scripts/demo_inquiry.py --patient-id 2`，只提供输入并观察真实结果。完整原始输出：[A 第一次](verification/2026-11-29/dialogue-A-1.log)、[B 首次失败](verification/2026-11-29/dialogue-B.log)、[B 修复后](verification/2026-11-29/dialogue-B-fixed.log)。以下原样贴出所有患者输入与系统完整回复（去掉重复 SQL/节点日志，原始日志在上述链接）。

对话 A，第一次就走到挂号，无需重试；输入“不要挂号”后没有预约号，记录 `[4004, "declined", "normal", null]`：

```text
患者：我头疼发烧两天了，还流鼻涕、嗓子疼、咳嗽
系统：我再问您几个症状，您看有没有：
① 发烧并发冷
② 嗓子干、发烫
③ 搏动性头痛
有的话告诉我哪些有，没有的不用说。
[phase=SYMPTOM_CONFIRM round=1]

患者：您刚才问的这些症状都有
系统：我再问您几个症状，您看有没有：
① 情绪性感冒
② 浑身忽冷忽热
③ 恶寒
有的话告诉我哪些有，没有的不用说。
[phase=SYMPTOM_CONFIRM round=2]

患者：您刚才问的这些症状都有
系统：我再问您几个症状，您看有没有：
① 背心冷
② 鼻痒
③ 咽喉部充血
有的话告诉我哪些有，没有的不用说。
[phase=SYMPTOM_CONFIRM round=3]

患者：您刚才问的这些症状都有
系统：我再问您几个症状，您看有没有：
① 失音
② 畏寒
③ 喉部有痰
有的话告诉我哪些有，没有的不用说。
[phase=SYMPTOM_CONFIRM round=4]

患者：您刚才问的这些症状都有
系统：我再问您几个症状，您看有没有：
① 外寒内热
② 小儿发烧后身上起红点
③ 扁桃体发炎
有的话告诉我哪些有，没有的不用说。
[phase=SYMPTOM_CONFIRM round=5]

患者：您刚才问的这些症状都有
系统：我再问您几个症状，您看有没有：
① 风寒咳嗽
② 感染性发热
③ 低热
有的话告诉我哪些有，没有的不用说。
[phase=SYMPTOM_CONFIRM round=6]

患者：您刚才问的这些症状都有
系统：我再问您几个症状，您看有没有：
① 呼吸困难
② 无力
③ 肌肉疼
有的话告诉我哪些有，没有的不用说。
[phase=SYMPTOM_CONFIRM round=7]

患者：您刚才问的这些症状都有
系统：我再问您几个症状，您看有没有：
① 小儿鼻塞
② 没力气
③ 发热伴咳嗽、咯...
有的话告诉我哪些有，没有的不用说。
[phase=SYMPTOM_CONFIRM round=8]

患者：您刚才问的这些症状都有
系统：我再问您几个症状，您看有没有：
① 咳铁锈色痰
② 胸痛
③ 咯血伴呛咳
有的话告诉我哪些有，没有的不用说。
[phase=SYMPTOM_CONFIRM round=9]

患者：您刚才问的这些症状都有
系统：我再问您几个症状，您看有没有：
① 老打喷嚏
② 恶病质面容
③ 消瘦
有的话告诉我哪些有，没有的不用说。
[phase=SYMPTOM_CONFIRM round=10]

患者：您刚才问的这些症状都有
系统：根据您描述的症状（发烧、流鼻涕、咳嗽、头痛、喉咙痛、发热伴寒战、咽喉干燥及灼热感、搏动性头痛、情绪性感冒、浑身忽冷忽热、恶寒、背心冷、鼻痒、咽喉部充血、失音、畏寒、喉部有痰、外寒内热、小儿发烧后身上起红点、扁桃体发炎、风寒咳嗽、感染性发热、低热、呼吸困难、无力、肌肉酸痛、小儿鼻塞、乏力、发热伴咳嗽、咯...、咳铁锈色痰、胸痛、咯血伴呛咳、打喷嚏、恶病质面容、消瘦），初步分析如下：

· 可能相关的疾病：下呼吸道感染（可能性：较低）
· 需要一并排除：风寒感冒、急性喉炎、风寒、感冒
· 建议就诊科室：呼吸内科
· 可能需要的检查：胸部平片、血常规、肺和胸膜叩诊、肺和胸膜听诊
· 信息有限，建议就诊后进一步确认

简要说明：患者出现咳嗽、咳铁锈色痰、咯血、呼吸困难及胸痛等典型呼吸道症状，并伴有发热、寒战、乏力等全身感染表现。这些症状提示可能存在下呼吸道感染等呼吸系统病变。呼吸内科专门诊治气管、支气管及肺部等疾病，建议前往该科室进行专业评估与检查，以明确病因。

以上内容由 AI 根据您描述的症状生成，仅供分诊参考，不能作为诊断依据，请以医生面诊结果为准。如果症状加重，请立即就医。

需要我现在帮您预约呼吸内科吗？请回复“需要”或“不用”。
[phase=AWAIT_BOOKING round=10]

患者：不要挂号
系统：好的，您可以随时回来预约。如果症状加重，请及时就医。
[phase=END round=10]

数据库原始读取结果：[[4004, "declined", "normal", null]]
```

对话 B 首次失败：

```text
患者：不舒服
系统：根据您描述的症状，我暂时无法在知识库中找到匹配的疾病。

这可能是因为症状较为罕见，或者需要更多信息。
建议您直接前往医院就诊，由医生进行面诊判断。
[phase=END round=0]

数据库原始读取结果：[[4005, "no_match", "normal", null]]
```

真实输出把“不舒服”提取为泛化的“不适”，当作未匹配的具体症状，首轮 no_match / END，导致后续消息未能继续。按“发现代码缺陷先测试再修复”执行 VERIFY-1：新增五个复现用例实际 `5 failed`，只过滤五个泛化词，修后 `5 passed`；全部离线 `138 passed, 9 deselected`，Ruff 通过，独立提交 `d1ecbe0`。未修改原断言、未重构。

修复后新会话对话 B 完整输出：

```text
患者：不舒服
系统：请您再描述一下具体不舒服的部位、感觉和持续时间。
[phase=CLARIFY round=1]

患者：不舒服
系统：请您再描述一下具体不舒服的部位、感觉和持续时间。
[phase=CLARIFY round=2]

患者：不舒服
系统：请您再描述一下具体不舒服的部位、感觉和持续时间。
[phase=CLARIFY round=3]

患者：哦对了我头疼发烧
系统：我再问您几个症状，您看有没有：
① 发热伴淋巴结肿...
② 咯血
③ 流鼻涕
有的话告诉我哪些有，没有的不用说。
[phase=SYMPTOM_CONFIRM round=4]

数据库原始读取结果：[]
```

### 7. HTTP 冒烟 — 全部通过，已停服务

命令：`V <临时目录>/http_smoke.py`。正常进程运行真实 uvicorn，监听 `127.0.0.1:18080`；请求使用真实 httpx。为确认“未经过 Supervisor”，只加调用日志并继续调用原 `_invoke_supervisor`。故障进程监听 18081，仅对这个子进程设置 `REDIS_PORT=1`，不改 .env/容器。所有请求和观察结果见 [http-smoke.log](verification/2026-11-29/http-smoke.log)、[完整 JSON 响应](verification/2026-11-29/http-results.json)。

| 请求/检查 | 输出关键部分 | 结论 |
|---|---|---|
| GET /health | HTTP 200，`{"status":"ok"}` | 通过 |
| GET /health/deps | HTTP 200，status=ok，postgres/redis/minio/milvus/neo4j 全部 ok=true | 通过 |
| POST /api/v1/chat 首条“我头疼发烧两天了” | HTTP 200，mode=inquiry，phase=SYMPTOM_CONFIRM，round=1 | 通过 |
| 同一会话第二条 | HTTP 200，mode=inquiry，round=2；Supervisor 观测计数 before=1、after=1 | 通过，直接继续问诊 |
| POST /api/v1/chat/stream | 按顺序 token、done；done.mode=inquiry，done.inquiry 为对象 | 通过 |
| session_id=a:b | HTTP 422，string_pattern_mismatch | 通过 |
| 独立故障服务 Redis 无法连接 | HTTP 500，`{"detail":"服务暂时不可用，请稍后再试"}`，无堆栈/SQL/内部路径 | 通过 |

真实 SSE 完整响应：

```json
[
  {
    "type": "token",
    "content": "我再问您几个症状，您看有没有：\n① 嗓子干、发烫\n② 嗓子疼\n③ 情绪性感冒\n有的话告诉我哪些有，没有的不用说。"
  },
  {
    "type": "done",
    "session_id": "verify-http-f14ffdac09b0",
    "mode": "inquiry",
    "inquiry": {
      "phase": "SYMPTOM_CONFIRM",
      "round": 3,
      "max_rounds": 10,
      "confirmed_symptoms": [
        "发烧",
        "头痛",
        "发热伴淋巴结肿...",
        "咯血",
        "流鼻涕",
        "啰音",
        "纵隔淋巴结增生",
        "发热伴寒战"
      ],
      "finished": false,
      "debug": {
        "candidates": [
          {
            "name": "中叶综合征",
            "confidence": 0.375,
            "department": "呼吸内科"
          },
          {
            "name": "急性淋巴管炎",
            "confidence": 0.375,
            "department": "风湿免疫科"
          },
          {
            "name": "感冒",
            "confidence": 0.3077,
            "department": "呼吸内科"
          },
          {
            "name": "消散延迟性肺炎",
            "confidence": 0.25,
            "department": "呼吸内科"
          },
          {
            "name": "支气管肺隔离症",
            "confidence": 0.2222,
            "department": "心胸外科"
          }
        ]
      }
    }
  }
]
```

输出：`已停止本次 uvicorn 进程 38088`、`已停止本次 uvicorn 进程 47324`；随后检查 18080/18081 无监听。只终止本轮创建的进程，没有停止其他服务。

### 8. Linux/Python 3.13 CI 模拟 — 通过

Git Bash 执行用户指定命令（没有挂载宿主机 .env/数据）：

```bash
git archive HEAD | docker run -i --rm python:3.13 bash -c "mkdir /w && tar -x -C /w && cd /w && pip install -e '.[dev]' && ruff check src scripts test && pytest -m 'not integration'"
```

归档 HEAD 为 `d1ecbe01c1524738daee742b5a118a7e0f463da0`，即包含本轮独立缺陷修复的已提交代码。临时容器 python:3.13（ID 前缀 98d4bed9cc4b）从干净镜像安装，最终命令退出 0；没有在容器中使用工作区未提交文件。

真实输出节选（[完整安装及测试输出](verification/2026-11-29/linux-ci.log)）：

```text
Successfully installed ... tiangong-agent-0.1.0 ...
All checks passed!
platform linux -- Python 3.13.18, pytest-9.0.2, pluggy-1.6.0
collected 147 items / 9 deselected / 138 selected
138 passed, 9 deselected in 2.95s
```

无 Linux 包安装失败，因此无额外依赖修复。此项是本地 Linux CI 等价模拟，并非宣称最新代码已在 GitHub 托管 runner 执行；严格遵守本轮“不 git push”。

### 保护项及最终状态

- 原 `.env` 开始和结束 SHA-256 都是 `224F9D88F82C668A526C4BF0259C0A09F8592AFB07A0E27B8672A9A8B5CF735D`，未修改或复制进工作树。
- medical_db 版本保持 `24a6b7ecd98f`，仅只读核对；所有新写入均在 tiangong_v2 或本轮明确执行的真实共享图谱/向量/Redis 验收中。
- 比较现有 tiangong 和 cg-* 容器的 ID、StartedAt，全部未变；未执行 compose down、删除数据目录、重建/删除现有容器、停止/重启 cg-*。
- 用户原需求文档修改保留原样，本轮未改 docs/requirements/；没有 git push，没有历史改写。
- 记录了实际医学数据中“情绪性感冒”等可疑节点和低置信度输出，不借补验证修改医学知识库。对话是虚构演示，不作医学质量评估结论。

### 仍未验证的项及原因

| 项目 | 状态/原因 |
|---|---|
| 所有集成测试在原共享长期记忆数据下全绿 | **未通过**，已实际执行：test_agent_store 失败，33 条重复历史令 Top-5 只返回过敏史；本轮不清理或绕过环境数据。 |
| 最新提交的 GitHub 托管 CI | **仍未验证**，用户明确禁止 git push；本地干净 Linux/Python 3.13 CI 模拟已通过。 |
| 从空的症状索引重新全量 Embedding | **未重复验证该破坏性前置场景**：现有 symptom_index 完整，按要求两次 bootstrap 正常复用 5998 条，真实向量查询和 Embedding 调用通过；未删除已有索引来强制重建。 |

步骤 0～3、5、7、8 均通过；步骤 4 如实失败一项；步骤 6 的实际缺陷已测试、修复并真实复验通过。以上没有将失败记为“未运行”，也没有把旧结果当作本轮结果。

## VERIFY-2：长期记忆重复历史与复合召回修复（2026-11-29）

- 对应提交为 `VERIFY-2: 修复长期记忆重复写入与病史过敏史复合召回`，完整 hash 可用 `git log -1 --format=%H --grep="^VERIFY-2:"` 获取（本节随该提交保存，避免自引用 hash）。
- 根因：同一复合查询的 Top-5 被重复过敏记录占据；秒级时间戳键同时存在重复写入膨胀和同秒不同事实覆盖。向量化整个 value 还把 timestamp 纳入排序。
- 实现：用户命名空间内以 NFKC/空白规范化正文的 SHA-256 作稳定键，Milvus 原生 upsert，避免先删后插的空窗；只对正文向量化，元数据仍完整保存。病史与过敏史的明确复合查询分两路召回（每路候选 20 条），交替选取并按规范化正文去重，最终最多 5 条。单主题继续使用原始查询。去掉业务工具打印健康正文，补充未检索到记录时的回答边界。
- 兼容范围：旧键和旧向量继续可读，未做历史清洗或重建。相同含义的不同措辞仍可能保留多条，不做医学语义合并或冲突自动裁决；分路召回仍是向量相关性检索，没有类别标签过滤或完整召回保证。本次只覆盖明确提及病史/疾病与过敏的复合意图，其他主题仍按原查询检索。
- 测试隔离：真实跨会话用随机用户，两个会话共享用户，断言同时包含新冠与樱桃过敏；fixture 在 finally 中只删除本次随机用户的记忆和两个会话。保留工具调用轨迹，便于区分写入、检索与生成问题。
- 先运行 `python -m pytest test/test_memory_tools.py test/test_memory_embedding.py -q`，原代码 **4 failed**，分别暴露复合漏召回、时间键覆盖/重复、不同事实覆盖和 timestamp 参与 embedding。修复后同命令加 `-p no:cacheprovider` **4 passed**。
- 实际运行 `python -m ruff check src scripts test` → **All checks passed**；`python -m pytest -m "not integration" -p no:cacheprovider -q` → **142 passed, 9 deselected**。均使用 tiangong 环境 Python。关闭 pytest cache 是因为旧缓存目录写权限警告，不影响断言。
- 真实验收通过现有临时 `run.py` 环境包装器执行，DB_NAME=tiangong_v2，未修改 .env。首次在沙箱内读取包装器遇到 Permission denied，随后通过授权的提升执行。首次真实 `test_agent_store` **失败**，回答未检索到记录，见 [首次失败日志](verification/2026-11-29/memory-fix-integration.log)。加入测试侧工具轨迹后，原样复验 **1 passed**，两次 save_memory 与 search_memory 均有证据，见 [带轨迹日志](verification/2026-11-29/memory-fix-integration-trace.log)。首次失败没有工具轨迹，其具体成因尚未确认。
- 为检查刚写入的可见性，独立随机命名空间执行三次真实写入/立即检索，并与 Strong 查询比较，三次均为 1/1，最后删除各次自己的 probe 记录，见 [探针日志](verification/2026-11-29/memory-consistency-probe.log)。没有据此断言首次失败已定位或杜绝偶发性。
- 对原失败用户 2244 执行只读复合检索，结果同时包含新冠和樱桃过敏，检索前后全部 key/value 相等，记录数保持 33，见 [旧数据复验](verification/2026-11-29/memory-fix-legacy.log)。
- 随后对三个不同随机用户连续执行 `run.py -m pytest test/test_supervisor_agent.py::test_agent_store -q -s -p no:cacheprovider`，每轮 **1 passed**，耗时 47.76s、45.64s、50.32s，见 [第 1 轮](verification/2026-11-29/memory-fix-repeat-1.log)、[第 2 轮](verification/2026-11-29/memory-fix-repeat-2.log)、[第 3 轮](verification/2026-11-29/memory-fix-repeat-3.log)。仍有 UserContext 的 PydanticSerializationUnexpectedValue 警告，未在本次记忆修复中扩展处理。四次带轨迹的成功复验不消除首次无轨迹失败的未确认成因。
- 与需求的关系：P2 文档将长期记忆完整建设安排在 P4，本轮按用户明确授权修复现有工具的缺陷，不扩展问诊图直接读取记忆，不修改 docs/requirements/。本轮未重新执行其他 8 项真实集成测试，也未执行 GitHub 托管 CI 或空症状索引重建。

## VERIFY-3：补查首次空回复（2026-11-29）

- 对应提交为 `VERIFY-3: 记录首次空回复的逐层追踪结果`，hash 可通过 `git log -1 --format=%H --grep="^VERIFY-3:"` 获取。
- 用户追问 VERIFY-2 的未确认失败与不同措辞去重限制。本轮继续系统化排查，未在根因未确认时更改业务代码或宣称首次失败已修复。
- 实际通过 tiangong Python 和原临时 run.py 配置包装器执行逐层追踪探针，最多六次随机用户，每次三轮原始输入与 test_agent_store 一致。每轮记录当前输入之后的真实 tool_calls、ToolMessage、最终回答，以及 Milvus 强一致查询的 key/value_json。脚本命令保留于本次工具调用记录，输出见 [完整追踪](verification/2026-11-29/memory-followup-probe.log)。
- 结果：**六轮均通过**。每轮第一条输入后可见包含新冠病史的 save_memory 及数据库记录，第二条输入后可见樱桃过敏的 save_memory 及数据库记录，换会话后存在 search_memory 调用，工具结果和最终回答均包含两类信息。所有随机用户记忆和两个会话均在 finally 中清理，没有操作旧用户 2244。
- 首次失败仍无法回溯归因，因为当时只保存了最终文字回复，未保存实际工具轨迹，测试 fixture 后续已清理当时的随机用户及会话。模型可能省略工具调用、生成时遗漏结果、或数据库可见性问题均不能仅凭那份记录确认。本轮六次成功也不能证明首次故障消失。验收应理解为“复合召回缺陷已有回归及真实验证，曾出现一次未归因的端到端失败”，不能理解为长期记忆链路稳定性已完全验证。
- 不同措辞仍可能重复属于已知实现边界：SHA-256 依据规范化文字，不依据医学事实标识。分路召回已解决该批旧数据中跨类别挤占，但每个类别内部不同措辞仍可能占据多个结果。当前没有结构化事实抽取、语义等价判断、版本/否定冲突管理，本轮未以相似度阈值自动合并医疗事实。

## VERIFY-4：GitHub 托管 CI 实际运行（2026-11-29）

- 对应提交为 `VERIFY-4: 记录 GitHub 托管 CI 验收通过`，hash 可通过 `git log -1 --format=%H --grep="^VERIFY-4:"` 获取。
- 用户本轮明确要求开始此项，授权推送验证分支，替代此前“不推送”的限制。先检查工作区干净、远程只保留 github；逐个检查待推送的 16 个提交均未跟踪 .env，且未发现 `sk-` 开头的疑似真实密钥。
- 实际执行 `git push -u github HEAD:refs/heads/codex/verify-tiangong-20261129`，成功创建同名远程分支。现有 `.github/workflows/ci.yml` 的 push 事件触发托管 CI。
- [GitHub 实际运行 46263011677](https://github.com/yushengio/tiangong-agent/actions/runs/46263011677) 的 head_sha 为 `19474d84cc1fb42dd455588ec85e427cc474d506`，最终 **completed / success**。通过 GitHub REST API 核对运行、作业、各步骤并下载原始日志，摘录及元数据保存在 [github-ci.json](verification/2026-11-29/github-ci.json)。认证凭据只用于请求，未输出、未保存到文件，下载签名日志地址时未转发认证头。
- GitHub Ubuntu runner 实际安装开发依赖，Python **3.13.18**。`ruff check src scripts test` → **All checks passed!**；`pytest -m "not integration"` → **142 passed, 9 deselected in 3.67s**。所有工作流步骤均 success。
- 本节补齐此前“最新 GitHub 托管 CI 未验证”项，历史记录中的未验证表述保留为当时状态。本次仅提交进度记录及 CI 证据，并继续推送确认最终分支的运行状态。真实集成测试不在现有 CI 工作流范围内，未向 GitHub 上传本机 API Key 或 .env。本轮未修改业务代码、工作流或需求文档。

## VERIFY-5：隔离验证从空构建症状向量索引（2026-11-29）

- 对应提交为 `VERIFY-5: 验证隔离空集合全量向量构建和重复运行`，hash 可用 `git log -1 --format=%H --grep="^VERIFY-5:"` 获取。
- 用户授权用独立临时集合补验空索引构建，并询问项目是否可进入验收。本次业务代码基线 `8aa5985a23a72363759bfbe84c92d9a7e6a87794`；仅添加验收脚本、证据和本节记录。
- 实际执行 `V -u docs/verification/2026-11-29/fresh_symptom_index.py`，进程退出 **0**。V 仍为先前使用的 tiangong 环境 run.py 包装器，DB_NAME=tiangong_v2，未更改 .env。脚本见 [fresh_symptom_index.py](verification/2026-11-29/fresh_symptom_index.py)，完整输出见 [fresh-symptom-index.log](verification/2026-11-29/fresh-symptom-index.log)，机器可读断言结果见 [fresh_symptom_index.json](verification/2026-11-29/fresh_symptom_index.json)。
- 隔离方式：先确认 UUID 集合 `verify_symptom_empty_db6ed4bb554447adaa2a67dffc4da1db` 不存在，仅在验证进程将原初始化模块的 COLLECTION_NAME 和 MILVUS_ALIAS 切换到该集合与专用连接别名。原 build_symptom_index、建索引逻辑、Neo4j 查询和 get_embeddings 工厂继续实际运行。Embedding 包装仅累计真实调用数量并校验返回数量/维度，没有替换服务返回值。原脚本没有目标集合 CLI 参数，因此采用运行时隔离目标，不修改需求或生产配置。
- 原集合、Neo4j 症状名和 tiangong_v2.symptoms 的完整名称集合相等，均 **5998**。首次临时集合从空创建 Schema 及 COSINE/IVF_FLAT 索引（nlist=128），真实使用 `qwen3.7-text-embedding`，**300 批、5998 条、1024 维**全部断言通过，耗时 **184.48 秒**。
- 第二次运行原初始化函数，已有 **5998**、待新增 **0**，Embedding 工厂及文本调用均没有新增，耗时 **0.47 秒**；临时集合两次的全部 id/name/embedding 及索引参数摘要一致。真实 MilvusSymptomIndex 适配器在临时集合、阈值 0.85 上将“头痛”映射到“头痛”、“发烧”映射到“发烧”，unmatched 为空。
- finally 中只删除本轮创建的 UUID 临时集合，并确认已不存在。原 symptom_index 的全部 id/name/embedding 哈希前后均为 `fa204ecc3e04091bb43bc0aa57295f172e6984b2c35f7992bcd9f465e6d59638`，索引参数和数量也相同。未停止/重启/重建任何容器，未清理长期记忆或旧 PostgreSQL。原 .env SHA-256 仍为 `224F9D88F82C668A526C4BF0259C0A09F8592AFB07A0E27B8672A9A8B5CF735D`。
- `python -m ruff check docs/verification/2026-11-29/fresh_symptom_index.py` → **All checks passed!**。本次从空验证针对症状索引，使用现有 Neo4j 和已验证的 tiangong_v2 数据源，没有声称在本轮重新创建整套 Docker 中间件或从空运行完整 bootstrap。
- 最终 `python -m ruff check src scripts test docs/verification/2026-11-29/fresh_symptom_index.py` → **All checks passed!**；`python -m pytest -m "not integration" -p no:cacheprovider -q` → **142 passed, 9 deselected in 7.39s**。其他真实集成场景沿用此前实际记录，本轮未重复运行全套 integration。

### 当前阶段交付与验收边界

| 项目 | 最新状态 |
|---|---|
| P0～P2 的 18 项实现、FIX-1～12 和真实问诊修复 | 已有提交及逐项验收记录，可提交正式审查 |
| 重复过敏记录挤掉病史 | VERIFY-2 已修复，原 33 条历史保持原样且可召回两类记录 |
| 长期记忆曾出现一次空回复 | 仍未归因；后续多轮实际通过不等于稳定性完全验收，保留已知问题 |
| 不同措辞的同一事实去重 | 尚未实现语义合并，属于长期记忆当前限制；P4 完整记忆建设尚未进入详细实施 |
| GitHub 托管 CI | 已通过；记录提交 8aa5985 的 [实际运行 46263325307](https://github.com/yushengio/tiangong-agent/actions/runs/46263325307) 也 completed/success |
| 空症状索引全量构建和重复运行 | 本节已实际通过，原集合保持原样 |
| 整个路线图 P3～P7 | 未完成，仍按需求总览后续分阶段细化和实施 |

因此，本轮补验证可以收尾，P0～P2 智慧问诊 MVP 可以进入正式阶段验收；不将本次补验等同于 P0～P7 整个项目已经完成，也不把未归因的长期记忆失败记为已解决。按需求 README，正式审查仍需逐条对照需求和实现记录结论。
