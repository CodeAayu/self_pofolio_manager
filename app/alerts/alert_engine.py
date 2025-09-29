from sqlalchemy.orm import Session
from typing import List, Dict
import logging
from datetime import datetime
from app.models.portfolio import ist_now

from app.models.portfolio import PriceAlert, PortfolioSnapshot
from app.services.zerodha_client import zerodha_client
from app.alerts.sound_alerts import sound_alert_manager

logger = logging.getLogger(__name__)

class AlertEngine:
    def __init__(self, db: Session):
        self.db = db

    def create_price_alert(self, tradingsymbol: str, alert_type: str, target_price: float, message: str = None) -> PriceAlert:
        alert = PriceAlert(
            tradingsymbol=tradingsymbol,
            alert_type=alert_type,
            target_price=target_price,
            message=message or f"{tradingsymbol} {alert_type} {target_price}"
        )
        self.db.add(alert)
        self.db.commit()
        self.db.refresh(alert)
        logger.info(f"Created price alert: {tradingsymbol} {alert_type} {target_price}")
        return alert

    def check_price_alerts(self):
        """Check price alerts prioritizing local portfolio data first, then LTP as fallback.

        Returns the number of alerts triggered in this run.
        """
        triggered_count = 0
        active_alerts = self.db.query(PriceAlert).filter(
            PriceAlert.is_active == True,
            PriceAlert.is_triggered == False
        ).all()

        if not active_alerts:
            return 0

        symbols = list(set([alert.tradingsymbol for alert in active_alerts]))

        try:
            # 1) First try to get latest price from our own portfolio snapshots
            price_map: Dict[str, float] = {}
            for symbol in symbols:
                snap = (
                    self.db.query(PortfolioSnapshot)
                    .filter(PortfolioSnapshot.tradingsymbol == symbol)
                    .order_by(PortfolioSnapshot.timestamp.desc())
                    .first()
                )
                if snap:
                    price = snap.last_price or snap.close_price
                    if price is not None:
                        price_map[symbol] = price

            # 2) For symbols we don't have a local price, try LTP (NSE/BSE)
            missing = [s for s in symbols if s not in price_map]
            ltp_data = {}
            if missing:
                instruments = []
                for s in missing:
                    instruments.append(f"NSE:{s}")
                    instruments.append(f"BSE:{s}")
                ltp_data = zerodha_client.get_ltp(instruments)
                for s in missing:
                    key_nse = f"NSE:{s}"
                    key_bse = f"BSE:{s}"
                    data = ltp_data.get(key_nse) or ltp_data.get(key_bse)
                    if data and isinstance(data, dict) and 'last_price' in data:
                        price_map[s] = data['last_price']

            # 3) Evaluate alerts with available prices
            for alert in active_alerts:
                price = price_map.get(alert.tradingsymbol)
                if price is None:
                    continue

                alert.current_price = price
                triggered = False
                if alert.alert_type == "above" and price >= alert.target_price:
                    triggered = True
                elif alert.alert_type == "below" and price <= alert.target_price:
                    triggered = True

                if triggered:
                    self._trigger_alert(alert)
                    triggered_count += 1

            self.db.commit()

        except Exception as e:
            logger.error(f"Failed to check price alerts: {e}")

        return triggered_count

    def _trigger_alert(self, alert: PriceAlert):
        alert.is_triggered = True
        alert.triggered_at = ist_now()

        alert_message = f"PRICE ALERT: {alert.tradingsymbol} is {alert.alert_type} {alert.target_price} (Current: {alert.current_price})"
        logger.info(alert_message)

        sound_alert_manager.play_alert_sound("price_alert")

        print(f"\n🚨 {alert_message}")

    def check_portfolio_alerts(self, current_summary: Dict, previous_summary: Dict = None):
        try:
            if previous_summary:
                value_change_pct = ((current_summary['total_value'] - previous_summary['total_value']) / previous_summary['total_value']) * 100

                if abs(value_change_pct) > 5:  # 5% change threshold
                    direction = "increased" if value_change_pct > 0 else "decreased"
                    alert_message = f"PORTFOLIO ALERT: Portfolio value {direction} by {abs(value_change_pct):.2f}%"
                    logger.info(alert_message)
                    sound_alert_manager.play_alert_sound("portfolio_alert")
                    print(f"\n📊 {alert_message}")

            if current_summary['gainers'] == 0 and current_summary['total_holdings'] > 0:
                alert_message = "PORTFOLIO ALERT: All holdings are in red today!"
                logger.info(alert_message)
                sound_alert_manager.play_alert_sound("error")
                print(f"\n🔴 {alert_message}")

            elif current_summary['losers'] == 0 and current_summary['total_holdings'] > 0:
                alert_message = "PORTFOLIO ALERT: All holdings are in green today!"
                logger.info(alert_message)
                sound_alert_manager.play_alert_sound("portfolio_alert")
                print(f"\n🟢 {alert_message}")

        except Exception as e:
            logger.error(f"Failed to check portfolio alerts: {e}")

    def get_active_alerts(self) -> List[PriceAlert]:
        return self.db.query(PriceAlert).filter(PriceAlert.is_active == True).all()

    def get_triggered_alerts(self, limit: int = 50) -> List[PriceAlert]:
        return (
            self.db.query(PriceAlert)
            .filter(PriceAlert.is_triggered == True)
            .order_by(PriceAlert.triggered_at.desc())
            .limit(limit)
            .all()
        )

    def disable_alert(self, alert_id: int) -> bool:
        alert = self.db.query(PriceAlert).filter(PriceAlert.id == alert_id).first()
        if alert:
            alert.is_active = False
            self.db.commit()
            logger.info(f"Disabled alert {alert_id}")
            return True
        return False

    def delete_alert(self, alert_id: int) -> bool:
        alert = self.db.query(PriceAlert).filter(PriceAlert.id == alert_id).first()
        if alert:
            self.db.delete(alert)
            self.db.commit()
            logger.info(f"Deleted alert {alert_id}")
            return True
        return False
