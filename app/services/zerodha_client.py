from kiteconnect import KiteConnect
from typing import Dict, List, Optional
import logging
import os
from datetime import datetime, timedelta
import json
from app.core.config import settings

logger = logging.getLogger(__name__)

class ZerodhaClient:
    def __init__(self):
        self.kite = None
        self.auth_file = ".zerodha_auth.json"
        self._initialize_client()

    def _initialize_client(self):
        try:
            self.kite = KiteConnect(api_key=settings.zerodha_api_key)

            # Try to load saved auth first
            if self._load_saved_auth():
                logger.info("Zerodha client initialized with saved auth")
            elif settings.zerodha_access_token:
                self.kite.set_access_token(settings.zerodha_access_token)
                logger.info("Zerodha client initialized with config access token")
            else:
                logger.warning("No access token found. Authentication required.")
        except Exception as e:
            logger.error(f"Failed to initialize Zerodha client: {e}")
            raise

    def _load_saved_auth(self) -> bool:
        """Load saved authentication if valid"""
        try:
            if not os.path.exists(self.auth_file):
                return False

            with open(self.auth_file, 'r') as f:
                auth_data = json.load(f)

            # Check if token is expired (Zerodha tokens expire at 7:30 AM IST daily)
            if self._is_token_expired(auth_data.get('login_time')):
                logger.info("Saved token has expired, removing auth file")
                os.remove(self.auth_file)
                return False

            access_token = auth_data.get('access_token')
            if access_token:
                self.kite.set_access_token(access_token)
                # Verify token is still valid by making a test call
                try:
                    self.kite.profile()
                    logger.info(f"Restored valid session for user: {auth_data.get('user_name', 'Unknown')}")
                    return True
                except Exception as e:
                    logger.warning(f"Saved token is invalid: {e}")
                    os.remove(self.auth_file)
                    return False

        except Exception as e:
            logger.error(f"Failed to load saved auth: {e}")
            if os.path.exists(self.auth_file):
                os.remove(self.auth_file)
            return False

        return False

    def _is_token_expired(self, login_time_str: str) -> bool:
        """Check if token is expired (Zerodha tokens expire daily at 7:30 AM IST).

        If the user logged in at or after 07:30, the token expires the next day at 07:30.
        If the user logged in before 07:30, it expires the same day at 07:30.
        """
        if not login_time_str:
            return True

        try:
            login_time = datetime.fromisoformat(login_time_str)
            now = datetime.now()

            # compute base expiry on the login date
            next_expiry = login_time.replace(hour=7, minute=30, second=0, microsecond=0)

            # if login time is at or after 07:30, expiry is next day's 07:30
            if (login_time.hour, login_time.minute) >= (7, 30):
                next_expiry += timedelta(days=1)

            return now >= next_expiry

        except Exception as e:
            logger.error(f"Error checking token expiry: {e}")
            return True

    def _save_auth(self, session_data: Dict):
        """Save authentication data to file"""
        try:
            auth_data = {
                'access_token': session_data.get('access_token'),
                'user_name': session_data.get('user_name'),
                'user_id': session_data.get('user_id'),
                'login_time': datetime.now().isoformat(),
                'api_key': settings.zerodha_api_key
            }

            with open(self.auth_file, 'w') as f:
                json.dump(auth_data, f, indent=2)

            # Make file readable only by owner for security
            os.chmod(self.auth_file, 0o600)
            logger.info("Authentication data saved securely")

        except Exception as e:
            logger.error(f"Failed to save auth data: {e}")

    def generate_session(self, request_token: str) -> Dict:
        try:
            data = self.kite.generate_session(
                request_token,
                api_secret=settings.zerodha_api_secret
            )
            self.kite.set_access_token(data["access_token"])

            # Save authentication data
            self._save_auth(data)

            logger.info("Session generated and saved successfully")
            return data
        except Exception as e:
            logger.error(f"Failed to generate session: {e}")
            raise

    def get_login_url(self) -> str:
        return self.kite.login_url()

    def get_holdings(self) -> List[Dict]:
        try:
            holdings = self.kite.holdings()
            logger.info(f"Retrieved {len(holdings)} holdings")
            return holdings
        except Exception as e:
            logger.error(f"Failed to get holdings: {e}")
            raise

    def get_positions(self) -> Dict:
        try:
            positions = self.kite.positions()
            logger.info("Retrieved positions")
            return positions
        except Exception as e:
            logger.error(f"Failed to get positions: {e}")
            raise

    def get_margins(self) -> Dict:
        try:
            margins = self.kite.margins()
            logger.info("Retrieved margins")
            return margins
        except Exception as e:
            logger.error(f"Failed to get margins: {e}")
            raise

    def get_quote(self, instruments: List[str]) -> Dict:
        try:
            quotes = self.kite.quote(instruments)
            logger.info(f"Retrieved quotes for {len(instruments)} instruments")
            return quotes
        except Exception as e:
            logger.error(f"Failed to get quotes: {e}")
            raise

    def get_ltp(self, instruments: List[str]) -> Dict:
        try:
            ltp = self.kite.ltp(instruments)
            logger.info(f"Retrieved LTP for {len(instruments)} instruments")
            return ltp
        except Exception as e:
            msg = str(e)
            logger.error(f"Failed to get LTP: {msg}")
            # Graceful degrade on permission issues: return empty dict so callers can fallback
            if "Insufficient permission" in msg or "Permission" in msg:
                return {}
            raise

    def get_market_indices(self) -> Dict:
        """Get current data for major market indices (SENSEX, NIFTY50, NIFTY BANK)"""
        try:
            # Define the market indices we want to track
            indices = [
                "BSE:SENSEX",
                "NSE:NIFTY 50",
                "NSE:NIFTY BANK"
            ]

            # Fetch quote data for all indices
            quotes = self.kite.quote(indices)
            logger.info(f"Retrieved market indices data for {len(quotes)} indices")

            # Process and format the data for frontend consumption
            processed_indices = {}

            for instrument, data in quotes.items():
                # Parse the instrument name for display
                exchange, symbol = instrument.split(':')
                display_name = symbol

                # Format the display name
                if symbol == "SENSEX":
                    display_name = "BSE SENSEX"
                elif symbol == "NIFTY 50":
                    display_name = "NIFTY 50"
                elif symbol == "NIFTY BANK":
                    display_name = "NIFTY BANK"

                processed_indices[instrument] = {
                    "name": display_name,
                    "exchange": exchange,
                    "symbol": symbol,
                    "last_price": data.get("last_price", 0),
                    "net_change": data.get("net_change", 0),
                    "net_change_percentage": round((data.get("net_change", 0) / data.get("last_price", 1)) * 100, 2) if data.get("last_price") else 0,
                    "ohlc": data.get("ohlc", {}),
                    "volume": data.get("volume", 0),
                    "timestamp": data.get("timestamp")
                }

            return processed_indices

        except Exception as e:
            msg = str(e)
            logger.error(f"Failed to get market indices: {msg}")

            # Handle permission errors gracefully - Zerodha API may not have market data access
            if "Insufficient permission" in msg or "Permission" in msg or "not allowed" in msg:
                logger.warning("Market data access not available with current Zerodha permissions")
                return self._get_fallback_market_data()

            # Return empty dict on other failures to avoid breaking the dashboard
            return {}

    def _get_fallback_market_data(self) -> Dict:
        """Provide fallback market data when Zerodha API access is not available"""
        try:
            # Try to get basic market data using LTP if quote doesn't work
            # This is a more limited approach but may work with basic permissions
            indices = [
                "BSE:SENSEX",
                "NSE:NIFTY 50",
                "NSE:NIFTY BANK"
            ]

            try:
                # Try LTP first (requires fewer permissions)
                ltp_data = self.kite.ltp(indices)
                logger.info(f"Retrieved LTP data for {len(ltp_data)} indices")

                processed_indices = {}
                for instrument, data in ltp_data.items():
                    exchange, symbol = instrument.split(':')
                    display_name = symbol

                    if symbol == "SENSEX":
                        display_name = "BSE SENSEX"
                    elif symbol == "NIFTY 50":
                        display_name = "NIFTY 50"
                    elif symbol == "NIFTY BANK":
                        display_name = "NIFTY BANK"

                    processed_indices[instrument] = {
                        "name": display_name,
                        "exchange": exchange,
                        "symbol": symbol,
                        "last_price": data.get("last_price", 0),
                        "net_change": 0,  # Not available in LTP
                        "net_change_percentage": 0,  # Not available in LTP
                        "ohlc": {},  # Not available in LTP
                        "volume": 0,  # Not available in LTP
                        "timestamp": None,
                        "limited_data": True  # Flag to indicate limited data
                    }

                return processed_indices

            except Exception as ltp_error:
                logger.warning(f"LTP fallback also failed: {ltp_error}")
                # Try web scraping or public API as final fallback
                return self._get_public_market_data()

        except Exception as e:
            logger.error(f"Fallback market data failed: {e}")
            return {}

    def _get_public_market_data(self) -> Dict:
        """Get market data from Yahoo Finance API (free alternative)"""
        try:
            import requests
            from datetime import datetime
            logger.info("Fetching market data from Yahoo Finance API")

            # Yahoo Finance symbol mappings for Indian indices
            yahoo_symbols = {
                "^BSESN": {"name": "BSE SENSEX", "exchange": "BSE", "symbol": "SENSEX", "key": "BSE:SENSEX"},
                "^NSEI": {"name": "NIFTY 50", "exchange": "NSE", "symbol": "NIFTY 50", "key": "NSE:NIFTY 50"},
                "^NSEBANK": {"name": "NIFTY BANK", "exchange": "NSE", "symbol": "NIFTY BANK", "key": "NSE:NIFTY BANK"}
            }

            public_indices = {}

            for yahoo_symbol, info in yahoo_symbols.items():
                try:
                    # Yahoo Finance API endpoint
                    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_symbol}"

                    headers = {
                        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
                    }

                    response = requests.get(url, headers=headers, timeout=10)
                    response.raise_for_status()

                    data = response.json()

                    if data.get('chart') and data['chart'].get('result'):
                        result = data['chart']['result'][0]
                        meta = result.get('meta', {})

                        current_price = meta.get('regularMarketPrice', 0)
                        previous_close = meta.get('previousClose', current_price)

                        # Calculate change
                        net_change = current_price - previous_close
                        net_change_percentage = (net_change / previous_close * 100) if previous_close else 0

                        public_indices[info['key']] = {
                            "name": info['name'],
                            "exchange": info['exchange'],
                            "symbol": info['symbol'],
                            "last_price": round(current_price, 2),
                            "net_change": round(net_change, 2),
                            "net_change_percentage": round(net_change_percentage, 2),
                            "ohlc": {
                                "open": meta.get('regularMarketOpen', 0),
                                "high": meta.get('regularMarketDayHigh', 0),
                                "low": meta.get('regularMarketDayLow', 0),
                                "close": current_price
                            },
                            "volume": meta.get('regularMarketVolume', 0),
                            "timestamp": datetime.now(),
                            "limited_data": False,  # Yahoo provides good data
                            "data_source": "yahoo_finance"
                        }

                        logger.info(f"Retrieved {info['name']}: ₹{current_price} ({net_change:+.2f}, {net_change_percentage:+.2f}%)")

                except requests.RequestException as e:
                    logger.warning(f"Failed to fetch {info['name']} from Yahoo Finance: {e}")
                    # Add placeholder for this index
                    public_indices[info['key']] = {
                        "name": info['name'],
                        "exchange": info['exchange'],
                        "symbol": info['symbol'],
                        "last_price": 0,
                        "net_change": 0,
                        "net_change_percentage": 0,
                        "ohlc": {},
                        "volume": 0,
                        "timestamp": None,
                        "limited_data": True,
                        "data_source": "yahoo_finance",
                        "error": "Data fetch failed"
                    }
                except (KeyError, ValueError) as e:
                    logger.warning(f"Failed to parse {info['name']} data from Yahoo Finance: {e}")
                    # Add placeholder for this index
                    public_indices[info['key']] = {
                        "name": info['name'],
                        "exchange": info['exchange'],
                        "symbol": info['symbol'],
                        "last_price": 0,
                        "net_change": 0,
                        "net_change_percentage": 0,
                        "ohlc": {},
                        "volume": 0,
                        "timestamp": None,
                        "limited_data": True,
                        "data_source": "yahoo_finance",
                        "error": "Data parsing failed"
                    }

            logger.info(f"Successfully retrieved market data for {len([v for v in public_indices.values() if v['last_price'] > 0])} indices from Yahoo Finance")
            return public_indices

        except Exception as e:
            logger.error(f"Yahoo Finance market data fetch failed: {e}")
            # Return basic structure so UI doesn't break
            return {
                "BSE:SENSEX": {
                    "name": "BSE SENSEX",
                    "exchange": "BSE",
                    "symbol": "SENSEX",
                    "last_price": 0,
                    "net_change": 0,
                    "net_change_percentage": 0,
                    "ohlc": {},
                    "volume": 0,
                    "timestamp": None,
                    "limited_data": True,
                    "data_source": "fallback",
                    "error": "Service unavailable"
                },
                "NSE:NIFTY 50": {
                    "name": "NIFTY 50",
                    "exchange": "NSE",
                    "symbol": "NIFTY 50",
                    "last_price": 0,
                    "net_change": 0,
                    "net_change_percentage": 0,
                    "ohlc": {},
                    "volume": 0,
                    "timestamp": None,
                    "limited_data": True,
                    "data_source": "fallback",
                    "error": "Service unavailable"
                },
                "NSE:NIFTY BANK": {
                    "name": "NIFTY BANK",
                    "exchange": "NSE",
                    "symbol": "NIFTY BANK",
                    "last_price": 0,
                    "net_change": 0,
                    "net_change_percentage": 0,
                    "ohlc": {},
                    "volume": 0,
                    "timestamp": None,
                    "limited_data": True,
                    "data_source": "fallback",
                    "error": "Service unavailable"
                }
            }

    def get_auth_status(self) -> Dict:
        """Get current authentication status"""
        try:
            # If no token present, try to restore from saved auth lazily
            if not self.kite or not getattr(self.kite, 'access_token', None):
                logger.debug("No access token found, attempting to load saved auth")
                if not self._load_saved_auth():
                    logger.warning("No saved auth available, user needs to authenticate")
                    return {"authenticated": False, "message": "No access token"}

            logger.debug("Access token present, verifying with Zerodha API")

            # Try to get profile to verify token is valid
            try:
                profile = self.kite.profile()
                logger.info("Auth status verification successful via profile call")
            except Exception as profile_error:
                logger.warning(f"Profile call failed: {profile_error}")
                # If profile fails, try a lighter call like margins to check auth
                try:
                    self.kite.margins()
                    logger.info("Auth status verified via margins call")
                    profile = {}  # Empty profile since main call failed
                except Exception as margins_error:
                    logger.warning(f"Margins call also failed: {margins_error}")
                    # Both calls failed, but we have a token - check if it's a network issue
                    # by trying to load user info from saved auth
                    if os.path.exists(self.auth_file):
                        try:
                            with open(self.auth_file, 'r') as f:
                                auth_info = json.load(f)
                            if not self._is_token_expired(auth_info.get('login_time')):
                                logger.info("Token exists and not expired, treating as authenticated despite API errors")
                                return {
                                    "authenticated": True,
                                    "user_name": auth_info.get("user_name"),
                                    "user_id": auth_info.get("user_id"),
                                    "login_time": auth_info.get("login_time"),
                                    "expires_info": "Daily at 7:30 AM IST",
                                    "message": "Verified from saved auth (API temporarily unavailable)"
                                }
                        except Exception:
                            pass

                    # Token verification failed and no valid saved auth
                    logger.error("Authentication verification failed, token may be invalid")
                    return {"authenticated": False, "message": f"Token verification failed: {str(margins_error)}"}

            # Try to load saved auth info for additional details
            auth_info = {}
            if os.path.exists(self.auth_file):
                try:
                    with open(self.auth_file, 'r') as f:
                        auth_info = json.load(f)
                except Exception as e:
                    logger.warning(f"Failed to load saved auth info: {e}")

            result = {
                "authenticated": True,
                "user_name": profile.get("user_name") or auth_info.get("user_name"),
                "user_id": profile.get("user_id") or auth_info.get("user_id"),
                "email": profile.get("email"),
                "login_time": auth_info.get("login_time"),
                "expires_info": "Daily at 7:30 AM IST"
            }

            logger.debug(f"Auth status check successful: {result['user_name']} ({result['user_id']})")
            return result

        except Exception as e:
            logger.error(f"Unexpected error in auth status check: {e}")
            # Be permissive if an access token is present; treat transient errors as authenticated
            if self.kite and getattr(self.kite, 'access_token', None):
                logger.warning("Treating as authenticated due to presence of access token despite errors")
                return {"authenticated": True, "message": f"Verification unavailable: {str(e)}"}
            return {"authenticated": False, "message": f"Authentication invalid: {str(e)}"}

zerodha_client = ZerodhaClient()
