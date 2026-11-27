# P2 智慧问诊

## 目标

患者用口语描述症状，系统通过最多 10 轮追问，给出可能相关的疾病、建议科室和建议检查。患者确认后完成模拟挂号，问诊记录写入 PostgreSQL，医生可以看到结构化结果。

前置条件：P0、P1 全部完成。

设计来源：项目笔记 `04 智慧问诊 Agent`、`04.1 设计文档`、`04.2 症状同义词处理方案`、`04.3 完整功能实现`。本文档与笔记冲突时，以本文档为准。

## 1. 现状

现有代码在 `src/agents/inquiry/`、`src/agents/workers/inquiry_agent.py`、`src/agents/tools/worker_tools.py`、`src/api/routers/chat.py`。整体思路正确，保留以下部分：三层症状标准化、Neo4j 查询、上下文加权、用 Redis 标记活跃问诊并在路由层分流。

需要修的问题：

| 编号 | 问题 | 影响 |
|---|---|---|
| B1 | `chat.py` 调用 `run_inquiry(session_id=...)`，但函数参数名是 `thread_id`；也没有传 `user_id` | 第二轮起每次都抛 `TypeError` |
| B2 | 首轮在 `call_inquiry_agent` 里执行，后续轮在 `chat.py` 里执行，两处各写了一遍 Redis 读写逻辑，TTL 和键名靠手工保持一致 | 容易改一处漏一处 |
| B3 | 结论生成后直接调用模拟挂号，没有问用户是否同意 | 违反设计文档第 ⑪ 步 |
| B4 | 基础置信度 = 命中数 / 疾病症状总数。只有 1 个症状的疾病，用户说出这个症状就得 1.0，第一轮就收敛 | 问诊质量差，几乎不追问 |
| B5 | 急症检查只在第一轮做 | 用户第 3 轮说"现在胸口剧痛"不会触发急症提示 |
| B6 | 挂号结果由 LLM 编造医生姓名和时间 | 演示时内容不稳定，也不可测试 |
| B7 | `urgency_level` 写死为 `normal`；`consultations` 表没有状态字段；`patient_id` 非空，匿名用户的记录存不进去 | 医生看不到问诊结论和挂号状态 |
| B8 | 每轮都重新 `compile()` 状态图，每轮都新建 `MilvusClient` | 不必要的开销 |
| B9 | 多处手工解析 LLM 返回的 JSON（急症判断、回答解析、口语化） | 模型多输出一个字符就失败 |
| B10 | 接口出错时把完整堆栈返回给客户端 | 泄露内部信息 |
| B11 | 流式接口调用 Supervisor 时没传 `context`，工具里 `runtime.context` 为空 | 流式接口无法启动问诊 |
| B12 | 只有在 Supervisor 用 LLM 复述工具结果后，用户才能看到问诊回复 | 问诊文案可能被改写 |
| B13 | 用户回答追问时顺带说出的新症状（"没有咳嗽，但是拉肚子"）被丢掉 | 漏掉信息 |

## 2. 流程

### 2.1 阶段（`InquiryPhase`）

| 阶段 | 含义 | 是否等待用户输入 |
|---|---|---|
| `NEW` | 刚创建，还没处理第一条消息 | 否 |
| `CLARIFY` | 已发出澄清引导，等用户补充描述 | 是 |
| `SYMPTOM_CONFIRM` | 已发出症状追问，等用户回答 | 是 |
| `AWAIT_BOOKING` | 已给出结论，等用户确认是否挂号 | 是 |
| `END` | 结束 | — |

删除现有的 `GRAPH_QUERY`、`COMPLICATION_CHECK`、`CONCLUDE`、`HANDOFF`。它们是一轮执行内部的中间步骤，不需要作为持久化的阶段。

### 2.2 一轮的处理顺序

每收到一条用户消息，执行一次状态图，按下面顺序处理：

