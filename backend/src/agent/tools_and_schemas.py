from langchain_core.pydantic_v1 import BaseModel, Field
# MODIFICATION: Import List, Dict, and Any for more complex types
from typing import List, Dict, Any


class SearchQueryList(BaseModel):
    """A list of search queries."""

    rationale: str = Field(
        description="Brief explanation of why these queries are relevant"
    )
    query: List[str] = Field(description="A list of search queries")


class Reflection(BaseModel):
    """A reflection on the gathered information."""

    is_sufficient: bool = Field(
        description="Whether the information is sufficient to answer the user's question"
    )
    knowledge_gap: str = Field(
        description="Description of what information is missing or needs clarification"
    )
    follow_up_queries: List[str] = Field(
        description="A list of specific questions to address the knowledge gap"
    )

class FinancialAnalysis(BaseModel):
    """Structured output for the comparative financial analysis node."""
    investment_thesis: str = Field(
        description="A 1-2 sentence summary of the core investment thesis."
    )
    bull_case: str = Field(
        description="A paragraph detailing the data-driven bull case, referencing specific metrics and comparables."
    )
    bear_case: str = Field(
        description="A paragraph detailing the data-driven bear case, referencing specific metrics and comparables."
    )
    key_risks: List[str] = Field(
        description="A list of the most critical strategic, regulatory, and competitive risks."
    )
    comparables: List[Dict[str, Any]] = Field(
        description="A list of comparable assets and their key metrics, e.g., [{'asset': 'Competitor A', 'market_cap': '$10B'}]"
    )