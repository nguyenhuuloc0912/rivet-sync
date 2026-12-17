"""Gemini sanity check: python scripts/ask_gemini.py "How do I add a YouTube video?" """
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv
from google import genai
from google.genai import types
from prompt import SYSTEM_PROMPT
from gemini_store import get_or_create_store

load_dotenv()
client = genai.Client()
store = get_or_create_store(client, os.getenv("VECTOR_STORE_NAME", "kb-sync-store"),
                            os.getenv("FILE_SEARCH_STORE_NAME"))
q = " ".join(sys.argv[1:]) or "How do I add a YouTube video?"
r = client.models.generate_content(
    model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
    contents=q,
    config=types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        tools=[types.Tool(file_search=types.FileSearch(file_search_store_names=[store]))],
    ),
)
print(r.text)
gm = r.candidates[0].grounding_metadata
if gm and gm.grounding_chunks:
    print("\n--- retrieved from ---")
    for c in gm.grounding_chunks:
        print("-", c.retrieved_context.title)
