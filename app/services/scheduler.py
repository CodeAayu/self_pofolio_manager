from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
import logging
from datetime import datetime, time
from zoneinfo import ZoneInfo
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.config import settings
from app.services.portfolio_service import PortfolioService
from app.alerts.alert_engine import AlertEngine

logger = logging.getLogger(__name__)

class PortfolioScheduler:
    def __init__(self):
        # Ensure scheduler runs on India Standard Time so hour windows match trading hours
        self.tz = ZoneInfo("Asia/Kolkata")
        self.scheduler = AsyncIOScheduler(timezone=self.tz)
        self.previous_summary = None

    def start(self):
        self._schedule_portfolio_polling()
        self._schedule_alert_checking()

        self.scheduler.start()
        logger.info("Portfolio scheduler started")

    def stop(self):
        self.scheduler.shutdown()
        logger.info("Portfolio scheduler stopped")

    def _schedule_portfolio_polling(self):
        interval = settings.polling_interval_minutes

        self.scheduler.add_job(
            func=self._poll_portfolio_data,
            trigger=CronTrigger(
                hour=f"{settings.trading_start_hour}-{settings.trading_end_hour}",
                minute=f"*/{interval}",
                day_of_week="mon-fri"
            ),
            id="portfolio_polling",
            name="Portfolio Data Polling",
            replace_existing=True
        )

        logger.info(f"Scheduled portfolio polling every {interval} minutes during trading hours")

    def _schedule_alert_checking(self):
        self.scheduler.add_job(
            func=self._check_alerts,
            trigger=CronTrigger(
                hour=f"{settings.trading_start_hour}-{settings.trading_end_hour}",
                minute="*/5",
                day_of_week="mon-fri"
            ),
            id="alert_checking",
            name="Alert Checking",
            replace_existing=True
        )

        logger.info("Scheduled alert checking every 5 minutes during trading hours")

    async def _poll_portfolio_data(self):
        db = SessionLocal()
        try:
            logger.info("Starting portfolio data polling...")

            portfolio_service = PortfolioService(db)
            alert_engine = AlertEngine(db)

            current_summary = portfolio_service.fetch_and_store_holdings()

            if self.previous_summary:
                alert_engine.check_portfolio_alerts(current_summary, self.previous_summary)

            self.previous_summary = current_summary

            logger.info(f"Portfolio polling completed. Holdings: {current_summary['holdings_count']}, Value: {current_summary['total_value']:.2f}")

        except Exception as e:
            logger.error(f"Portfolio polling failed: {e}")
        finally:
            db.close()

    async def _check_alerts(self):
        db = SessionLocal()
        try:
            alert_engine = AlertEngine(db)
            alert_engine.check_price_alerts()

        except Exception as e:
            logger.error(f"Alert checking failed: {e}")
        finally:
            db.close()

    def force_poll_now(self):
        try:
            self.scheduler.add_job(
                func=self._poll_portfolio_data,
                id="manual_poll",
                name="Manual Portfolio Poll",
                replace_existing=True
            )
            logger.info("Manual portfolio poll triggered")
        except Exception as e:
            logger.error(f"Failed to schedule manual poll: {e}")
            # If scheduler fails, run directly
            import asyncio
            asyncio.create_task(self._poll_portfolio_data())

    def is_trading_hours(self) -> bool:
        now = datetime.now(self.tz).time()
        start_time = time(settings.trading_start_hour, 0)
        end_time = time(settings.trading_end_hour, 30)

        weekday = datetime.now(self.tz).weekday()
        is_weekday = weekday < 5  # Monday=0, Friday=4

        return is_weekday and start_time <= now <= end_time

portfolio_scheduler = PortfolioScheduler()