```
入口
 │
 ├─ ① 退出检查：消息命中退出词 → 回复固定文案，清除会话，END（不写记录）
 │
 ├─ ② 急症检查：规则检查（每轮都做）；第一条消息额外做一次 LLM 检查
 │     命中 → 回复急症固定文案，写记录（urgency=emergency，status=emergency），END
 │
 ├─ ③ 按当前阶段分发
 │     NEW             → 加载患者上下文 → ④
 │     CLARIFY         → ④
 │     SYMPTOM_CONFIRM → 解析回答 → ⑤
 │     AWAIT_BOOKING   → 挂号确认（见 2.5）
 │
 ├─ ④ 症状提取与标准化（三层）
 │     有新症状 → ⑤
 │     没有症状 → 连续澄清已达 3 次？是 → 回复"建议直接就诊"，END；否 → 发澄清引导，进入 CLARIFY
 │
 ├─ ⑤ 查询候选疾病 → 上下文加权 → 收敛判断（见 2.4）
 │     无候选     → 回复"未匹配到"文案，写记录（status=no_match），END
 │     收敛       → ⑦
 │     未收敛     → ⑥
 │
 ├─ ⑥ 选追问症状
 │     有可问症状且轮数未满 → 发追问，进入 SYMPTOM_CONFIRM
 │     否则              → ⑦（轮数已满时标记 force_conclude）
 │
 └─ ⑦ 生成结论 → 写记录（status=pending_booking）→ 发结论和挂号询问，进入 AWAIT_BOOKING
```

"轮数"（`round`）是系统已经发出的提问次数，澄清和追问都算。`round` 达到 `INQUIRY_MAX_ROUNDS`（默认 10）之后不再提问，直接生成结论。

### 2.3 置信度

基础置信度改用 Jaccard 系数：

```
base = |命中症状| / (|疾病全部症状| + |已确认症状| - |命中症状|)
```

这样同时惩罚两种情况：疾病有很多用户没说的症状，以及用户有很多该疾病不包含的症状。Neo4j 查询按这个值降序、疾病名升序排序，取前 10 个。

在 base 上加权，结果截断到 [0, 1]：

| 条件 | 调整 |
|---|---|
| 患者既往病史（`patients.medical_history` 和近 5 次问诊诊断）包含该疾病名 | +0.15 |
| 长期记忆文本包含该疾病名 | +0.10 |
| 患者年龄或性别与该疾病的 `easy_get` 描述匹配（规则见下） | +0.05 |
| 用户否认了该疾病的核心症状（只属于该候选疾病、不属于其他候选疾病的症状） | -0.20，最多扣一次 |

`easy_get` 匹配规则（`easy_get` 是 Neo4j 中 Disease 节点的属性）：

- 含"儿童""小儿""婴幼儿""婴儿"任一词，且年龄 < 14
- 含"老年""中老年"任一词，且年龄 ≥ 60
- 含"女性""妇女""孕妇"任一词，且性别为女
- 含"男性"，且性别为男

任一条命中即 +0.05。年龄或性别未知时不加分。

置信度展示给患者时转成等级，不显示百分比：≥ 0.70 为"较高"，0.40 ~ 0.70 为"中等"，< 0.40 为"较低"。原始数值只写入记录和调试信息。

### 2.4 收敛判断

按顺序判断，命中一条就停：

1. 没有候选疾病 → 无匹配。
2. 已确认症状少于 2 个，或者还没有发出过追问 → 不收敛。这一条防止只说一个症状就出结论。
3. Top1 ≥ 0.70 → 收敛。
4. Top1 - Top2 ≥ 0.30 → 收敛。
5. `round` ≥ 5，且至少有 5 个候选、Top1 与 Top5 之差 < 0.05 → 收敛，标记 `low_discrimination`，结论里注明"多种疾病可能性接近"。
6. 其余 → 不收敛。

在 ⑥ 发现轮数已满或者没有可问的症状时，也会进入结论，此时标记 `force_conclude`，结论里注明"信息有限，建议就诊后进一步确认"。

### 2.5 追问与挂号确认

**选追问症状**：从候选疾病的全部症状里去掉已确认、已否认、已问过的症状。按三个键排序：出现在几个候选疾病里（升序，越少越能区分）、所属候选疾病的最高置信度（降序）、症状名（升序，用 Python 默认的字符串比较）。取前 `INQUIRY_MAX_ASK_PER_ROUND`（默认 3）个。

**追问文案**由代码按模板拼接，不交给 LLM 生成。症状名先口语化（LLM 结构化输出，失败时用原术语）：

```
我再问您几个症状，您看有没有：
① 流鼻涕
② 嗓子疼
③ 肌肉酸痛
有的话告诉我哪些有，没有的不用说。
```

**解析回答**：一次 LLM 结构化输出调用，返回：

