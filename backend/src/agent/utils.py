# backend/src/agent/utils.py

import json
import argparse
from typing import Any, Dict, List
from langchain_core.messages import BaseMessage

# --- 原有辅助函数 (保持不变) ---

def get_research_topic(messages: List[BaseMessage]) -> str:
    """Extracts the research topic from the user's initial message."""
    if messages and len(messages) > 0:
        return messages[0].content
    return "No research topic found"

# ... (get_citations, insert_citation_markers, resolve_urls 函数保持不变) ...
def get_citations(response, resolved_urls):
    """Extracts and formats citations from the model's response."""
    citations = []
    if response.candidates and response.candidates[0].grounding_metadata:
        metadata = response.candidates[0].grounding_metadata
        for i, chunk in enumerate(metadata.grounding_chunks):
            if chunk.web and chunk.web.uri:
                citations.append(
                    {
                        "source": f"[{i+1}]",
                        "segments": [
                            {
                                "value": resolved_urls[i]["resolved_url"],
                                "short_url": f"[{i+1}]",
                            }
                        ],
                    }
                )
    return citations

def insert_citation_markers(text, citations):
    """Inserts citation markers into the text."""
    for citation in citations:
        text = text.replace(citation["source"], citation["segments"][0]["short_url"])
    return text

def resolve_urls(chunks, search_id):
    """Resolves URLs (this is a placeholder as no actual resolution is needed for this example)."""
    return [{"resolved_url": chunk.web.uri} for chunk in chunks]


# --- 第三版预处理器 (最终实现) ---

def _recursive_parse_json_strings(data: Any) -> Any:
    """
    Internal recursive helper to parse JSON strings in lists and dicts.
    """
    if isinstance(data, dict):
        return {key: _recursive_parse_json_strings(value) for key, value in data.items()}
    
    if isinstance(data, list):
        return [_recursive_parse_json_strings(item) for item in data]
    
    if isinstance(data, str):
        current_item = data
        while isinstance(current_item, str):
            try:
                current_item = json.loads(current_item)
            except (json.JSONDecodeError, TypeError):
                break
        return current_item
    
    return data

def preprocess_soso_response(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Pre-processes responses from the SoSoValue API to handle two specific formats:
    1.  'coin_detail' like: A top-level object with a 'data' key containing a JSON string payload.
    2.  'search_news' like: A JSON object where some values are lists of escaped JSON strings.

    Args:
        data: The dictionary from an API JSON response.

    Returns:
        A cleaned dictionary with all relevant JSON strings parsed into Python objects.
    """
    if not isinstance(data, dict):
        return data

    # Pattern 1: Handle 'coin_detail' like responses where the payload is in data['data']
    if 'data' in data and 'description' in data and isinstance(data.get('data'), str):
        try:
            # The core data is a JSON string within the 'data' field.
            # We parse it and then recursively clean that result, in case it also has nested strings.
            parsed_data_payload = json.loads(data['data'])
            return _recursive_parse_json_strings(parsed_data_payload)
        except json.JSONDecodeError:
            # If the 'data' field isn't valid JSON, fall back to the generic parser on the whole object.
            pass

    # Pattern 2: Handle 'search_news' like responses and any other format
    return _recursive_parse_json_strings(data)


# --- 命令行测试工具 (已更新以处理新格式) ---

def main():
    """
    Command-line interface for testing the preprocess_soso_response function.
    Reads a raw JSON file, processes it, and writes the cleaned JSON to an output file.
    """
    parser = argparse.ArgumentParser(
        description="Test utility for preprocessing SoSoValue API JSON responses."
    )
    parser.add_argument(
        "input_file", 
        type=str, 
        help="Path to the input JSON file containing the raw API response."
    )
    parser.add_argument(
        "output_file", 
        type=str, 
        help="Path to the output file where the cleaned JSON will be saved."
    )
    args = parser.parse_args()

    print(f"▶️  Reading raw JSON from: {args.input_file}")
    try:
        with open(args.input_file, 'r', encoding='utf-8') as f:
            raw_data = json.load(f)
    except FileNotFoundError:
        print(f"❌ Error: Input file not found at '{args.input_file}'")
        return
    except json.JSONDecodeError as e:
        print(f"❌ Error: Invalid JSON in input file '{args.input_file}': {e}")
        return

    print("⚙️  Processing data with preprocess_soso_response...")
    cleaned_data = preprocess_soso_response(raw_data)
    print("✅ Processing complete.")

    print(f"💾 Writing cleaned JSON to: {args.output_file}")
    try:
        with open(args.output_file, 'w', encoding='utf-8') as f:
            json.dump(cleaned_data, f, indent=2, ensure_ascii=False)
        print("✅ Output file saved successfully.")
    except IOError as e:
        print(f"❌ Error: Could not write to output file '{args.output_file}': {e}")
        return
        
    # --- Verification Step ---
    print("\n--- Verification ---")
    if 'data' in raw_data and 'description' in raw_data:
        print("Detected 'coin_detail' format.")
        original_type = type(raw_data['data'])
        print(f"Original type of 'data' field: {original_type}")
        print(f"Type of cleaned output: {type(cleaned_data)}")
        if original_type == str and isinstance(cleaned_data, dict) and 'coin market info' in cleaned_data:
             print("✔️  Verification successful: 'data' string was correctly parsed into a dictionary.")
        else:
            print("⚠️  Verification warning: 'coin_detail' format processing failed.")
    else:
        print("Detected 'search_news' or other format.")
        sample_key = 'macro'
        if sample_key in raw_data and isinstance(raw_data.get(sample_key), list) and len(raw_data[sample_key]) > 0:
            original_type = type(raw_data[sample_key][0])
            cleaned_type = type(cleaned_data[sample_key][0])
            print(f"Original type of first item in '{sample_key}': {original_type}")
            print(f"Cleaned type of first item in '{sample_key}': {cleaned_type}")
            if original_type == str and cleaned_type == dict:
                print("✔️  Verification successful: String was correctly parsed into a dictionary.")
            else:
                print("⚠️  Verification warning: Type changed unexpectedly or was already correct.")
        else:
            print(f"ℹ️  Skipping verification for key '{sample_key}' as it's not present or empty.")


if __name__ == '__main__':
    main()
