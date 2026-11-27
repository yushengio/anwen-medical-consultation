# P1 基础设施与数据

## 目标

新机器上执行 `docker compose up -d --wait` 和 `python scripts/bootstrap.py` 两条命令，就能得到一个数据齐全、可以直接演示的环境。

前置条件：P0 全部完成。

## 现状

| 编号 | 问题 |
|---|---|
| S1 | `alembic/versions/` 有两个迁移：`51bbf784ed28_init_schema`（空迁移）和 `24a6b7ecd98f_init_medical_schema`（9 张医疗表）。`alembic/env.py` 只导入了 `src.modules.medical.model`，`src/agents/knowledge/model.py` 里的 `knowledge_feedback`、`knowledge_notifications` 两张表没有迁移 |
| S2 | `scripts/init_neo4j.py` 每次运行都会无条件清空整个 Neo4j 数据库 |
| S3 | `patients` 和 `consultations` 两张表没有数据。问诊的"既往病史加权"和后面的 NL2SQL 都依赖这两张表 |
| S4 | 导入脚本各自 `load_dotenv()`、各自构造 Embedding，没有统一入口，也没有导入后的校验 |
| S5 | `docker-compose.yml` 里 `attu` 用的是 `latest` 标签；Neo4j 的健康检查用 `neo4j status`，在官方镜像里不能反映 Bolt 端口是否可用；各服务的 `depends_on` 没有等健康检查通过 |

## 任务

### P1-1 docker-compose

1. `attu` 固定到具体版本（用 `v2.6` 系列里与 Milvus 2.6 兼容的最新发布版本）。
2. Neo4j 健康检查改为请求 `http://localhost:7474`（用镜像内有的工具，如 `wget`）。
3. `milvus` 的 `depends_on` 改成等 `etcd`、`minio` 健康检查通过（`condition: service_healthy`），`etcd` 补一个健康检查。
4. 数据库密码等改成 `${DB_PASSWORD:-medical123}` 的形式，默认值与 `.env.example` 一致。

验收：在空的 `docker/` 目录下执行 `docker compose up -d --wait`，命令以 0 退出，`docker compose ps` 显示所有带健康检查的服务都是 `healthy`。

### P1-2 合并为一个初始迁移

项目没有生产数据，可以直接重建开发库。

1. `alembic/env.py` 同时导入 `src.modules.medical.model` 和 `src.agents.knowledge.model`。
2. 删掉现有两个迁移文件，重新生成一个 `0001_initial`（`alembic revision --autogenerate -m "initial" --rev-id 0001`），包含全部 11 张表。
3. 人工检查生成的迁移：表、外键、索引、`downgrade()` 都要完整。
4. 在 README 里写明开发库重建方法：`docker compose down`，删掉 `docker/postgres_data`，再 `docker compose up -d --wait` 和 `alembic upgrade head`。

验收：
- 空库上 `alembic upgrade head` 成功，`alembic check` 输出没有差异。
- `alembic downgrade base` 后再 `alembic upgrade head` 成功。

### P1-3 数据下载

新建 `scripts/download_data.py`：从 `https://raw.githubusercontent.com/liuhuanyong/QASystemOnMedicalKG/master/data/medical.json` 下载到 `data/raw/medical.json`。

- 文件已存在且能按 JSONL 格式解析出 8000 条以上记录时，跳过下载。
- 先下载到临时文件，校验通过后再改名，避免留下半截文件。
- 下载失败时给出手动下载的说明（仓库地址和目标路径）。

验收：删掉 `data/raw/medical.json` 后运行脚本，文件重新出现且记录数在 8000 以上；再运行一次显示"已存在，跳过"。

### P1-4 导入脚本整改

适用于 `scripts/init_postgres.py`、`scripts/init_neo4j.py`、`scripts/init_symptom_index.py`。

