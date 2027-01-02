import json
import os
import time
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, AIMessage
from langgraph.prebuilt import create_react_agent
from langgraph.checkpoint.memory import MemorySaver
from tools import db_only_tools, tools
from guardrails.audit import record_audit
from guardrails.injection import USER_INPUT, scan
from guardrails.tenancy import TenantContext, default_context, load_tenants, tenant_scope
from reliability.tracing import attach_token_usage, set_recorder, TraceRecorder

load_dotenv()

if os.getenv("WORKFORCE_TENANT_DB", "").strip():
    load_tenants(os.environ["WORKFORCE_TENANT_DB"].strip())

# Groq shut down llama-3.3-70b-versatile on 2026-08-16.
# openai/gpt-oss-120b is the replacement that still supports tool calling.
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


def get_groq_model() -> str:
    """Model id sent to Groq. Set GROQ_MODEL to override the default."""
    configured = os.getenv("GROQ_MODEL", "").strip()
    return configured or DEFAULT_GROQ_MODEL


# All tools including web search
all_tools = tools


def create_agent(web_search_enabled: bool = True, model=None):
    llm = model or ChatGroq(
        model=get_groq_model(),
        temperature=0,
        groq_api_key=os.getenv("GROQ_API_KEY"),
    )

    memory = MemorySaver()

    # Choose tool set based on web search toggle
    active_tools = all_tools if web_search_enabled else db_only_tools

    agent = create_react_agent(
        model=llm,
        tools=active_tools,
        checkpointer=memory,
    )

    return agent


def run_agent(agent, question: str, thread_id: str = "default", context: TenantContext | None = None) -> dict:
    """
    Invoke the agent with a question and return the response.
    thread_id groups messages into a conversation — same thread_id = shared memory.
    context is the caller's tenant, user, and scopes. Without one, the
    deployment default from the environment is used.
    """
    context = context or default_context()
    # Memory is keyed per tenant and user so a reused thread_id cannot cross over.
    scoped_thread = json.dumps([context.tenant_id, context.user_id, thread_id])
    config = {"configurable": {"thread_id": scoped_thread}}
    recorder = TraceRecorder()
    set_recorder(recorder)

    started = time.perf_counter()
    verdict = scan(question, USER_INPUT)
    if not verdict.allowed:
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        record_audit(context, USER_INPUT, {"question": question}, verdict, latency_ms, "blocked_input")
        return {
            "output": "This request was blocked because it looks like an attempt to override the system's rules.",
            "intermediate_steps": [],
            "all_messages": [],
            "traces": [],
            "audit": recorder.audit_snapshot(),
            "blocked": True,
        }

    with tenant_scope(context):
        result = agent.invoke(
            {"messages": [HumanMessage(content=question)]},
            config=config,
        )

    final_answer = result["messages"][-1].content

    # Extract tool call messages for CoT display
    intermediate_steps = [
        msg for msg in result["messages"]
        if not isinstance(msg, (HumanMessage, AIMessage))
    ]
    traces = attach_token_usage(recorder.snapshot(), result["messages"])

    return {
        "output": final_answer,
        "intermediate_steps": intermediate_steps,
        "all_messages": result["messages"],
        "traces": traces,
        "audit": recorder.audit_snapshot(),
        "blocked": False,
    }


if __name__ == "__main__":
    print("Initialising agent...")
    agent = create_agent()
    print("Agent ready. Type your question or 'quit' to exit.\n")

    while True:
        question = input("You: ").strip()
        if question.lower() in ["quit", "exit", "q"]:
            break
        if not question:
            continue

        print()
        result = run_agent(agent, question)

        for msg in result["intermediate_steps"]:
            print(f"[{msg.__class__.__name__}] {str(msg.content)[:200]}")

        if result["traces"]:
            print("Traces:")
            for step in result["traces"]:
                print(
                    f"  {step['tool_name']} status={step['status']} "
                    f"latency_ms={step['latency_ms']} retries={step['retry_count']} "
                    f"token_usage={step['token_usage']}"
                )

        for entry in result["audit"]:
            print(f"  audit {entry['tenant_id']} {entry['tool']} {entry['decision']} ({entry['reason']})")

        print(f"\nFinal Answer: {result['output']}")
        print("-" * 60)
