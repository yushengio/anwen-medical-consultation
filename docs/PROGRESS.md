# 实施进度

## P0-1：修 `.gitignore` 并提交基线

- Commit：待提交；提交完成后由下一条任务记录补齐哈希。
- 验收：已暂存扫描 `.env` 文件名和 `sk-` 密钥，均无命中。首次扫描发现 `scripts/init_public_datasets.py:46` 硬编码凭据，已替换为从 `Settings` 读取的 `DASHSCOPE_API_KEY`，复扫无命中。
- 验收命令：`git diff --cached --name-only | Select-String '(^|/)\.env$'`、`git grep --cached -nE 'sk-[A-Za-z0-9]{10,}'` 均无输出；提交后继续运行其余 P0-1 验收命令并在下一条记录中补记结果。
- 未验证：无环境依赖验收项。
- 与文档不一致：发现基线草稿含有硬编码 DashScope 凭据；按安全约定改为读取配置，避免将凭据提交。
- 审查留意：`data/raw/medical.json` 已从 Git 索引移除，本地原文件保留；空评测占位文件及临时 Neo4j 脚本已删除，Gradio 示例已移动至 `demos/gradio_rag.py`。
