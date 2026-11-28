"""Dependencies for the assistant endpoint (Module 5).

The Claude client is created lazily, once per application, and kept on app.state. A missing key or
model therefore never stops the app from starting: only the assistant endpoint answers 503. The
endpoint resolves the client FIRST, so an unconfigured server fails before touching the database.
Tests replace it with app.state.claude_client = <fake> or app.dependency_overrides.
"""
from typing import Annotated

from fastapi import Depends, Request

from app.api.dependencies import ProductServiceDep
from app.api.retrieval_dependencies import HybridServiceDep
from app.core.dependencies import SettingsDep
from app.llm.claude_client import ClaudeClient
from app.llm.types import LLMClient
from app.services.assistant_service import AssistantService
from app.services.context_builder import ContextBuilder
from app.services.intent_service import IntentService
from app.services.rag_service import RAGService


async def get_claude_client(request: Request) -> LLMClient:
    state = request.app.state
    if getattr(state, "claude_client", None) is None:
        state.claude_client = ClaudeClient.from_settings(state.settings)  # raises AssistantNotConfiguredError
    return state.claude_client


ClaudeClientDep = Annotated[LLMClient, Depends(get_claude_client)]


async def get_assistant_service(
    llm: ClaudeClientDep,
    products: ProductServiceDep,
    retrieval: HybridServiceDep,
    settings: SettingsDep,
) -> AssistantService:
    return AssistantService(
        IntentService(llm, products),
        retrieval,
        RAGService(llm),
        products,
        context_builder=ContextBuilder(max_chars=settings.assistant_context_max_chars),
        default_top_k=settings.assistant_default_top_k,
    )


AssistantServiceDep = Annotated[AssistantService, Depends(get_assistant_service)]