```python
class AnswerParse(BaseModel):
    confirmed: list[str]     # 本轮追问中，用户说有的
    denied: list[str]        # 本轮追问中，用户说没有的；用户只说了部分"有"时，其余算"没有"
    unsure: list[str]        # 用户表示不确定的
    new_symptoms: list[str]  # 用户额外提到的、不在本轮追问里的症状，已转为标准术语
```

`confirmed`、`denied`、`unsure` 只保留属于本轮追问的症状，模型多返回的丢掉。`new_symptoms` 再走三层标准化的第 2、3 层（图谱精确匹配、向量相似匹配）。解析失败时，本轮追问的症状都算 `unsure`，流程继续，不报错。

**挂号确认**：

1. 先用规则判断。回复里有"不用""不需要""算了""不挂""先不"→ 拒绝；有"需要""好""可以""挂""约""是的""要" → 同意。先判断拒绝词，因为"不需要"包含"需要"。
2. 规则判断不出来时，调用 LLM 结构化输出，返回 `yes` / `no` / `unclear`。
3. 同意 → 调用模拟挂号服务，回复挂号结果，记录状态改为 `booked`，END。
4. 拒绝 → 回复"好的，您可以随时回来预约。如果症状加重，请及时就医。"，记录状态改为 `declined`，END。
5. 不明确 → 再问一次"需要我帮您预约吗？请回复'需要'或'不用'。"。第二次还不明确就按拒绝处理。

### 2.6 固定文案

以下文案写在 `src/agents/inquiry/messages.py` 里，不交给 LLM 生成：

- **免责声明**：`以上内容由 AI 根据您描述的症状生成，仅供分诊参考，不能作为诊断依据，请以医生面诊结果为准。如果症状加重，请立即就医。`
- **急症**：保留现有 `node_check_emergency` 里的文案，末尾加免责声明。
- **退出**：`好的，已结束本次问诊。如有需要可以随时重新描述症状。`
- **无匹配**：保留现有 `node_conclude` 里的文案。
- **连续澄清 3 次无症状**：`我暂时没能从您的描述中识别出具体症状。建议您直接到医院普通内科或全科就诊，由医生面诊判断。`

**结论文案**由代码拼接，只有"简要说明"一段由 LLM 生成：

```
根据您描述的症状（发热、头痛、流涕、咽痛），初步分析如下：

· 可能相关的疾病：感冒（可能性：较高）
· 需要一并排除：流行性感冒、急性咽炎
· 建议就诊科室：呼吸内科
· 可能需要的检查：血常规、咽拭子
· 以下症状未在知识库中匹配，已记录供医生参考：XXX        ← 有未匹配症状时才出现
· 信息有限，建议就诊后进一步确认                          ← force_conclude 时才出现
· 多种疾病可能性接近                                      ← low_discrimination 时才出现

简要说明：……（LLM 生成，不超过 150 字）

<免责声明>

需要我现在帮您预约呼吸内科吗？请回复"需要"或"不用"。
```

"简要说明"的提示词要求：解释为什么这几个症状指向这个科室；不给用药建议；不使用"确诊""就是"这类确定性词语。LLM 调用失败时省略这一段，其余照常输出。

**建议科室**：用 Top1 的科室。Top1 没有科室时，用候选疾病里出现最多的科室；还没有就用"内科"。科室名必须能在 `departments` 表中查到，查不到时 `department_id` 存空。

### 2.7 长期记忆的临时处理

Supervisor 的提示词要求它调用问诊工具时，把检索到的长期记忆以 `[长期记忆] xxx` 的格式附在用户原文后面。进入问诊前，把消息里 `[长期记忆]` 及其后的内容切出来，放进 `patient_context.long_term_memories`，只把前面的原文用于症状提取。P4 会改成问诊图直接读 Milvus。

## 3. 设计

### 3.1 模块划分

