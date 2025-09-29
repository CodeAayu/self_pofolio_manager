from sqlalchemy.orm import Session
from typing import List, Dict
import logging
from datetime import datetime

from app.models.portfolio import PortfolioSnapshot, PortfolioSummary
from app.services.zerodha_client import zerodha_client

logger = logging.getLogger(__name__)

class PortfolioService:
    def __init__(self, db: Session):
        self.db = db

    def fetch_and_store_holdings(self) -> Dict:
        try:
            holdings = zerodha_client.get_holdings()

            total_value = 0
            total_pnl = 0
            total_day_change = 0
            gainers = 0
            losers = 0
            total_gains = 0
            total_losses = 0

            for holding in holdings:
                snapshot = PortfolioSnapshot(
                    tradingsymbol=holding.get('tradingsymbol'),
                    exchange=holding.get('exchange'),
                    instrument_token=holding.get('instrument_token'),
                    quantity=holding.get('quantity', 0),
                    average_price=holding.get('average_price', 0.0),
                    last_price=holding.get('last_price', 0.0),
                    close_price=holding.get('close_price', 0.0),
                    pnl=holding.get('pnl', 0.0),
                    day_change=holding.get('day_change', 0.0),
                    day_change_percentage=holding.get('day_change_percentage', 0.0),
                    authorised_date=holding.get('authorised_date'),
                    authorised_quantity=holding.get('authorised_quantity', 0),
                    opening_quantity=holding.get('opening_quantity', 0),
                    collateral_quantity=holding.get('collateral_quantity', 0),
                    collateral_type=holding.get('collateral_type'),
                    discrepancy=holding.get('discrepancy', False)
                )

                self.db.add(snapshot)

                quantity = holding.get('quantity', 0)
                last_price = holding.get('last_price', 0)
                close_price = holding.get('close_price', 0)

                current_value = quantity * last_price
                previous_value = quantity * close_price
                holding_day_change = current_value - previous_value

                total_value += current_value
                total_pnl += holding.get('pnl', 0)
                total_day_change += holding_day_change

                if holding_day_change > 0:
                    gainers += 1
                    total_gains += holding_day_change
                elif holding_day_change < 0:
                    losers += 1
                    total_losses += abs(holding_day_change)

            previous_total_value = total_value - total_day_change
            day_change_percentage = (total_day_change / previous_total_value) * 100 if previous_total_value > 0 else 0

            summary = PortfolioSummary(
                total_value=total_value,
                total_pnl=total_pnl,
                total_day_change=total_day_change,
                total_day_change_percentage=day_change_percentage,
                number_of_holdings=len(holdings),
                number_of_gainers=gainers,
                number_of_losers=losers,
                total_gains=total_gains,
                total_losses=total_losses
            )

            self.db.add(summary)
            self.db.commit()

            logger.info(f"Stored {len(holdings)} holdings and portfolio summary")

            return {
                "holdings_count": len(holdings),
                "total_value": total_value,
                "total_pnl": total_pnl,
                "total_day_change": total_day_change,
                "gainers": gainers,
                "losers": losers
            }

        except Exception as e:
            logger.error(f"Failed to fetch and store holdings: {e}")
            self.db.rollback()
            raise

    def get_latest_summary(self) -> PortfolioSummary:
        return self.db.query(PortfolioSummary).order_by(PortfolioSummary.timestamp.desc()).first()

    def get_holdings_history(self, symbol: str = None, limit: int = 100) -> List[PortfolioSnapshot]:
        if symbol:
            # For specific symbol, return all history
            query = self.db.query(PortfolioSnapshot).filter(PortfolioSnapshot.tradingsymbol == symbol)
            return query.order_by(PortfolioSnapshot.timestamp.desc()).limit(limit).all()
        else:
            # For general holdings view, return only the latest entry for each stock
            from sqlalchemy import func

            # Subquery to get the latest timestamp for each stock
            latest_timestamps = (
                self.db.query(
                    PortfolioSnapshot.tradingsymbol,
                    func.max(PortfolioSnapshot.timestamp).label('latest_timestamp')
                )
                .group_by(PortfolioSnapshot.tradingsymbol)
                .subquery()
            )

            # Join with original table to get full records for latest timestamps
            latest_holdings = (
                self.db.query(PortfolioSnapshot)
                .join(
                    latest_timestamps,
                    (PortfolioSnapshot.tradingsymbol == latest_timestamps.c.tradingsymbol) &
                    (PortfolioSnapshot.timestamp == latest_timestamps.c.latest_timestamp)
                )
                .order_by(PortfolioSnapshot.tradingsymbol)
                .all()
            )

            return latest_holdings

    def get_portfolio_performance(self, days: int = 30) -> Dict:
        summaries = (
            self.db.query(PortfolioSummary)
            .order_by(PortfolioSummary.timestamp.asc())  # Order ascending for time series
            .limit(days * 48)  # Assuming 30-min intervals, 48 per day
            .all()
        )

        if not summaries:
            return {"error": "No data available"}

        # Get the latest summary for current stats
        latest = (
            self.db.query(PortfolioSummary)
            .order_by(PortfolioSummary.timestamp.desc())
            .first()
        )

        if not latest:
            return {"error": "No data available"}

        oldest = summaries[0] if summaries else latest

        total_return = ((latest.total_value - oldest.total_value) / oldest.total_value) * 100 if oldest.total_value > 0 else 0

        # Format time series data for charts
        time_series = []
        for summary in summaries:
            time_series.append({
                "timestamp": summary.timestamp.isoformat(),
                "total_value": summary.total_value,
                "total_pnl": summary.total_pnl,
                "day_change": summary.total_day_change
            })

        return {
            "current_value": latest.total_value,
            "current_pnl": latest.total_pnl,
            "current_day_change": latest.total_day_change,
            "period_return_percentage": total_return,
            "data_points": len(summaries),
            "gainers": latest.number_of_gainers,
            "losers": latest.number_of_losers,
            "total_holdings": latest.number_of_holdings,
            "time_series": time_series
        }