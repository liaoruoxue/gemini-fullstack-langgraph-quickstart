import os
from agent.tools_and_schemas import SearchQueryList, Reflection, FinancialAnalysis
from dotenv import load_dotenv
from langchain_core.messages import AIMessage
from langgraph.types import Send
from langgraph.graph import StateGraph, START, END
from langchain_core.runnables import RunnableConfig
from langchain_google_vertexai import ChatVertexAI
from google.genai import Client

from agent.state import (
    OverallState,
    QueryGenerationState,
    ReflectionState,
    WebSearchState,
)
from agent.configuration import Configuration
from agent.prompts import (
    get_current_date,
    query_writer_instructions,
    web_searcher_instructions,
    reflection_instructions,
    comparative_analysis_instructions,
    answer_instructions,
)
from agent.utils import (
    get_citations,
    get_research_topic,
    insert_citation_markers,
    resolve_urls,
)

load_dotenv()
genai_client = Client()


# --- 节点定义 ---

def generate_query(state: OverallState, config: RunnableConfig) -> QueryGenerationState:
    """LangGraph node that generates search queries based on the User's question."""
    configurable = Configuration.from_runnable_config(config)
    if state.get("initial_search_query_count") is None:
        state["initial_search_query_count"] = configurable.number_of_initial_queries
    llm = ChatVertexAI(
        model_name=configurable.query_generator_model, temperature=1.0, max_retries=2
    )
    structured_llm = llm.with_structured_output(SearchQueryList)
    current_date = get_current_date()
    formatted_prompt = query_writer_instructions.format(
        current_date=current_date,
        research_topic=get_research_topic(state["messages"]),
        number_queries=state["initial_search_query_count"],
    )
    result = structured_llm.invoke(formatted_prompt)
    return {"search_query": result.query}


def continue_to_web_research(state: QueryGenerationState):
    """LangGraph node that sends the search queries to the web research node."""
    return [
        Send("web_research", {"search_query": search_query, "id": int(idx)})
        for idx, search_query in enumerate(state["search_query"])
    ]


def web_research(state: WebSearchState, config: RunnableConfig) -> OverallState:
    """LangGraph node that performs web research using the native Google Search API tool."""
    configurable = Configuration.from_runnable_config(config)
    formatted_prompt = web_searcher_instructions.format(
        current_date=get_current_date(),
        research_topic=state["search_query"],
    )
    response = genai_client.models.generate_content(
        model=configurable.query_generator_model,
        contents=formatted_prompt,
        config={
            "tools": [{"google_search": {}}],
            "temperature": 0,
        },
    )
    resolved_urls = resolve_urls(
        response.candidates[0].grounding_metadata.grounding_chunks, state["id"]
    )
    citations = get_citations(response, resolved_urls)
    modified_text = insert_citation_markers(response.text, citations)
    sources_gathered = [item for citation in citations for item in citation["segments"]]
    return {
        "sources_gathered": sources_gathered,
        "search_query": [state["search_query"]],
        "web_research_result": [modified_text],
    }


def reflection(state: OverallState, config: RunnableConfig) -> ReflectionState:
    """LangGraph node that identifies knowledge gaps and generates potential follow-up queries."""
    configurable = Configuration.from_runnable_config(config)
    state["research_loop_count"] = state.get("research_loop_count", 0) + 1
    reasoning_model = state.get("reasoning_model", configurable.reflection_model)
    current_date = get_current_date()
    formatted_prompt = reflection_instructions.format(
        current_date=current_date,
        research_topic=get_research_topic(state["messages"]),
        summaries="\n\n---\n\n".join(state["web_research_result"]),
    )
    llm = ChatVertexAI(model_name=reasoning_model, temperature=0.0, max_retries=2)
    result = llm.with_structured_output(Reflection).invoke(formatted_prompt)
    return {
        "is_sufficient": result.is_sufficient,
        "knowledge_gap": result.knowledge_gap,
        "follow_up_queries": result.follow_up_queries,
        "research_loop_count": state["research_loop_count"],
        "number_of_ran_queries": len(state["search_query"]),
    }