```
src/agents/inquiry/
├── state.py              InquiryState、InquiryPhase、CandidateDisease、PatientContext、InquiryResult
├── ports.py              依赖接口（Protocol）：GraphRepo、SymptomVectorIndex、ConsultationRepo、AppointmentService
├── adapters/
│   ├── neo4j_graph.py         GraphRepo 的 Neo4j 实现（由 neo4j_queries.py 改造）
│   ├── milvus_symptoms.py     SymptomVectorIndex 的 Milvus 实现
│   ├── consultation_repo.py   ConsultationRepo 的 PostgreSQL 实现（由 db_queries.py 改造）
│   └── mock_appointment.py    AppointmentService 的模拟实现
├── rules.py              纯函数：置信度、收敛判断、追问症状选择、退出词、急症关键词、挂号意图规则
├── messages.py           固定文案和模板拼接函数
├── prompts.py            LLM 提示词
├── symptom_normalizer.py 三层标准化（改为依赖 GraphRepo 和 SymptomVectorIndex）
├── graph.py              状态图：节点、路由、build_inquiry_graph
├── session_store.py      InquirySessionStore：Redis 中问诊状态的读写
├── service.py            InquiryService.handle_turn：唯一的对外入口
└── deps.py               InquiryDeps 和缓存的工厂函数
```

删除 `neo4j_queries.py`、`db_queries.py`、`confidence.py`，逻辑分别移到 `adapters/` 和 `rules.py`。`src/agents/workers/inquiry_agent.py` 删除，挂号逻辑移到 `adapters/mock_appointment.py`。

`rules.py` 和 `messages.py` 不能导入 LangChain、数据库或网络相关的库，只放纯函数，方便单测。

### 3.2 依赖接口

```python
class GraphRepo(Protocol):
    async def match_symptoms(self, names: list[str]) -> tuple[list[str], list[str]]: ...
        # 返回（图谱中存在的, 不存在的），保持输入顺序
    async def query_candidates(self, confirmed: list[str], top_k: int = 10) -> list[CandidateDisease]: ...
        # 返回按 Jaccard 降序、疾病名升序排列的候选，并且已经补全 all_symptoms、department、checks、complications、easy_get

class SymptomVectorIndex(Protocol):
    async def nearest(self, names: list[str], threshold: float) -> tuple[dict[str, str], list[str]]: ...
        # 返回（{原词: 标准症状名}, 低于阈值的原词）

class ConsultationRepo(Protocol):
    async def load_patient_context(self, patient_id: int | None) -> PatientContext: ...
    async def create(self, record: ConsultationCreate) -> int | None: ...
    async def update_status(self, consultation_id: int, status: str, appointment_info: dict | None = None) -> None: ...

class AppointmentService(Protocol):
    async def book(self, result: InquiryResult) -> Appointment: ...
```

`CandidateDisease` 增加 `easy_get: str = ""` 字段。

数据库适配器每次操作自己从 `AsyncSessionLocal` 开会话，不从外面传入。数据库写入失败时记录错误日志并返回 `None`，不能让问诊流程中断。

### 3.3 状态

`InquiryState` 在现有字段基础上调整：

- 新增 `user_id: str`、`clarify_streak: int = 0`、`booking_reask: int = 0`、`consultation_id: int | None = None`、`low_discrimination: bool = False`、`result: InquiryResult | None = None`。
- `phase` 默认值改为 `InquiryPhase.NEW`。
- `PatientContext.patient_id` 保持 `int | None`。`user_id` 是登录账号，`patient_id` 是患者档案 ID，两者分开存。
- `InquiryHandoffPayload` 改名为 `InquiryResult`，字段不变，另加 `urgency_level`、`force_conclude`、`low_discrimination`。

状态以 JSON 存在 Redis：键为 `inquiry:state:{user_id}:{session_id}`，TTL 为 `INQUIRY_SESSION_TTL`（默认 3600 秒），每轮写入时续期。会话是否活跃以这个键是否存在为准，删掉原来单独的 `inquiry_active:*` 键。

`InquirySessionStore` 提供 `load`、`save`、`clear`、`is_active` 四个方法。必须有一个测试证明：包含 `HumanMessage` 和 `AIMessage` 的状态存进去再取出来，消息类型和内容都不变。

### 3.4 模拟挂号

`MockAppointmentService.book` 不调用 LLM，结果是确定的：

- 预约号：`APT` + 8 位大写十六进制（uuid4）。
- 医生：`{科室}门诊医生`。
- 日期：次日；如果次日是周日，顺延到周一。
- 时段：`08:00-12:00`。
- 挂号费：30 元。
- 序号：Redis 中对 `appointment:seq:{科室}:{日期}` 执行 INCR，键 2 天后过期。

回复文案保留现有 `handle_handoff` 的格式，末尾注明"（演示系统，模拟挂号）"。

### 3.5 状态图

