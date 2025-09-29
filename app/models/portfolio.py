from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean
from sqlalchemy.sql import func
from datetime import datetime, timezone, timedelta
from app.core.database import Base

# India timezone (UTC+5:30)
INDIA_TZ = timezone(timedelta(hours=5, minutes=30))

def ist_now():
    return datetime.now(INDIA_TZ)

class PortfolioSnapshot(Base):
    __tablename__ = "portfolio_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime(timezone=True), default=ist_now)

    tradingsymbol = Column(String, index=True)
    exchange = Column(String)
    instrument_token = Column(Integer)

    quantity = Column(Integer)
    average_price = Column(Float)
    last_price = Column(Float)
    close_price = Column(Float)

    pnl = Column(Float)
    day_change = Column(Float)
    day_change_percentage = Column(Float)

    authorised_date = Column(String)
    authorised_quantity = Column(Integer)
    opening_quantity = Column(Integer)
    collateral_quantity = Column(Integer)
    collateral_type = Column(String)
    discrepancy = Column(Boolean, default=False)

class PriceAlert(Base):
    __tablename__ = "price_alerts"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), default=ist_now)
    updated_at = Column(DateTime(timezone=True), onupdate=ist_now)

    tradingsymbol = Column(String, index=True)
    alert_type = Column(String)  # "above", "below"
    target_price = Column(Float)
    current_price = Column(Float)

    is_active = Column(Boolean, default=True)
    is_triggered = Column(Boolean, default=False)
    triggered_at = Column(DateTime(timezone=True))

    message = Column(String)

class PortfolioSummary(Base):
    __tablename__ = "portfolio_summaries"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime(timezone=True), default=ist_now)

    total_value = Column(Float)
    total_pnl = Column(Float)
    total_day_change = Column(Float)
    total_day_change_percentage = Column(Float)

    number_of_holdings = Column(Integer)
    number_of_gainers = Column(Integer)
    number_of_losers = Column(Integer)
    total_gains = Column(Float, default=0.0)
    total_losses = Column(Float, default=0.0)