def evaluate_research(state: ReflectionState, config: RunnableConfig):
    """
    LangGraph routing function. Decides whether to continue research or proceed to analysis.
    This function can return either a string (the name of the next node) OR a list of Send objects.
    """
    configurable = Configuration.from_runnable_config(config)
    max_research_loops = (
        state.get("max_research_loops") or configurable.max_research_loops
    )
    
    if state["is_sufficient"] or state["research_loop_count"] >= max_research_loops:
        print("---RESEARCH COMPLETE: Proceeding to Comparative Analysis.---")
        return "comparative_analysis"
    else:
        print(f"---KNOWLEDGE GAP IDENTIFIED: {state['knowledge_gap']}. Generating new queries.---")
        return [
            Send(
                "web_research",
                {
                    "search_query": follow_up_query,
                    "id": state["number_of_ran_queries"] + int(idx),
                },
            )
            for idx, follow_up_query in enumerate(state["follow_up_queries"])
        ]


def comparative_analysis(state: OverallState, config: RunnableConfig) -> dict:
    """LangGraph node that performs a structured valuation and comparable analysis."""
    print("---SYNTHESIZING DATA: Performing structured comparative analysis.---")
    configurable = Configuration.from_runnable_config(config)
    analysis_model = configurable.answer_model

    formatted_prompt = comparative_analysis_instructions.format(
        research_topic=get_research_topic(state["messages"]),
        summaries="\n\n---\n\n".join(state["web_research_result"]),
    )
    llm = ChatVertexAI(model_name=analysis_model, temperature=0.0, max_retries=2)
    structured_llm = llm.with_structured_output(FinancialAnalysis)
    result = structured_llm.invoke(formatted_prompt)
    return {"structured_analysis": result.dict()}


def finalize_answer(state: OverallState, config: RunnableConfig):
    """LangGraph node that crafts the final report based on the structured analysis."""
    print("---GENERATING REPORT: Crafting the final investment memo.---")
    configurable = Configuration.from_runnable_config(config)
    reasoning_model = state.get("reasoning_model") or configurable.answer_model
    
    formatted_prompt = answer_instructions.format(
        research_topic=get_research_topic(state["messages"]),
        summaries="\n\n---\n\n".join(state["web_research_result"]),
        structured_analysis=state["structured_analysis"]
    )
    llm = ChatVertexAI(model_name=reasoning_model, temperature=0.5, max_retries=2)
    result = llm.invoke(formatted_prompt)
    
    unique_sources = []
    for source in state["sources_gathered"]:
        if source["short_url"] in result.content:
            result.content = result.content.replace(source["short_url"], source["value"])
            unique_sources.append(source)
    return {"messages": [AIMessage(content=result.content)], "sources_gathered": unique_sources}


# --- 构建 Graph ---
builder = StateGraph(OverallState, config_schema=Configuration)

# 注册所有节点
builder.add_node("generate_query", generate_query)
builder.add_node("web_research", web_research)
builder.add_node("reflection", reflection)
builder.add_node("comparative_analysis", comparative_analysis)
builder.add_node("finalize_answer", finalize_answer)

# 定义 Graph 的边和流程
builder.add_edge(START, "generate_query")
builder.add_conditional_edges("generate_query", continue_to_web_research, ["web_research"])
builder.add_edge("web_research", "reflection")

# 核心路由逻辑：反思后，决定是继续研究还是进行最终分析
builder.add_conditional_edges(
    "reflection",
    evaluate_research,
    ["web_research", "comparative_analysis"]
)

builder.add_edge("comparative_analysis", "finalize_answer")
builder.add_edge("finalize_answer", END)

graph = builder.compile(name="professional-financial-analyst-agent")
