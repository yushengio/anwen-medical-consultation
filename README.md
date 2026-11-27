# chenguang-agent-

#### 介绍
《天宫医疗-智能体》集中于解决医疗领域的 Agent 业务构建。包括：
1. 智慧问诊 Agent
2. 报告解读 Agent
3. 药物 Agent
4. 知识文档 Agent
5. 运营数据 Agent

#### 软件架构
软件架构说明


#### 安装教程

```sh
# 创建环境
conda create -n tiangong python=3.13
# 激活环境
conda activate tiangong

# 安装依赖
pip install -r requirements.txt
```


## 指定端口启动
```
uvicorn src.main:app --port 8080 --reload
```

## env配置
把 .env.example 复制一份 叫 .env ，修改为自己的信息即可

## 开发数据库重建

开发环境需要重建 PostgreSQL 数据库时，执行以下命令（此操作会删除本地 PostgreSQL 数据）：

```bash
docker compose down
# 删除 docker/postgres_data 目录
docker compose up -d --wait
alembic upgrade head
```

## 数据

使用 `scripts/bootstrap.py` 导入 `medical.json` 后，本地数据统计如下（2026-11-28 实际核验）：

| PostgreSQL 实体/关联 | 数量 |
|---|---:|
| 科室 | 54 |
| 疾病 | 8,807 |
| 症状 | 5,998 |
| 药品 | 3,828 |
| 疾病-症状关联 | 54,707 |
| 疾病-药品关联 | 74,119 |
| 演示患者 | 203 |
| 演示问诊记录 | 2,000 |

| Neo4j 节点 | 数量 | Neo4j 关系 | 数量 |
|---|---:|---|---:|
| Disease | 8,807 | HAS_SYMPTOM | 54,710 |
| Symptom | 5,998 | BELONGS_TO | 16,781 |
| Drug | 3,828 | COMMON_DRUG | 14,647 |
| Department | 54 | RECOMMEND_DRUG | 59,465 |
| Check | 3,353 | NEED_CHECK | 39,418 |
| Food | 4,746 | DO_EAT | 40,221 |
| Producer | 0 | NO_EAT | 22,239 |
|  |  | ACOMPANY_WITH | 12,024 |

Milvus `symptom_index` 向量数为 5,998，与 PostgreSQL 症状行数一致。Neo4j 的关系数量按关系对计数，数据源中同一疾病可以关联多个科室，因此不要求与 PostgreSQL 的疾病-症状关联表行数完全相同。

