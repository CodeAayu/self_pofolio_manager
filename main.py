from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
import logging
from contextlib import asynccontextmanager

from app.core.database import engine, Base
from app.api import portfolio, alerts, auth
from app.services.scheduler import portfolio_scheduler
from app.alerts.sound_alerts import sound_alert_manager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Portfolio Manager...")

    Base.metadata.create_all(bind=engine)
    logger.info("Database tables created")

    sound_alert_manager.create_default_sound_files()

    portfolio_scheduler.start()
    logger.info("Scheduler started")

    yield

    portfolio_scheduler.stop()
    logger.info("Portfolio Manager shutdown complete")

app = FastAPI(
    title="Portfolio Manager",
    description="Zerodha Portfolio Manager and Alert System",
    version="1.0.0",
    lifespan=lifespan
)

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

app.include_router(portfolio.router, prefix="/api/portfolio", tags=["portfolio"])
app.include_router(alerts.router, prefix="/api/alerts", tags=["alerts"])
app.include_router(auth.router, prefix="/api/auth", tags=["auth"])

@app.get("/auth/callback")
async def auth_redirect(request_token: str):
    try:
        from app.services.zerodha_client import zerodha_client
        session_data = zerodha_client.generate_session(request_token)

        # Notify any open dashboard tabs and immediately return to the dashboard
        user = session_data.get('user_name', 'User')
        html = """
        <html>
            <head>
                <meta charset=\"utf-8\" />
                <meta http-equiv=\"refresh\" content=\"3;url=/\" />
                <title>Authentication Success</title>
            </head>
            <body style=\"font-family: Arial; text-align: center; padding: 50px;\">
                <h2>✅ Authentication Successful!</h2>
                <p>Welcome, {user}!</p>
                <p>Redirecting you back to your dashboard...</p>
                <script>
                    try {{
                        // Signal other tabs (if login opened in a new tab)
                        localStorage.setItem('zerodhaAuthed', '1');
                        if (window.opener) {{
                            window.opener.postMessage({{ type: 'ZERODHA_AUTH_SUCCESS' }}, '*');
                        }}
                    }} catch(e) {{}}
                    // Prefer JS redirect for speed; meta refresh is a backup
                    setTimeout(() => {{ window.location.replace('/'); }}, 800);
                </script>
            </body>
        </html>
        """.format(user=user)
        return html
    except Exception as e:
        html = """
        <html>
            <head><title>Authentication Failed</title></head>
            <body style=\"font-family: Arial; text-align: center; padding: 50px;\">
                <h2>❌ Authentication Failed</h2>
                <p>Error: {error}</p>
                <p>Please try again.</p>
            </body>
        </html>
        """.format(error=str(e))
        return html

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    return templates.TemplateResponse("dashboard.html", {"request": request})

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "scheduler_running": portfolio_scheduler.scheduler.running,
        "message": "Portfolio Manager is running"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
