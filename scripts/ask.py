"""Quick CLI sanity check: python scripts/ask.py "How do I add a YouTube video?" """
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv
from openai import OpenAI
from prompt import SYSTEM_PROMPT
from vectorstore import get_or_create_store

load_dotenv()
client = OpenAI()
vs_id = get_or_create_store(client, os.getenv("VECTOR_STORE_NAME", "kb-sync-store"), os.getenv("VECTOR_STORE_ID"))
q = " ".join(sys.argv[1:]) or "How do I add a YouTube video?"
r = client.responses.create(model="gpt-4o-mini", instructions=SYSTEM_PROMPT, input=q,
                            tools=[{"type": "file_search", "vector_store_ids": [vs_id]}])
print(r.output_text)
