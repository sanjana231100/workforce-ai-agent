import os
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, AIMessage
from langgraph.prebuilt import create_react_agent
from langgraph.checkpoint.memory import MemorySaver
from tools import db_only_tools, tools
from reliability.tracing import attach_token_usage, set_recorder, TraceRecorder

load_dotenv()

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


def run_agent(agent, question: str, thread_id: str = "default") -> dict:
    """
    Invoke the agent with a question and return the response.
    thread_id groups messages into a conversation — same thread_id = shared memory.
    """
    config = {"configurable": {"thread_id": thread_id}}
    recorder = TraceRecorder()
    set_recorder(recorder)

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

        print(f"\nFinal Answer: {result['output']}")
        print("-" * 60)
