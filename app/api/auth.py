from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import logging

from app.services.zerodha_client import zerodha_client

logger = logging.getLogger(__name__)
router = APIRouter()

class SessionRequest(BaseModel):
    request_token: str

@router.get("/login-url")
async def get_login_url():
    try:
        login_url = zerodha_client.get_login_url()
        return {"login_url": login_url}
    except Exception as e:
        logger.error(f"Failed to get login URL: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/session")
async def generate_session(request: SessionRequest):
    try:
        session_data = zerodha_client.generate_session(request.request_token)
        return {
            "message": "Session generated successfully",
            "access_token": session_data["access_token"],
            "user_name": session_data.get("user_name"),
            "user_id": session_data.get("user_id")
        }
    except Exception as e:
        logger.error(f"Failed to generate session: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/callback")
async def auth_callback(request_token: str):
    try:
        session_data = zerodha_client.generate_session(request_token)

        return {
            "message": "Authentication successful! You can now close this window and return to the dashboard.",
            "access_token": session_data["access_token"],
            "user_name": session_data.get("user_name"),
            "user_id": session_data.get("user_id")
        }
    except Exception as e:
        logger.error(f"Authentication callback failed: {e}")
        raise HTTPException(status_code=400, detail=f"Authentication failed: {str(e)}")

@router.get("/status")
async def get_auth_status():
    try:
        return zerodha_client.get_auth_status()
    except Exception as e:
        logger.error(f"Failed to get auth status: {e}")
        raise HTTPException(status_code=500, detail=str(e))