- 状态图在 `deps.py` 里编译一次，进程内复用。不要每轮编译。
- `InquiryDeps` 的成员包括：`llm_fast`、`llm_strong`、`graph_repo`、`symptom_index`、`consultation_repo`、`appointment_service`、`settings`。`get_inquiry_deps()` 缓存这些对象，测试里可以直接构造 `InquiryDeps` 传入假实现。
- 所有需要结构化结果的 LLM 调用都用 `with_structured_output`，包括急症判断、症状提取、回答解析、口语化、挂号意图。
- 用 `llm_strong` 的只有结论里的"简要说明"，其余用 `llm_fast`。
- 节点写日志时沿用现有的"节点X 名称"格式，症状可以记，患者姓名、手机号不能记。

### 3.6 对外入口

```python
@dataclass
class InquiryTurnResult:
    reply: str
    phase: InquiryPhase
    round: int
    finished: bool
    state: InquiryState

class InquiryService:
    async def handle_turn(self, ctx: UserContext, message: str, *, start: bool = False) -> InquiryTurnResult: ...
    async def is_active(self, ctx: UserContext) -> bool: ...
```

- `start=True` 时忽略 Redis 里的旧状态，新建一次问诊。Supervisor 的工具用这个参数。
- 每轮结束时：`finished` 为真就清除 Redis 状态，否则保存。
- `call_inquiry_agent` 工具和 `chat.py` 都只调用 `InquiryService`，不再直接操作状态图和 Redis。

### 3.7 Supervisor 工具

- `call_inquiry_agent` 设置 `return_direct=True`，问诊回复原样返回给用户，不经过 Supervisor 的 LLM 改写。
- 工具从 `runtime.context` 取 `UserContext`，调用 `InquiryService.handle_turn(ctx, message, start=True)`。

### 3.8 HTTP 接口

`POST /api/v1/chat`

请求：

```json
{"user_id": "u-001", "session_id": "s-001", "message": "我头疼发烧两天了", "patient_id": 2}
```

`patient_id` 可选。`user_id`、`session_id` 只允许字母、数字、`-`、`_`，长度 1~64，因为它们会拼进 Redis 键。`message` 长度 1~2000。

响应：

```json
{
  "reply": "……",
  "session_id": "s-001",
  "mode": "inquiry",
  "inquiry": {
    "phase": "SYMPTOM_CONFIRM",
    "round": 1,
    "max_rounds": 10,
    "confirmed_symptoms": ["发热", "头痛"],
    "finished": false,
    "debug": {"candidates": [{"name": "感冒", "confidence": 0.4, "department": "呼吸内科"}]}
  }
}
```

- `mode` 为 `inquiry` 或 `supervisor`。Supervisor 这一轮启动了问诊并且问诊仍在进行时，`mode` 也是 `inquiry`。
- 没有问诊信息时 `inquiry` 为 `null`。
- `debug` 只在 `APP_DEBUG=true` 时返回，内容是前 5 个候选疾病。
- 出错时返回 HTTP 500，响应体为 `{"detail": "服务暂时不可用，请稍后再试"}`。完整异常只写日志。

`POST /api/v1/chat/stream`：事件格式不变。问诊模式下把整段回复作为一个 `token` 事件发出；`done` 事件额外带上和非流式接口相同的 `mode`、`inquiry` 字段。Supervisor 模式下调用 `astream` 时必须传 `context`。

### 3.9 新增配置

| 字段 | 默认值 |
|---|---|
| `INQUIRY_MAX_ROUNDS` | `10` |
| `INQUIRY_MAX_ASK_PER_ROUND` | `3` |
| `INQUIRY_SESSION_TTL` | `3600` |
| `SYMPTOM_SIMILARITY_THRESHOLD` | `0.85` |

## 4. 数据库变更

新建迁移 `0002_consultation_status`：

| 表 | 变更 |
|---|---|
| `consultations` | `patient_id` 改为可空 |
| `consultations` | 新增 `status VARCHAR(20) NOT NULL DEFAULT 'pending_booking'`。取值：`pending_booking`、`booked`、`declined`、`emergency`、`no_match` |
| `consultations` | 新增 `inquiry_result JSONB NULL`，存 `InquiryResult` |
| `consultations` | 新增 `appointment_info JSONB NULL`，存挂号结果 |
| `consultations` | 新增索引 `ix_consultations_status`、`ix_consultations_session` |

