# backend/src/agent/tools.py

import os
from dotenv import load_dotenv
from langchain_core.tools import tool
from google.genai import Client

# 导入您项目中已有的辅助函数
from agent.utils import resolve_urls, get_citations, insert_citation_markers
from agent.prompts import get_current_date

# 加载环境变量并初始化客户端
load_dotenv()
genai_client = Client()

# --- 将 web_searcher_instructions 移入工具内部 ---
# 这个Prompt现在是工具的内部实现细节，而不是暴露给主流程的配置。
WEB_SEARCHER_INSTRUCTIONS = """
You are a highly efficient research assistant. Your task is to conduct a targeted Google Search on the given "Research Topic" and synthesize the findings into a verifiable text artifact.

**Instructions:**
- The current date is {current_date}. Ensure your search aims for the most up-to-date information.
- Consolidate key findings while meticulously tracking the source(s) for each specific piece of information.
- The output text MUST be a well-written summary based ONLY on the information found in the search results. Do not add any external knowledge or make up information.
- The final text should include citation markers (e.g., [1], [2]) where appropriate, which will be handled by the system.

**Research Topic:**
{research_topic}
"""

@tool
def search_and_summarize(query: str, model_name: str = "gemini-2.0-flash-001") -> dict:
    """
    Performs a Google search for the given query using the Gemini model's built-in
    Google Search functionality, summarizes the results according to best practices,
    and extracts sources.
    
    Args:
        query (str): The search query to execute.
        model_name (str): The name of the Gemini model to use for the search.

    Returns:
        dict: A dictionary containing the 'summary' (a string with citation markers) 
              and 'sources' (a list of source dictionaries).
    """
    print(f"--- 工具执行: 正在搜索 '{query}' ---")
    try:
        # 1. 使用我们保留的、高质量的Prompt
        formatted_prompt = WEB_SEARCHER_INSTRUCTIONS.format(
            current_date=get_current_date(),
            research_topic=query,
        )

        # 2. 调用 Gemini API 执行搜索和初步总结

        response = genai_client.models.generate_content(
                model=model_name,
                contents=formatted_prompt,
                config={
                    "tools": [{"google_search": {}}],
                    "temperature": 0,
                },
            )

        # 3. 提取和处理来源信息 (Citations)
        task_id_for_citations = 0  # 在工具内部，这个ID仅用于URL解析，可以为固定值
        
        grounding_metadata = response.candidates[0].grounding_metadata
        if grounding_metadata and grounding_metadata.grounding_chunks:
            resolved_urls = resolve_urls(
                grounding_metadata.grounding_chunks, task_id_for_citations
            )
            citations = get_citations(response, resolved_urls)
            
            # 4. 将引用标记插入到文本中
            summary_with_citations = insert_citation_markers(response.text, citations)
            
            # 5. 收集所有来源
            sources_gathered = [item for citation in citations for item in citation["segments"]]
        else:
            summary_with_citations = response.text
            sources_gathered = []

        print(f"--- 工具执行: 搜索完成，已生成摘要并提取来源 ---")
        
        return {
            "summary": summary_with_citations,
            "sources": sources_gathered
        }

    except Exception as e:
        print(f"--- 工具执行错误: {e} ---")
        return {
            "summary": f"An error occurred while searching for '{query}': {str(e)}",
            "sources": []
        }
