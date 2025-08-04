# backend/src/agent/state.py

from __future__ import annotations
from typing import TypedDict, List, Dict, Any, Literal
from langgraph.graph import add_messages
from typing_extensions import Annotated
import operator

class ResearchTask(TypedDict):
    """
    Represents a single, discrete research task within the overall plan.
    """
    task_id: int
    task_name: str
    description: str
    status: Literal["pending", "completed", "failed"]
    result: str  # 将存储此任务执行后的研究结果摘要
    # 'dependencies' 字段为未来更复杂的任务排序预留，第一阶段暂不强制使用
    dependencies: List[int] 

class OverallState(TypedDict):
    """
    The overall state of the research agent, passed between nodes in the graph.
    """
    messages: Annotated[list, add_messages]
    
    research_plan: List[ResearchTask]
    
    # 用于在执行单个任务时，临时累积该任务的数据
    current_task_id: int | None
    search_queries_for_current_task: List[str]
    results_for_current_task: List[str]
    sources_for_current_task: List[dict]
    
    # 最终的结构化分析结果
    structured_analysis: Dict[str, Any]