1. 去掉 `load_dotenv()` 和 `sys.path.insert`，配置走 `get_settings()`，Embedding 走 `get_embeddings()`。脚本通过 `python -m scripts.init_xxx` 或 `python scripts/init_xxx.py` 运行都能找到 `src`（P0 已经 `pip install -e .`）。
2. 三个脚本都必须可以重复运行，重复运行不产生重复数据。`init_postgres.py` 目前对 `disease_symptoms`、`disease_drugs` 的插入依赖"疾病已存在就跳过"，保持这个行为，并补一个测试证明重复运行后行数不变。
3. `init_neo4j.py` 默认不清库。只有传 `--reset` 参数时才清空，清空前打印将要删除的节点数。
4. `init_symptom_index.py` 的 Embedding 维度用 `settings.EMBEDDING_DIM`。已经入库的症状跳过，不重复调用 Embedding API。
5. 每个脚本最后打印一张统计表（实体类型、数量）。

验收：每个脚本连续运行两次，第二次运行后各表、各节点类型、`symptom_index` 的数量与第一次一致。

### P1-5 演示用患者数据

新建 `scripts/seed_demo_data.py`，生成合成数据（全部是虚构的）：

1. 固定 3 个演示患者，ID 为 1、2、3，供 P2 演示和集成测试使用：

   | ID | 姓名 | 性别 | 年龄 | 过敏史 | 既往病史 |
   |---|---|---|---|---|---|
   | 1 | 演示患者甲 | 男 | 58 | 青霉素 | 高血压,糖尿病 |
   | 2 | 演示患者乙 | 女 | 32 | 无 | 无 |
   | 3 | 演示患者丙 | 女 | 6 | 头孢类 | 支气管哮喘 |

   这些病名必须是 `diseases` 表里真实存在的名称。如果 medical.json 里的名称不完全一致（例如"支气管哮喘"写成"哮喘"），以表里的名称为准，并在脚本注释里说明。
2. 另外随机生成 200 个患者和最近 90 天内的 2000 条问诊记录。用固定随机种子，每次运行结果一样。
   - `department_id`、`diagnosis` 从真实的科室和疾病里抽取，诊断与科室要对应（用疾病的 `department_id`）。
   - `urgency_level` 比例大约为 normal 85%、urgent 12%、emergency 3%。
   - `created_at` 在 90 天内分布，工作日多于周末。
   - `phone` 用 `199` 开头的虚构号码，`id_card` 存成打码形式（如 `110***********1234`）。
3. 重复运行时，先删除脚本自己生成的数据再重新生成（用 `session_id` 前缀 `seed-` 标记生成的问诊记录，患者用姓名前缀标记）。不能删除非脚本生成的数据。

验收：运行两次后，`patients` 为 203 行，`consultations` 中 `session_id LIKE 'seed-%'` 为 2000 行。

### P1-6 一键初始化和数据校验

1. 新建 `scripts/verify_data.py`，检查以下各项，逐项打印通过/失败，有任何一项失败时以非 0 退出：
   - PostgreSQL 的 `diseases` 行数与 Neo4j 的 `Disease` 节点数相等，且都在 8000 以上。
   - `symptoms` 行数与 Neo4j 的 `Symptom` 节点数相等。
   - Neo4j 中 `HAS_SYMPTOM`、`BELONGS_TO`、`NEED_CHECK`、`ACOMPANY_WITH` 四种关系都大于 0。
   - Milvus 的 `symptom_index` 条数等于 `symptoms` 行数。
   - 演示患者 1、2、3 存在。
   - 抽查：在 Neo4j 中查"感冒"（或表里存在的某个常见病）的症状、科室、检查，三项都有结果。
2. 新建 `scripts/bootstrap.py`，按顺序执行：检查五个中间件可连接 → `alembic upgrade head` → 下载数据 → 导入 PostgreSQL → 导入 Neo4j → 建症状向量索引 → 生成演示数据 → 校验。
   - 任何一步失败就停下，打印失败的步骤名。
   - `--skip-embedding` 参数跳过症状向量索引（没有 API Key 时用），校验时也跳过对应检查。
   - 打印每一步的耗时。
3. 把各实体和关系的实际数量写进 README 的"数据"小节。

验收：在 P1-1 的全新环境里运行 `python scripts/bootstrap.py`，以 0 退出；再运行一次也以 0 退出，并且数据量不变。

## 不做

- 不接入 NMPA 药品数据，`DRUG_INTERACTION`、`SAME_CLASS`、`PRODUCED_BY` 三类关系暂不导入。
- 不导入知识库文档（`scripts/init_knowledge_docs.py`、`scripts/init_public_datasets.py` 在 P3 处理）。
- 不新增 `knowledge_documents` 表（P3 处理）。
