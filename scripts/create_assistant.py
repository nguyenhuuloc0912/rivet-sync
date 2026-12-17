"""Optional: create the OptiBot assistant via API instead of the Playground UI."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv
from openai import OpenAI
from prompt import SYSTEM_PROMPT
from vectorstore import get_or_create_store

load_dotenv()
client = OpenAI()
vs_id = get_or_create_store(client, os.getenv("VECTOR_STORE_NAME", "kb-sync-store"), os.getenv("VECTOR_STORE_ID"))
a = client.beta.assistants.create(
    name="OptiBot", model="gpt-4o-mini", instructions=SYSTEM_PROMPT,
    tools=[{"type": "file_search"}],
    tool_resources={"file_search": {"vector_store_ids": [vs_id]}},
)
print("assistant:", a.id, "| vector store:", vs_id)
