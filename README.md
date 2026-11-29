# 天宫医疗 Agent

天宫医疗 Agent 是基于 FastAPI、LangChain 和 LangGraph 的医疗领域多 Agent 项目。当前核心流程支持多轮症状追问、急症提示、分诊建议与模拟挂号，并将结构化问诊记录写入 PostgreSQL。

系统结合 Neo4j 医学图谱、Milvus 症状向量索引和 Redis 会话存储；整体设计与阶段范围见[架构说明](docs/requirements/00-overview.md)。问诊结果仅供分诊参考，不能代替医生面诊。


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

## 智慧问诊

内部节点与条件分支见[智慧问诊状态图](docs/inquiry_graph.md)。

```text
收到患者消息
  ├─ 退出词 → 固定结束文案，结束会话
  ├─ 每轮急症规则（首轮另做结构化判断）→ 提示拨打 120/去急诊，写 emergency 记录
  ├─ NEW / CLARIFY → 提取并标准化症状
  ├─ SYMPTOM_CONFIRM → 结构化解析回答并合并新症状
  ├─ 查询候选疾病、上下文加权、收敛判断
  │    ├─ 未收敛 → 固定模板追问，等待下一轮
  │    └─ 收敛/轮数已满 → 输出结论，写 pending_booking 记录
  └─ AWAIT_BOOKING → 用户同意后模拟挂号；拒绝或二次不明确则结束
```

置信度基础分使用 Jaccard：命中症状数除以“疾病全部症状与已确认症状的并集”。既往病史加 0.15、长期记忆加 0.10、年龄/性别与易感人群匹配加 0.05、否认候选疾病独有核心症状减 0.20，最终截断到 0–1。至少确认两个症状且已问过追问后，Top1 达到 0.70 或领先 Top2 至少 0.30 时收敛；第 5 轮后候选很接近时标注可能性接近，达到轮数上限或无可问症状时标注信息有限。

运行终端演示：

```bash
python scripts/demo_inquiry.py --patient-id 2
```

以下对话来自 2026-11-28 在本地 Docker 数据与 DeepSeek 实际运行 `demo_inquiry.py` 的一次演示（输出已省略医生个人信息；演示挂号使用固定虚构医生）：

```text
患者：这两天头疼，还有点发烧，流鼻涕
系统：我再问您几个症状，您看有没有：
① 发烧并发冷
② 嗓子干、发烫
③ 情绪性感冒
有的话告诉我哪些有，没有的不用说。

患者：有的
系统：根据您描述的症状（头痛、流鼻涕、发烧、发热伴寒战、咽喉干燥及灼热感、情绪性感冒），初步分析如下：
· 可能相关的疾病：感冒（可能性：较高）
· 建议就诊科室：呼吸内科
· 可能需要的检查：肺和胸膜听诊、白细胞计数（WBC）、血常规、尿常规、内科检查
……（固定免责声明及预约询问）

患者：需要
系统：已为您成功预约挂号！
预约号：APT……
就诊科室：呼吸内科
就诊医生：呼吸内科门诊医生
就诊时间：2026-11-30 08:00-12:00（周一顺延）
（演示系统，模拟挂号）
```

演示依赖当前导入的医学词表，样例词表中有个别可疑症状节点（如“情绪性感冒”）；系统会按图谱原样展示并建议医生确认，不将其当作诊断结论。

