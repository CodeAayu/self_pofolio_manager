# Portfolio Manager & Alert System

A Python-based portfolio manager for Zerodha accounts with real-time monitoring, sound alerts, and performance tracking dashboard.

## Features

- **Real-time Portfolio Tracking**: Polls Zerodha API every 30 minutes during trading hours
- **Sound Alerts**: Local system sound notifications for price and portfolio alerts
- **Interactive Dashboard**: Web-based dashboard with charts and performance metrics
- **Price Alerts**: Set custom price alerts (above/below) for any stock
- **Portfolio Alerts**: Automatic alerts for significant portfolio changes
- **Historical Data**: Local database storage of portfolio snapshots
- **Performance Analytics**: Track portfolio performance over time

## Setup Instructions

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure API Keys

1. Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```

2. Edit `.env` and add your Zerodha API credentials:
```env
ZERODHA_API_KEY=your_api_key_here
ZERODHA_API_SECRET=your_api_secret_here
```

### 3. Get Zerodha API Access

1. Sign up for Kite Connect API at https://developers.kite.trade/
2. Get your API key and secret
3. The app will guide you through the OAuth flow on first run

### 4. Run the Application

```bash
python main.py
```

The application will start on `http://localhost:8000`

## Usage

### Initial Setup

1. Start the application
2. Visit `http://localhost:8000`
3. If not authenticated, the system will show disconnected status
4. Use the Zerodha login flow to authenticate (check logs for login URL)

### Dashboard Features

- **Portfolio Summary**: Real-time portfolio value, P&L, and day changes
- **Performance Charts**: Historical portfolio performance visualization
- **Holdings Table**: Detailed view of all holdings with timestamps
- **Alert Management**: Create, view, and manage price alerts
- **Manual Polling**: Force immediate portfolio data refresh

### Setting Up Alerts

1. Click "Add Alert" on the dashboard
2. Enter stock symbol (e.g., "RELIANCE", "TCS")
3. Choose alert type (above/below target price)
4. Set target price
5. Optionally add a custom message

### Sound Alerts

The system plays different sounds for:
- **Price Alerts**: When target price is reached
- **Portfolio Alerts**: Significant portfolio changes (>5%)
- **System Alerts**: All holdings green/red

Sound files are automatically created in `static/` directory.

## Configuration

Edit `.env` file to customize:

```env
# Trading hours (24-hour format)
TRADING_START_HOUR=9
TRADING_END_HOUR=15

# Polling frequency (minutes)
POLLING_INTERVAL_MINUTES=30

# Sound settings
ALERT_SOUND_ENABLED=true
ALERT_SOUND_FILE=static/alert.wav
```

## API Endpoints

### Portfolio
- `GET /api/portfolio/summary` - Current portfolio summary
- `GET /api/portfolio/performance?days=30` - Performance metrics
- `GET /api/portfolio/holdings/history` - Holdings history
- `POST /api/portfolio/poll` - Manual data refresh

### Alerts
- `GET /api/alerts/price-alerts` - Active alerts
- `POST /api/alerts/price-alerts` - Create new alert
- `PUT /api/alerts/price-alerts/{id}/disable` - Disable alert
- `DELETE /api/alerts/price-alerts/{id}` - Delete alert

### Authentication
- `GET /api/auth/login-url` - Get Zerodha login URL
- `POST /api/auth/session` - Generate session from request token

## Project Structure

```
portfolio_manager/
├── app/
│   ├── api/          # FastAPI route handlers
│   ├── core/         # Configuration and database
│   ├── models/       # SQLAlchemy models
│   ├── services/     # Business logic services
│   ├── alerts/       # Alert system and sound management
│   └── utils/        # Utility functions
├── static/           # CSS, JS, and sound files
├── templates/        # HTML templates
├── config/           # Configuration files
└── main.py          # Application entry point
```

## Troubleshooting

### Common Issues

1. **Authentication Failed**
   - Check API key and secret in `.env`
   - Ensure you have active Kite Connect subscription
   - Follow the login URL in console logs

2. **No Sound Alerts**
   - Check `ALERT_SOUND_ENABLED=true` in `.env`
   - Ensure pygame is installed correctly
   - On macOS, system sounds should work as fallback

3. **Database Issues**
   - Delete `portfolio.db` file to reset database
   - Check write permissions in current directory

4. **Polling Not Working**
   - Verify trading hours configuration
   - Check logs for API errors
   - Ensure you're authenticated

### Logs

Application logs are printed to console with INFO level. Check for:
- Authentication status
- Polling success/failure
- Alert triggers
- API errors

## Security Notes

- Never commit `.env` file to version control
- API keys are stored locally only
- No external data transmission except to Zerodha API
- All data stored in local SQLite database

## Limitations

- Requires active Kite Connect subscription (₹500/month for live data)
- Only works during market hours for live data
- Sound alerts are system-dependent
- Single user application (no multi-user support)

## Contributing

1. Fork the repository
2. Create feature branch
3. Make changes
4. Test thoroughly
5. Submit pull request

## License

This project is for educational purposes. Ensure compliance with Zerodha API terms of service.