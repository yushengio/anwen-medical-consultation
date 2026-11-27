# 实施进度

## P0-1：修 `.gitignore` 并提交基线

- Commit：`f46ca0aad639386aae3f45fc0b0e51c1823ab7c7`。
- 验收：已暂存扫描 `.env` 文件名和 `sk-` 密钥，均无命中。首次扫描发现 `scripts/init_public_datasets.py:46` 硬编码凭据，已替换为从 `Settings` 读取的 `DASHSCOPE_API_KEY`，复扫无命中。
- 验收命令：暂存密钥扫描 `git diff --cached --name-only | Select-String '(^|/)\.env$'`、`git grep --cached -nE 'sk-[A-Za-z0-9]{10,}'` 均无输出。提交后运行状态检查、索引文件过滤、需求/测试文件列表和密钥扫描均通过。
- 未验证：无环境依赖验收项。
- 与文档不一致：发现基线草稿含有硬编码 DashScope 凭据；按安全约定改为读取配置，避免将凭据提交。
- 审查留意：`data/raw/medical.json` 已从 Git 索引移除，本地原文件保留；空评测占位文件及临时 Neo4j 脚本已删除，Gradio 示例已移动至 `demos/gradio_rag.py`。

## P0-2：统一导入路径和打包方式

- Commit：待提交；提交完成后由下一条任务记录补齐哈希。
- 验收命令：`conda run -n tiangong python -m pip install -e '.[dev]'` 成功；`rg -n '^[[:space:]]*from (agents|core|infra|modules|api|utils)\.' src scripts test` 无输出；指定五个模块的 `python -c` 导入通过；`ruff check src scripts test` 通过。
- 未验证：无环境依赖验收项。
- 与文档不一致：P0-2 lint 发现 NL2SQL 的 SQL 返回值与消费者约定不一致且 `search_sql` 引用了未定义的 `validated`。为使错误可静态检查并保持已有消费者接口一致，改为返回查询数据与已校验 SQL，并适配融合检索；另外提前修复重复预约函数和其 `uuid`/Pydantic 导入问题，确保本任务要求的全仓 lint 和导入验收通过。
- 审查留意：Ruff `TID251` 在本阶段保持关闭，待 P0-3 模型工厂接入后启用。
