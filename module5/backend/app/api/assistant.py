"""POST /api/v1/assistant/chat. Thin on purpose: validate, call AssistantService, return."""
import uuid

from fastapi import APIRouter, Request

from app.api.assistant_dependencies import AssistantServiceDep
from app.schemas.assistant import AssistantChatRequest, AssistantChatResponse
from app.schemas.common import ErrorResponse

router = APIRouter(prefix="/api/v1/assistant", tags=["assistant"])


@router.post(
    "/chat",
    response_model=AssistantChatResponse,
    summary="Ask the shopping assistant (single turn, grounded in the product catalogue)",
    responses={
        400: {"model": ErrorResponse},
        429: {"model": ErrorResponse, "description": "The AI service is rate limited"},
        502: {"model": ErrorResponse, "description": "The AI service failed or returned an unusable answer"},
        503: {"model": ErrorResponse, "description": "Assistant not configured, or search/AI service unavailable"},
        504: {"model": ErrorResponse, "description": "The AI service timed out"},
    },
)
async def chat(body: AssistantChatRequest, request: Request, service: AssistantServiceDep) -> AssistantChatResponse:
    # The request-ID middleware has already set this; the fallback only matters if it is bypassed.
    request_id = getattr(request.state, "request_id", None) or uuid.uuid4().hex
    return await service.chat(body.message, top_k=body.top_k, request_id=request_id)
