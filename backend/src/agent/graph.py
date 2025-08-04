# backend/src/agent/graph.py

import json
import pprint
from typing import List
from langgraph.graph import StateGraph, START, END
from langchain_core.runnables import RunnableConfig
from langchain_google_vertexai import ChatVertexAI

from agent.state import OverallState
from agent.prompts import (
    research_planner_instructions,
    task_reflection_instructions,
    comparative_analysis_instructions,
    answer_instructions,
)
from agent.tools import search_and_summarize
from agent.utils import get_research_topic
from agent.configuration import Configuration
from agent.tools_and_schemas import ResearchPlan, TaskReflection, FinancialAnalysis

def create_research_plan(state: OverallState, config: RunnableConfig) -> dict:
    """节点 1: 规划师 (Planner)"""
    print("\n--- 1. 规划师节点: 正在创建研究计划... ---")
    configurable = Configuration.from_runnable_config(config)
    llm = ChatVertexAI(model_name=configurable.query_generator_model, temperature=0.0)
    prompt = research_planner_instructions.format(research_topic=get_research_topic(state["messages"]))
    structured_llm = llm.with_structured_output(ResearchPlan)
    plan_response = structured_llm.invoke(prompt)

    validated_plan = []
    for i, task_obj in enumerate(plan_response.research_plan):
        task_dict = task_obj.model_dump()  # 使用 Pydantic V2 的 .model_dump()
        task_dict['task_id'] = i + 1
        task_dict['status'] = 'pending'
        task_dict['result'] = ''
        validated_plan.append(task_dict)

    print(f"--> 研究计划已生成，包含 {len(validated_plan)} 个有效任务。")
    print("--- 生成的计划详情 ---")
    pprint.pprint(validated_plan)
    print("----------------------")
    
    return {"research_plan": validated_plan}

def execute_next_task(state: OverallState, config: RunnableConfig) -> dict:
    """节点 2: 执行者 (Executor)"""
    task_to_execute = next((task for task in state["research_plan"] if task["status"] == "pending"), None)
    if not task_to_execute:
        print("\n--- 所有任务已完成，跳过执行节点。 ---")
        return {}

    task_id = task_to_execute['task_id']
    task_description = task_to_execute['description']
    
    print(f"\n--- 2. 执行者节点: 开始执行任务 ID {task_id}: {task_to_execute['task_name']} ---")
    print(f"    任务描述: {task_description}")

    task_summaries, task_sources, queries_executed = [], [], set()
    current_queries = [task_description]
    max_loops, loop_count = 3, 0

    while loop_count < max_loops:
        loop_count += 1
        print(f"\n  -> 微观循环第 {loop_count}/{max_loops} 轮...")
        if not current_queries:
            print("  -> 无新查询，结束当前任务的微观循环。")
            break

        for query in current_queries:
            if query not in queries_executed:
                queries_executed.add(query)
                try:
                    search_result = search_and_summarize.invoke({"query": query})
                    task_summaries.append(search_result["summary"])
                    task_sources.extend(search_result["sources"])
                except Exception as e:
                    print(f"  -> 搜索工具执行失败: {e}")
                    task_summaries.append(f"Error executing search for '{query}': {e}")

        configurable = Configuration.from_runnable_config(config)
        reflection_llm = ChatVertexAI(model_name=configurable.reflection_model, temperature=0.0).with_structured_output(TaskReflection)
        reflection_prompt = task_reflection_instructions.format(
            task_description=task_description, summaries="\n\n---\n\n".join(task_summaries)
        )
        reflection_result = reflection_llm.invoke(reflection_prompt)
        
        if reflection_result.is_sufficient:
            print("  -> 反思结论: 任务信息已充分。")
            break
        else:
            print(f"  -> 反思结论: 存在知识差距 '{reflection_result.knowledge_gap}'")
            print(f"  -> 生成新的跟进查询: {reflection_result.follow_up_queries}")
            current_queries = reflection_result.follow_up_queries
    
    final_summary = "\n\n".join(task_summaries)
    updated_plan = state["research_plan"]
    for task in updated_plan:
        if task["task_id"] == task_id:
            task["result"] = final_summary
            task["status"] = "completed"
            break
            
    return {"research_plan": updated_plan}

def synthesize_and_analyze(state: OverallState, config: RunnableConfig) -> dict:
    """节点 3: 综合分析师 (Synthesizer)"""
    print("\n--- 3. 综合分析师节点: 正在综合所有研究结果... ---")
    configurable = Configuration.from_runnable_config(config)
    llm = ChatVertexAI(model_name=configurable.answer_model, temperature=0.0)
    structured_llm = llm.with_structured_output(FinancialAnalysis)
    all_task_results = "\n\n---\n\n".join(
        f"**Task: {task['task_name']}**\n{task['result']}" 
        for task in state['research_plan'] if task['status'] == 'completed'
    )
    prompt = comparative_analysis_instructions.format(
        research_topic=get_research_topic(state["messages"]), all_task_results=all_task_results
    )
    analysis_result = structured_llm.invoke(prompt)
    print("--> 结构化分析已完成。")
    return {"structured_analysis": analysis_result.model_dump()} # 使用 .model_dump()

def finalize_answer(state: OverallState, config: RunnableConfig) -> dict:
    """节点 4: 报告撰写人 (Writer)"""
    print("\n--- 4. 报告撰写人节点: 正在生成最终报告... ---")
    configurable = Configuration.from_runnable_config(config)
    llm = ChatVertexAI(model_name=configurable.answer_model, temperature=0.5)
    all_summaries_and_sources = "\n\n".join(
        task['result'] for task in state['research_plan'] if task['status'] == 'completed'
    )
    prompt = answer_instructions.format(
        research_topic=get_research_topic(state["messages"]),
        structured_analysis=json.dumps(state["structured_analysis"], indent=2),
        all_summaries_and_sources=all_summaries_and_sources
    )
    final_report = llm.invoke(prompt).content
    print("--> 最终报告已生成。")
    return {"messages": [("ai", final_report)]}

def plan_router(state: OverallState) -> str:
    """条件路由"""
    if any(task["status"] == "pending" for task in state["research_plan"]):
        print("\n--> 路由决策: 仍有待办任务，继续执行。")
        return "execute_next_task"
    else:
        print("\n--> 路由决策: 所有任务已完成，进入综合分析阶段。")
        return "synthesize_and_analyze"

builder = StateGraph(OverallState)
builder.add_node("create_research_plan", create_research_plan)
builder.add_node("execute_next_task", execute_next_task)
builder.add_node("synthesize_and_analyze", synthesize_and_analyze)
builder.add_node("finalize_answer", finalize_answer)
builder.add_edge(START, "create_research_plan")
builder.add_edge("create_research_plan", "execute_next_task")
builder.add_conditional_edges(
    "execute_next_task",
    plan_router,
    {"execute_next_task": "execute_next_task", "synthesize_and_analyze": "synthesize_and_analyze"}
)
builder.add_edge("synthesize_and_analyze", "finalize_answer")
builder.add_edge("finalize_answer", END)
graph = builder.compile()
print("--- 工作流图已成功编译 ---")
