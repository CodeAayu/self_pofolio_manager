from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List
import logging

from app.core.database import get_db
from app.alerts.alert_engine import AlertEngine

logger = logging.getLogger(__name__)
router = APIRouter()

class CreateAlertRequest(BaseModel):
    tradingsymbol: str
    alert_type: str  # "above" or "below"
    target_price: float
    message: str = None

@router.post("/price-alerts")
async def create_price_alert(request: CreateAlertRequest, db: Session = Depends(get_db)):
    try:
        if request.alert_type not in ["above", "below"]:
            raise HTTPException(status_code=400, detail="Alert type must be 'above' or 'below'")

        alert_engine = AlertEngine(db)
        alert = alert_engine.create_price_alert(
            tradingsymbol=request.tradingsymbol,
            alert_type=request.alert_type,
            target_price=request.target_price,
            message=request.message
        )

        # Kick off an immediate alert check so users don't have to wait for the next 5-min cycle
        try:
            alert_engine.check_price_alerts()
        except Exception:
            # Non-fatal if immediate check fails; scheduler will catch it
            pass

        return {
            "id": alert.id,
            "tradingsymbol": alert.tradingsymbol,
            "alert_type": alert.alert_type,
            "target_price": alert.target_price,
            "message": alert.message,
            "is_active": alert.is_active,
            "created_at": alert.created_at
        }
    except Exception as e:
        logger.error(f"Failed to create price alert: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/price-alerts")
async def get_active_alerts(db: Session = Depends(get_db)):
    try:
        alert_engine = AlertEngine(db)
        alerts = alert_engine.get_active_alerts()

        return [
            {
                "id": alert.id,
                "tradingsymbol": alert.tradingsymbol,
                "alert_type": alert.alert_type,
                "target_price": alert.target_price,
                "current_price": alert.current_price,
                "message": alert.message,
                "is_active": alert.is_active,
                "created_at": alert.created_at
            }
            for alert in alerts
        ]
    except Exception as e:
        logger.error(f"Failed to get active alerts: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/price-alerts/triggered")
async def get_triggered_alerts(limit: int = 50, db: Session = Depends(get_db)):
    try:
        alert_engine = AlertEngine(db)
        alerts = alert_engine.get_triggered_alerts(limit)

        return [
            {
                "id": alert.id,
                "tradingsymbol": alert.tradingsymbol,
                "alert_type": alert.alert_type,
                "target_price": alert.target_price,
                "current_price": alert.current_price,
                "message": alert.message,
                "triggered_at": alert.triggered_at,
                "created_at": alert.created_at
            }
            for alert in alerts
        ]
    except Exception as e:
        logger.error(f"Failed to get triggered alerts: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.put("/price-alerts/{alert_id}/disable")
async def disable_alert(alert_id: int, db: Session = Depends(get_db)):
    try:
        alert_engine = AlertEngine(db)
        success = alert_engine.disable_alert(alert_id)

        if not success:
            raise HTTPException(status_code=404, detail="Alert not found")

        return {"message": "Alert disabled successfully"}
    except Exception as e:
        logger.error(f"Failed to disable alert: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/price-alerts/{alert_id}")
async def delete_alert(alert_id: int, db: Session = Depends(get_db)):
    try:
        alert_engine = AlertEngine(db)
        success = alert_engine.delete_alert(alert_id)

        if not success:
            raise HTTPException(status_code=404, detail="Alert not found")

        return {"message": "Alert deleted successfully"}
    except Exception as e:
        logger.error(f"Failed to delete alert: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/price-alerts/check-now")
async def check_alerts_now(db: Session = Depends(get_db)):
    """Manually trigger a price alert check immediately."""
    try:
        alert_engine = AlertEngine(db)
        triggered = alert_engine.check_price_alerts()
        # Refresh latest triggered alerts
        latest = alert_engine.get_triggered_alerts(limit=10)
        return {
            "message": "Alert check completed",
            "triggered_in_run": triggered or 0,
            "recent_triggered": [
                {
                    "id": a.id,
                    "tradingsymbol": a.tradingsymbol,
                    "alert_type": a.alert_type,
                    "target_price": a.target_price,
                    "current_price": a.current_price,
                    "triggered_at": a.triggered_at,
                }
                for a in latest
            ]
        }
    except Exception as e:
        logger.error(f"Failed to check alerts now: {e}")
        raise HTTPException(status_code=500, detail=str(e))
