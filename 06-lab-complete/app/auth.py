"""
API Key authentication (tiêu chí 6).

Yêu cầu:
  • Client gửi header X-API-Key: <key>
  • Khớp AGENT_API_KEY từ biến môi trường; thiếu hoặc sai → HTTP 401
"""
import secrets
from typing import Optional

from fastapi import HTTPException, Security, status
from fastapi.security.api_key import APIKeyHeader

from app.config import settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(api_key: Optional[str] = Security(api_key_header)) -> str:
    """Dependency cho FastAPI — bắt buộc X-API-Key hợp lệ."""
    expected = settings.agent_api_key
    if not expected or not api_key or not secrets.compare_digest(api_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    return api_key