同时更新 ORM 模型，`alembic check` 无差异。`seed_demo_data.py` 生成的记录 `status` 按 `booked` 70%、`declined` 25%、`emergency` 5% 填（emergency 的记录 `urgency_level` 也必须是 `emergency`）。

## 5. 任务

### P2-1 数据层

迁移 `0002`、ORM 模型更新、`ConsultationRepo` 的 PostgreSQL 实现、`seed_demo_data.py` 适配新字段。

验收：
- `alembic upgrade head`、`alembic check` 通过。
- 集成测试（`integration`）：`load_patient_context(1)` 返回 P1-5 的演示患者甲的过敏史和既往病史；`create` 一条匿名记录（`patient_id=None`）成功；`update_status` 后能读到新状态和 `appointment_info`。

### P2-2 纯逻辑

`rules.py`、`messages.py`。

验收：`test/inquiry/test_rules.py`、`test/inquiry/test_messages.py`，至少覆盖：
- Jaccard 计算；四种加权各自生效；核心症状判定；结果截断到 [0, 1]；排序稳定（同分按名称）。
- `easy_get` 的四条规则；年龄、性别未知时不加分。
- 收敛判断的 6 条规则各至少一个用例，包括"只有 1 个确认症状且置信度 1.0 也不收敛"。
- 追问症状的三键排序，以及排除已确认、已否认、已问过的症状。
- 挂号意图规则："不需要"判为拒绝，"需要"判为同意，"嗯我想想"判为不明确。
- 退出词、急症关键词。急症关键词至少包括：胸痛剧烈、胸口剧痛、喘不上气、呼吸困难、意识不清、昏迷、抽搐、大出血、吐血、便血不止、口角歪斜、半边身子麻、想自杀、轻生。
- 长期记忆切分（2.7）。
- 结论模板：三种标记各自出现或不出现；免责声明一定出现；科室回退规则。

### P2-3 适配器和会话存储

`adapters/` 下四个实现、`session_store.py`、`deps.py`、`symptom_normalizer.py` 改造。

验收：
- 单元测试：`InquirySessionStore` 用 `fake_redis` 测读写、续期、清除、消息往返；`MockAppointmentService` 测日期顺延和序号递增。
- 集成测试：`Neo4jGraphRepo.query_candidates(["发热", "头痛"])` 返回 10 个候选，按 Jaccard 降序，每个候选都有 `all_symptoms`；`match_symptoms(["发热", "不存在的症状"])` 返回 `(["发热"], ["不存在的症状"])`；`MilvusSymptomIndex.nearest(["发烧"], 0.85)` 能映射到某个标准症状（如果映射不到，在测试里打印最高相似度，便于调阈值）。

### P2-4 状态图

按第 2 节重写 `graph.py`。

单元测试放在 `test/inquiry/test_graph_scenarios.py`，用 `FakeChatModel` 和内存版的 `GraphRepo`、`SymptomVectorIndex`、`ConsultationRepo`、`AppointmentService`。内存版 `GraphRepo` 用下面这份小图谱，用 Python 实现和 Cypher 相同的 Jaccard 排序：

| 疾病 | 症状 | 科室 | easy_get |
|---|---|---|---|
| 感冒 | 发热、头痛、流涕、咽痛、咳嗽 | 呼吸内科 | 所有人群 |
| 流行性感冒 | 发热、头痛、肌肉酸痛、乏力、咳嗽 | 呼吸内科 | 儿童和老年人 |
| 偏头痛 | 头痛、恶心、畏光 | 神经内科 | 女性 |
| 急性胃肠炎 | 腹痛、腹泻、恶心、发热 | 消化内科 | 所有人群 |

必须覆盖的场景：

