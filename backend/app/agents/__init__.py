"""LangGraph workflows (CLAUDE.md §11).

Graphs orchestrate; deterministic Python owns permissions, validation and persistence. No
LangSmith or other tracing service is used: tracing is forced off here, before LangGraph or
LangChain is imported anywhere in the app, so no prompt or document text can leave the server
through telemetry.
"""

import os

for _var in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"):
    os.environ[_var] = "false"
