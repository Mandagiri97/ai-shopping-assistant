"""FastAPI dependencies: how routes receive their collaborators (dependency injection)."""
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import Settings


def get_app_settings(request: Request) -> Settings:
    """Settings come from app.state, so tests can build an app with custom settings."""
    return request.app.state.settings


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