| 编号 | 场景 | 断言 |
|---|---|---|
| T1 | 首条消息"我不太舒服" | 阶段 CLARIFY，round=1，回复是澄清引导 |
| T2 | 连续 4 条消息都没有症状（前 3 条各得到一次澄清） | 第 4 条后 END，回复是"建议直接就诊"文案，不写记录 |
| T3 | "头疼发烧" | 阶段 SYMPTOM_CONFIRM；追问 ≤ 3 个症状；不包含发热、头痛 |
| T4 | T3 之后回答确认了感冒的独有症状（按 2.5 的排序，T3 应追问乏力、咽痛、流涕；确认咽痛、流涕后感冒的 Jaccard 为 4/5） | 进入 AWAIT_BOOKING；结论含"感冒""呼吸内科"和免责声明；写了一条 `pending_booking` 记录 |
| T5 | T4 之后回复"需要" | END；回复含预约号；记录状态改为 `booked` |
| T6 | T4 之后回复"不用了" | END；记录状态改为 `declined` |
| T7 | T4 之后两次回复不明确的内容 | 第一次再问，第二次按拒绝处理 |
| T8 | 首条消息"胸口剧痛喘不上气" | END；回复含"120"；记录 `urgency_level=emergency`、`status=emergency`；没有调用症状提取 |
| T9 | 第 3 轮回答里出现急症关键词 | 同 T8 |
| T10 | 第 2 轮回复"不问了" | END；会话被清除 |
| T11 | 每次都回答"都没有"，直到没有可问的症状 | round 不超过 10；最后的结论带"信息有限"标记 |
| T11b | 把 `INQUIRY_MAX_ROUNDS` 设为 2，回答始终不让结果收敛 | 发出第 2 次提问后的下一轮直接出结论，带"信息有限"标记 |
| T12 | 症状在小图谱里完全找不到 | END，无匹配文案，记录状态 `no_match` |
| T13 | 回答追问时顺带说"还拉肚子" | 腹泻进入已确认症状 |
| T14 | 回答解析的 LLM 调用抛异常 | 流程不中断；本轮追问的症状都算不确定，下轮不再问 |
| T15 | 患者有"偏头痛"既往病史 | 偏头痛的置信度比没有病史时高 0.15 |
| T16 | 消息带 `[长期记忆] 有偏头痛病史` | 症状提取的输入不含这段；`long_term_memories` 有这段 |
| T17 | 结论里"简要说明"的 LLM 调用失败 | 结论照常输出，只是没有这一段 |
| T18 | 同一个症状在多轮里不会被重复追问 | 所有追问症状两两不同 |

### P2-5 服务、接口和 Supervisor 接入

`service.py`、`chat.py` 重写、`worker_tools.py` 中的 `call_inquiry_agent` 改造。删除 `src/agents/workers/inquiry_agent.py` 和其他不再使用的代码。

验收：
- `test/api/test_chat.py`：用 FastAPI 的依赖覆盖，把 `InquiryService` 和 Supervisor 换成假实现。覆盖：活跃问诊时不调用 Supervisor；非活跃时调用 Supervisor；响应字段符合 3.8；`APP_DEBUG=false` 时没有 `debug` 字段；内部异常时返回 500 且响应体里没有 `Traceback`；非法的 `session_id`（如 `a:b`、空串、65 个字符）返回 422；流式接口的 `done` 事件带 `mode` 字段。
- `call_inquiry_agent` 的 `return_direct` 为真。

### P2-6 端到端验证和演示脚本

1. 新建 `scripts/demo_inquiry.py`：终端交互式对话，直接调用 `InquiryService`（绕过 Supervisor），每轮打印回复，以及 `phase`、`round`、已确认症状、前 3 个候选。支持 `--patient-id`。
2. 新建集成测试 `test/inquiry/test_e2e.py`（`integration`），用真实的 LLM 和中间件，以演示患者乙（ID 2）走一遍：首条消息"这两天头疼，还有点发烧，流鼻涕"，之后每次都回答"有的"，直到进入 AWAIT_BOOKING，再回复"需要"。LLM 输出不确定，所以只断言不变量：10 轮内结束；最终阶段 END；数据库里有这个 `session_id` 的记录，状态为 `booked`，`inquiry_result` 里的科室不为空。
3. README 新增"智慧问诊"一节：流程图（可以直接用 2.2 的文本图）、一段真实对话示例（运行 `demo_inquiry.py` 后复制）、置信度和收敛规则的简要说明。

验收：`pytest -m integration test/inquiry/test_e2e.py` 在 bootstrap 好的环境里通过。

## 6. 不做

- 长期记忆的读写（P4）。本阶段只做 2.7 的临时切分。
- 问诊结束后把结论写回 Supervisor 的会话历史（P4）。
- 并发症追问（设计文档第 ⑧ 步）。`complications` 字段继续查询和保存，但不用于追问。
- 真实挂号接口、排班、取消预约。
- 按节点流式输出问诊回复。
- 问诊效果评测集（P6）。
