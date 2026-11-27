"""Public health response; never includes configuration or database paths."""

from typing import Literal

from pydantic import BaseModel

from backend import APP_NAME


class HealthResponse(BaseModel):
    status: Literal["ok", "error"]
    database: Literal["connected", "unavailable"]
    name: str = APP_NAME
