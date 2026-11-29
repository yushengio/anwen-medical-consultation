# 智慧问诊状态图

拆分前已使用目标节点生成 Mermaid；以下为完成实现后，通过实际编译图的 graph.get_graph().draw_mermaid() 再次生成的结果。

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	exit_check(exit_check)
	emergency_check(emergency_check)
	load_context(load_context)
	extract_symptoms(extract_symptoms)
	parse_answer(parse_answer)
	query_candidates(query_candidates)
	ask(ask)
	conclude(conclude)
	no_match(no_match)
	booking(booking)
	dispatch(dispatch)
	clarify(clarify)
	__end__([<p>__end__</p>]):::last
	__start__ --> exit_check;
	dispatch -.-> booking;
	dispatch -.-> extract_symptoms;
	dispatch -.-> load_context;
	dispatch -.-> parse_answer;
	emergency_check -.-> __end__;
	emergency_check -.-> dispatch;
	exit_check -.-> __end__;
	exit_check -.-> emergency_check;
	extract_symptoms -.-> clarify;
	extract_symptoms -.-> no_match;
	extract_symptoms -.-> query_candidates;
	load_context --> extract_symptoms;
	parse_answer --> query_candidates;
	query_candidates -.-> ask;
	query_candidates -.-> conclude;
	query_candidates -.-> no_match;
	ask --> __end__;
	booking --> __end__;
	clarify --> __end__;
	conclude --> __end__;
	no_match --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc

```

每条消息执行一轮，持久化阶段负责跨轮等待；退出与急症先于阶段分发。每个节点仅返回本轮所需字段的部分更新。
