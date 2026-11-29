# 本次验证的配置与脚本约定

- 源 checkout：`D:/Desktop/项目/tiangong-agent`，基线提交 `48aae3f`，需求文件存在用户未提交修改。
- 干净验证 worktree：`C:/Users/14343/.codex/worktrees/verify-tiangong/tiangong-agent`，分支 `codex/verify-tiangong-20261129`。
- Python：`D:/App/miniconda3/envs/tiangong/python.exe`。
- worktree 没有复制 `.env`。临时 `run.py` 用 Settings 显式读取原目录的 `.env`，把字段值传入子进程环境，再覆盖 `DB_NAME=tiangong_v2`。凭据不打印、不落入记录；原 `.env` 未写入。
- 文中 `V <Python 参数>` 表示：`D:/App/miniconda3/envs/tiangong/python.exe %TEMP%/tiangong_verify_20261129_l2ae18yg/run.py <Python 参数>`。该包装只传环境变量，最终运行原始 Python 脚本/pytest/uvicorn。
- `demo_driver.py` 调用 `runpy.run_path("scripts/demo_inquiry.py", run_name="__main__")`，令其 argv 为 `--patient-id 2`。仅自动提供 input、观察真实 handle_turn 输出；没有替换模型、图谱、仓库或预约实现。A 只在真实阶段 AWAIT_BOOKING 后输入“不要挂号”，B 固定四条消息。记录附带按真实 session_id 查询的 PostgreSQL 结果。
- HTTP 用真实 uvicorn 和 httpx；为证明分流，仅给 `_invoke_supervisor` 包一层调用日志后继续 await 原函数，不替换返回。错误测试仅令另一个 uvicorn 子进程的 `REDIS_PORT=1`，所有容器和 `.env` 保持不变。
- Linux 命令由 Git Bash 执行：`git archive HEAD | docker run -i --rm python:3.13 bash -c "mkdir /w && tar -x -C /w && cd /w && pip install -e '.[dev]' && ruff check src scripts test && pytest -m 'not integration'"`，只验证归档提交，不挂载本地凭据/数据。
