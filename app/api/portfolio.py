from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from typing import List, Dict, Optional
import logging
import subprocess
import json
import uuid
import asyncio
import os
from datetime import datetime
from pydantic import BaseModel

from app.core.database import get_db
from app.services.portfolio_service import PortfolioService
from app.alerts.alert_engine import AlertEngine
from app.services.scheduler import portfolio_scheduler
from app.services.zerodha_client import zerodha_client
from app.services.log_streaming import log_stream_manager, create_log_stream

logger = logging.getLogger(__name__)
router = APIRouter()

class StockAnalysisRequest(BaseModel):
    symbol: str

@router.get("/summary")
async def get_portfolio_summary(db: Session = Depends(get_db)):
    try:
        portfolio_service = PortfolioService(db)
        summary = portfolio_service.get_latest_summary()

        if not summary:
            raise HTTPException(status_code=404, detail="No portfolio data found")

        return {
            "timestamp": summary.timestamp,
            "total_value": summary.total_value,
            "total_pnl": summary.total_pnl,
            "total_day_change": summary.total_day_change,
            "total_day_change_percentage": summary.total_day_change_percentage,
            "number_of_holdings": summary.number_of_holdings,
            "number_of_gainers": summary.number_of_gainers,
            "number_of_losers": summary.number_of_losers,
            "total_gains": summary.total_gains or 0.0,
            "total_losses": summary.total_losses or 0.0
        }
    except Exception as e:
        logger.error(f"Failed to get portfolio summary: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/performance")
async def get_portfolio_performance(days: int = 30, db: Session = Depends(get_db)):
    try:
        portfolio_service = PortfolioService(db)
        performance = portfolio_service.get_portfolio_performance(days)
        return performance
    except Exception as e:
        logger.error(f"Failed to get portfolio performance: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/holdings/history")
async def get_holdings_history(symbol: str = None, limit: int = 100, db: Session = Depends(get_db)):
    try:
        portfolio_service = PortfolioService(db)
        history = portfolio_service.get_holdings_history(symbol, limit)

        return [
            {
                "timestamp": holding.timestamp,
                "tradingsymbol": holding.tradingsymbol,
                "exchange": holding.exchange,
                "quantity": holding.quantity,
                "average_price": holding.average_price,
                "last_price": holding.last_price,
                "pnl": holding.pnl,
                "day_change": holding.day_change,
                "day_change_percentage": holding.day_change_percentage
            }
            for holding in history
        ]
    except Exception as e:
        logger.error(f"Failed to get holdings history: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/poll")
async def manual_poll(force: bool = False):
    try:
        if not portfolio_scheduler.is_trading_hours() and not force:
            # Allow force polling outside trading hours for testing
            portfolio_scheduler.force_poll_now()
            return {"message": "Manual poll triggered outside trading hours (forced)", "status": "scheduled"}

        portfolio_scheduler.force_poll_now()
        return {"message": "Manual portfolio poll triggered", "status": "success"}
    except Exception as e:
        logger.error(f"Failed to trigger manual poll: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/fetch-now")
async def fetch_portfolio_now(db: Session = Depends(get_db)):
    try:
        from app.services.portfolio_service import PortfolioService
        portfolio_service = PortfolioService(db)

        result = portfolio_service.fetch_and_store_holdings()
        logger.info(f"Manual portfolio fetch completed: {result}")

        return {
            "message": "Portfolio data fetched successfully",
            "data": result
        }
    except Exception as e:
        logger.error(f"Failed to fetch portfolio data: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/status")
async def get_system_status():
    try:
        is_trading_hours = portfolio_scheduler.is_trading_hours()
        from app.services.zerodha_client import zerodha_client as zc
        auth_status = zc.get_auth_status()

        return {
            "is_trading_hours": is_trading_hours,
            "scheduler_running": portfolio_scheduler.scheduler.running,
            "zerodha_connected": bool(auth_status.get("authenticated")),
            "access_token_set": bool(getattr(zerodha_client.kite, 'access_token', None)) if zerodha_client.kite else False
        }
    except Exception as e:
        logger.error(f"Failed to get system status: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/market-indices")
async def get_market_indices():
    """Get current data for major market indices (SENSEX, NIFTY50, NIFTY BANK)"""
    try:
        indices_data = zerodha_client.get_market_indices()
        logger.info(f"Retrieved market indices data for {len(indices_data)} indices")

        return {
            "timestamp": datetime.now(),
            "indices": indices_data,
            "count": len(indices_data)
        }
    except Exception as e:
        logger.error(f"Failed to get market indices: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch market indices data")

@router.get("/stock-analysis/stream/{stream_id}")
async def stream_analysis_logs(stream_id: str, request: Request):
    """Stream real-time logs for stock analysis"""
    return await create_log_stream(request, stream_id)

@router.post("/stock-analysis")
async def analyze_stock(request: StockAnalysisRequest, db: Session = Depends(get_db)):
    """
    Comprehensive stock analysis using AI pipeline:
    1. Gemini for web research
    2. Codex for deep analysis
    3. Claude for final summary and recommendation

    Returns a stream_id that can be used to follow logs in real-time
    """
    try:
        symbol = request.symbol.upper()
        stream_id = str(uuid.uuid4())

        # Create the log stream
        log_stream_manager.create_stream(stream_id)

        # Start analysis in background
        asyncio.create_task(run_stock_analysis_with_streaming(symbol, stream_id, db))

        return {
            "symbol": symbol,
            "stream_id": stream_id,
            "message": "Analysis started. Use the stream_id to follow logs in real-time.",
            "stream_url": f"/api/portfolio/stock-analysis/stream/{stream_id}"
        }

    except Exception as e:
        logger.error(f"Failed to start stock analysis for {request.symbol}: {e}")
        raise HTTPException(status_code=500, detail=f"Analysis failed to start: {str(e)}")

async def run_stock_analysis_with_streaming(symbol: str, stream_id: str, db: Session):
    """Run the complete stock analysis with streaming logs"""
    try:
        await log_stream_manager.send_log(stream_id, "INFO", f"Starting comprehensive analysis for {symbol}", "initialization")

        # Get current stock info from portfolio
        portfolio_service = PortfolioService(db)
        holdings = portfolio_service.get_holdings_history(symbol=symbol, limit=1)

        stock_info = {}
        if holdings:
            holding = holdings[0]
            stock_info = {
                "current_price": holding.last_price,
                "day_change": holding.day_change,
                "day_change_percentage": holding.day_change_percentage,
                "volume": holding.quantity,
                "pnl": holding.pnl
            }
            await log_stream_manager.send_log(stream_id, "INFO", f"Retrieved portfolio data: Price ₹{holding.last_price}, P&L ₹{holding.pnl}", "portfolio_data")
        else:
            await log_stream_manager.send_log(stream_id, "WARN", f"No portfolio data found for {symbol}", "portfolio_data")

        # Step 1: Gemini web research + direct recommendation
        await log_stream_manager.send_log(stream_id, "INFO", "Starting Gemini market analysis and recommendation...", "gemini_research")
        gemini_research = await run_gemini_research_with_streaming(symbol, stream_id, current_price=stock_info.get("current_price"))

        # Try to parse structured response from Gemini (robust double-parse if needed)
        analysis_markdown, recommendation = parse_gemini_analysis_output(gemini_research)

        if recommendation is None:
            recommendation = generate_recommendation(analysis_markdown, "", stock_info)

        # Final result
        result = {
            "symbol": symbol,
            "stock_info": stock_info,
            "gemini_research": analysis_markdown,
            "recommendation": recommendation,
            "analysis_timestamp": "2024-01-01T00:00:00"  # Fixed timestamp for now
        }

        # Emit structured final result before completing the stream
        await log_stream_manager.send_log(stream_id, "RESULT", "final", "result", data=result)
        await log_stream_manager.send_log(stream_id, "INFO", f"Analysis completed successfully. Recommendation: {recommendation.get('action', 'N/A')}", "completion")
        await log_stream_manager.complete_stream(stream_id)

    except Exception as e:
        error_msg = f"Analysis failed: {str(e)}"
        logger.error(f"Failed to analyze stock {symbol}: {e}")
        await log_stream_manager.error_stream(stream_id, error_msg)

async def run_gemini_research_with_streaming(symbol: str, stream_id: str, current_price: Optional[float] = None) -> str:
    """Run Gemini CLI for web research about the stock with streaming logs"""
    try:
        # Construct the Gemini research prompt
        cp = f"₹{current_price}" if current_price is not None else "current market price"
        prompt = f"""You are an equity research assistant.
Analyze the Indian stock {symbol} using fresh, reliable web sources and return a single JSON object with the following exact structure:
{{
  "analysis_markdown": "<comprehensive market analysis in markdown>",
  "recommendation": {{
    "action": "BUY|SELL|HOLD",
    "summary": "<1-2 sentence rationale at current price>",
    "confidence": "High|Medium|Low"
  }}
}}

Strict requirements:
- Output only the JSON object, with no surrounding text.
- The "analysis_markdown" MUST be a readable markdown document with headings and bullet points, but MUST NOT contain any explicit Buy/Sell/Hold verdict. Any decision belongs only in the "recommendation" object.
- The recommendation must be consistent with the analysis; ensure there is no contradiction between the two.

Context and scope:
- Consider current price as {cp} when giving the recommendation.
- Cover company overview, recent financials and earnings, sentiment and recent news, technical snapshot (trend, support/resistance, MAs, momentum), valuation context (P/E vs industry, P/B), key risks and catalysts.
- Be specific and concise."""

        await log_stream_manager.send_log(stream_id, "INFO", f"Executing Gemini research command for {symbol}...", "gemini_research")

        # Run Gemini CLI command with streaming output
        cmd = ["gemini", "-p", prompt]
        result = await run_subprocess_with_streaming(cmd, stream_id, "gemini_research", timeout=120)

        if result.returncode != 0:
            error_msg = f"Gemini research failed: {result.stderr}"
            await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "gemini_research")
            raise Exception(error_msg)

        await log_stream_manager.send_log(stream_id, "INFO", "Gemini research completed successfully", "gemini_research")
        return result.stdout.strip()

    except subprocess.TimeoutExpired:
        error_msg = "Gemini research timed out"
        await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "gemini_research")
        raise Exception(error_msg)
    except FileNotFoundError:
        error_msg = "Gemini CLI not found. Please ensure it's installed and in PATH"
        await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "gemini_research")
        raise Exception(error_msg)
    except Exception as e:
        error_msg = f"Gemini research error: {str(e)}"
        await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "gemini_research")
        raise Exception(error_msg)

class ProcessResult:
    def __init__(self, returncode: int, stdout: str, stderr: str):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr

async def run_subprocess_with_streaming(cmd, stream_id: str, step: str, timeout: int = 120) -> ProcessResult:
    """Run a subprocess and stream stdout/stderr lines to the client. Returns aggregated output."""
    try:
        env = os.environ.copy()
        env.update({
            "TERM": "dumb",
            "NO_COLOR": "1",
            "FORCE_COLOR": "0",
            "CLICOLOR": "0",
            "CI": "1",
        })

        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            stdin=asyncio.subprocess.DEVNULL,
            env=env
        )

        stdout_lines = []
        stderr_lines = []

        async def read_stream(stream, collector, level: str):
            while True:
                line = await stream.readline()
                if not line:
                    break
                text = line.decode(errors="ignore").rstrip()
                collector.append(text)
                # Send each line as it arrives
                await log_stream_manager.send_log(stream_id, level, text, step)

        # Read stdout and stderr concurrently with timeout
        try:
            await asyncio.wait_for(
                asyncio.gather(
                    read_stream(process.stdout, stdout_lines, "INFO"),
                    read_stream(process.stderr, stderr_lines, "WARN"),
                ),
                timeout=timeout
            )
        except asyncio.TimeoutError:
            process.kill()
            await log_stream_manager.send_log(stream_id, "ERROR", f"Command timed out after {timeout}s", step)
            raise subprocess.TimeoutExpired(cmd, timeout)

        returncode = await process.wait()

        return ProcessResult(returncode=returncode, stdout="\n".join(stdout_lines), stderr="\n".join(stderr_lines))

    except FileNotFoundError:
        await log_stream_manager.send_log(stream_id, "ERROR", f"Command not found: {cmd[0]}", step)
        raise
    except Exception as e:
        await log_stream_manager.send_log(stream_id, "ERROR", f"Subprocess error: {str(e)}", step)
        raise

def parse_gemini_analysis_output(raw_text: str) -> tuple[str, Optional[Dict]]:
    """Parse Gemini output aiming for {analysis_markdown, recommendation}. Handles double-encoded JSON.

    Returns (analysis_markdown, recommendation_dict_or_None)
    """
    # Default fallback
    analysis_markdown = raw_text.strip()
    recommendation = None

    def normalize_action(a: str) -> str:
        a = (a or '').strip().upper()
        return a if a in {"BUY", "SELL", "HOLD"} else "HOLD"

    logger.info(f"Parsing Gemini output - raw text length: {len(raw_text)}")
    logger.info(f"Raw text preview: {raw_text[:200]}...")

    # Clean up markdown code blocks if present
    cleaned_text = raw_text.strip()
    if cleaned_text.startswith('```json'):
        logger.info("Detected markdown JSON code block, extracting content")
        # Remove ```json at start and ``` at end
        lines = cleaned_text.split('\n')
        if lines[0].strip() == '```json' and lines[-1].strip() == '```':
            cleaned_text = '\n'.join(lines[1:-1])
            logger.info(f"Extracted JSON from code block - length: {len(cleaned_text)}")
        elif lines[0].startswith('```json'):
            # Handle case where ```json is on same line as content
            first_line = lines[0][7:]  # Remove ```json
            if lines[-1].strip() == '```':
                cleaned_text = first_line + '\n' + '\n'.join(lines[1:-1])
            else:
                cleaned_text = first_line + '\n' + '\n'.join(lines[1:])
            logger.info(f"Extracted JSON from inline code block - length: {len(cleaned_text)}")

    try:
        # Try to parse as JSON first
        parsed = json.loads(cleaned_text)
        logger.info(f"Successfully parsed JSON, type: {type(parsed)}")

        # Handle case where parsed result is a string containing JSON
        if isinstance(parsed, str):
            logger.info("Parsed result is string, attempting second JSON parse")
            try:
                parsed = json.loads(parsed)
                logger.info(f"Second parse successful, type: {type(parsed)}")
            except Exception as e:
                logger.warning(f"Second JSON parse failed: {e}")
                # Treat the string as markdown content
                parsed = {"analysis_markdown": parsed}

        # Extract data from parsed JSON
        if isinstance(parsed, dict):
            logger.info(f"Parsed dict keys: {list(parsed.keys())}")

            # Extract analysis markdown
            am = parsed.get("analysis_markdown")
            if isinstance(am, str) and am.strip():
                analysis_markdown = am.strip()
                logger.info(f"Extracted analysis_markdown - length: {len(analysis_markdown)}")
            else:
                logger.warning("No valid analysis_markdown found in JSON")

            # Extract recommendation
            rec = parsed.get("recommendation")
            if isinstance(rec, dict):
                logger.info(f"Found recommendation dict: {rec}")
                action = normalize_action(rec.get("action"))
                recommendation = {
                    "action": action,
                    "summary": rec.get("summary", "").strip(),
                    "confidence": rec.get("confidence", "Medium").strip(),
                }
                logger.info(f"Parsed recommendation: {recommendation}")
            else:
                logger.warning("No valid recommendation found in JSON")
        else:
            logger.warning(f"Parsed result is not a dict: {type(parsed)}")

    except json.JSONDecodeError as e:
        logger.warning(f"JSON decode error: {e}")
        # Try regex extraction for malformed JSON
        if raw_text.strip().startswith('{') and 'analysis_markdown' in raw_text:
            logger.info("Attempting regex extraction from malformed JSON")
            try:
                import re
                # Match multiline content in analysis_markdown field
                match = re.search(r'"analysis_markdown"\s*:\s*"((?:[^"\\]|\\.)*)"\s*,?', raw_text, re.DOTALL)
                if match:
                    # Unescape JSON string
                    extracted = match.group(1)
                    analysis_markdown = extracted.replace('\\"', '"').replace('\\n', '\n').replace('\\\\', '\\')
                    logger.info(f"Regex extraction successful - length: {len(analysis_markdown)}")
                else:
                    logger.warning("Regex extraction failed")
            except Exception as e:
                logger.error(f"Regex extraction error: {e}")
    except Exception as e:
        logger.error(f"Unexpected error during parsing: {e}")

    # Final validation and cleanup
    if not isinstance(analysis_markdown, str):
        analysis_markdown = str(analysis_markdown)

    # Clean up any remaining JSON artifacts
    if analysis_markdown.startswith('{') and analysis_markdown.endswith('}'):
        logger.warning("Analysis markdown still looks like JSON, treating as raw text")

    logger.info(f"Final analysis_markdown length: {len(analysis_markdown)}")
    logger.info(f"Final recommendation: {recommendation}")

    return analysis_markdown, recommendation

async def run_codex_analysis_with_streaming(symbol: str, gemini_research: str, stream_id: str) -> str:
    """Run Codex for deep analysis with streaming output."""
    try:
        prompt = f"""Stock: {symbol}

Web Research Data:
{gemini_research}

Based on the above research, provide a deep technical and financial analysis including:

1. Financial Health Analysis (revenue, profitability, debt, cash flows)
2. Technical Analysis (price action, S/R, MAs, momentum, volume)
3. Valuation (P/E vs industry, P/B, fair value, peers)
4. Risks (company, industry, regulatory, macro)
5. Growth Prospects (earnings, market expansion, launches, management)

Provide specific numbers and actionable insights."""

        await log_stream_manager.send_log(stream_id, "INFO", "Executing Codex analysis command...", "codex_analysis")
        cmd = ["codex", prompt]
        result = await run_subprocess_with_streaming(cmd, stream_id, "codex_analysis", timeout=240)

        if result.returncode != 0:
            error_msg = f"Codex analysis failed: {result.stderr}"
            await log_stream_manager.send_log(stream_id, "WARN", "Codex failed; retrying with non-interactive fallback...", "codex_analysis")

            # Fallback: run non-streaming with the same non-interactive env
            env = os.environ.copy()
            env.update({
                "TERM": "dumb",
                "NO_COLOR": "1",
                "FORCE_COLOR": "0",
                "CLICOLOR": "0",
                "CI": "1",
            })
            try:
                fallback = subprocess.run(cmd, capture_output=True, text=True, timeout=180, env=env)
                if fallback.returncode == 0:
                    await log_stream_manager.send_log(stream_id, "INFO", "Codex fallback completed successfully", "codex_analysis")
                    return fallback.stdout.strip()
                else:
                    error_msg = f"Codex analysis failed: {fallback.stderr}"
                    await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "codex_analysis")
                    raise Exception(error_msg)
            except subprocess.TimeoutExpired:
                error_msg = "Codex analysis timed out (fallback)"
                await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "codex_analysis")
                raise Exception(error_msg)

        await log_stream_manager.send_log(stream_id, "INFO", "Codex analysis completed successfully", "codex_analysis")
        return result.stdout.strip()

    except subprocess.TimeoutExpired:
        # Retry once with a condensed prompt and longer timeout using non-streaming mode
        await log_stream_manager.send_log(stream_id, "WARN", "Codex timed out; retrying with condensed prompt...", "codex_analysis")
        env = os.environ.copy()
        env.update({
            "TERM": "dumb",
            "NO_COLOR": "1",
            "FORCE_COLOR": "0",
            "CLICOLOR": "0",
            "CI": "1",
        })
        condensed = gemini_research[:2000] + ("..." if len(gemini_research) > 2000 else "")
        condensed_prompt = f"Stock: {symbol}\n\nWeb Research (condensed):\n{condensed}\n\nProvide a concise but actionable technical + financial analysis with key numbers and a one-line recommendation."
        try:
            fallback = subprocess.run(["codex", condensed_prompt], capture_output=True, text=True, timeout=240, env=env)
            if fallback.returncode == 0:
                await log_stream_manager.send_log(stream_id, "INFO", "Codex fallback (condensed) completed successfully", "codex_analysis")
                return fallback.stdout.strip()
            else:
                error_msg = f"Codex analysis failed after timeout fallback: {fallback.stderr}"
                await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "codex_analysis")
                raise Exception(error_msg)
        except subprocess.TimeoutExpired:
            error_msg = "Codex analysis timed out again (fallback)"
            await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "codex_analysis")
            raise Exception(error_msg)
    except FileNotFoundError:
        error_msg = "Codex CLI not found. Please ensure it's installed and in PATH"
        await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "codex_analysis")
        raise Exception(error_msg)

async def run_codex_analysis_condensed(symbol: str, gemini_research: str, stream_id: str) -> str:
    """Run Codex with a condensed prompt in non-streaming mode for stability."""
    try:
        condensed = gemini_research[:2000] + ("..." if len(gemini_research) > 2000 else "")
        prompt = f"""Stock: {symbol}

Web Research (condensed):
{condensed}

Provide a concise, actionable technical and financial analysis with:
- 3-5 key bullets on financials (growth, margins, debt, cash flows)
- 3-5 key bullets on technicals (trend, S/R, MAs, momentum, volume)
- Valuation snapshot (P/E vs industry, P/B) and fair value view
- Top risks
- Clear one-line recommendation with confidence
"""

        env = os.environ.copy()
        env.update({
            "TERM": "dumb",
            "NO_COLOR": "1",
            "FORCE_COLOR": "0",
            "CLICOLOR": "0",
            "CI": "1",
        })

        # Many CLIs expect prompt via STDIN. Provide input to avoid interactive TTY behavior.
        cmd = ["codex"]
        result = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=180, env=env)

        if result.returncode != 0:
            error_msg = f"Codex analysis failed: {result.stderr}"
            await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "codex_analysis")
            raise Exception(error_msg)

        await log_stream_manager.send_log(stream_id, "INFO", "Codex analysis completed successfully", "codex_analysis")
        return result.stdout.strip()

    except subprocess.TimeoutExpired:
        error_msg = "Codex analysis timed out"
        await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "codex_analysis")
        raise Exception(error_msg)
    except FileNotFoundError:
        error_msg = "Codex CLI not found. Please ensure it's installed and in PATH"
        await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "codex_analysis")
        raise Exception(error_msg)
    except Exception as e:
        error_msg = f"Codex analysis error: {str(e)}"
        await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "codex_analysis")
        raise Exception(error_msg)
    except Exception as e:
        error_msg = f"Codex analysis error: {str(e)}"
        await log_stream_manager.send_log(stream_id, "ERROR", error_msg, "codex_analysis")
        raise Exception(error_msg)

async def run_gemini_research(symbol: str) -> str:
    """Run Gemini CLI for web research about the stock (legacy non-streaming version)"""
    try:
        # Construct the Gemini research prompt
        prompt = f"""Research the Indian stock {symbol} from current web sources. Provide:
1. Company overview and business model
2. Recent financial performance and earnings
3. Market sentiment and analyst opinions
4. Recent news and developments
5. Technical analysis indicators
6. Industry trends affecting the company
7. Key risks and opportunities

Focus on the most recent information available and provide specific data points where possible."""

        # Run Gemini CLI command
        cmd = ["gemini", "-p", prompt]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)

        if result.returncode != 0:
            raise Exception(f"Gemini research failed: {result.stderr}")

        return result.stdout.strip()

    except subprocess.TimeoutExpired:
        raise Exception("Gemini research timed out")
    except FileNotFoundError:
        raise Exception("Gemini CLI not found. Please ensure it's installed and in PATH")
    except Exception as e:
        raise Exception(f"Gemini research error: {str(e)}")

async def run_codex_analysis(symbol: str, gemini_research: str) -> str:
    """Run Codex for deep technical and financial analysis"""
    try:
        # Create a comprehensive prompt for Codex analysis
        prompt = f"""Stock: {symbol}

Web Research Data:
{gemini_research}

Based on the above research, provide a deep technical and financial analysis including:

1. **Financial Health Analysis:**
   - Revenue trends and growth rates
   - Profitability metrics (ROE, ROA, margins)
   - Debt levels and financial stability
   - Cash flow analysis

2. **Technical Analysis:**
   - Price action and chart patterns
   - Support and resistance levels
   - Moving averages and momentum indicators
   - Volume analysis

3. **Valuation Analysis:**
   - P/E ratio compared to industry average
   - Price-to-book and other valuation metrics
   - Fair value estimation
   - Comparison with peers

4. **Risk Assessment:**
   - Company-specific risks
   - Industry and market risks
   - Regulatory and policy risks
   - Currency and macroeconomic factors

5. **Growth Prospects:**
   - Future earnings potential
   - Market expansion opportunities
   - New product/service launches
   - Management quality and strategy

Provide specific numbers, ratios, and data points wherever available. Focus on actionable insights for investment decisions."""

        # Run Codex CLI command
        cmd = ["codex", prompt]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)

        if result.returncode != 0:
            raise Exception(f"Codex analysis failed: {result.stderr}")

        return result.stdout.strip()

    except subprocess.TimeoutExpired:
        raise Exception("Codex analysis timed out")
    except FileNotFoundError:
        raise Exception("Codex CLI not found. Please ensure it's installed and in PATH")
    except Exception as e:
        raise Exception(f"Codex analysis error: {str(e)}")

async def run_claude_analysis(symbol: str, gemini_research: str, codex_analysis: str, stock_info: Dict) -> tuple:
    """Generate Claude's final summary and investment recommendation"""
    try:
        # Combine all information for final analysis
        current_price = stock_info.get('current_price', 'N/A')
        day_change = stock_info.get('day_change', 'N/A')
        pnl = stock_info.get('pnl', 'N/A')

        summary = f"""
**COMPREHENSIVE STOCK ANALYSIS SUMMARY - {symbol}**

**Current Position:**
- Current Price: ₹{current_price}
- Day Change: ₹{day_change}
- Your P&L: ₹{pnl}

**Research Synopsis:**
{gemini_research[:500]}{'...' if len(gemini_research) > 500 else ''}

**Technical & Financial Analysis:**
{codex_analysis[:800]}{'...' if len(codex_analysis) > 800 else ''}

**Key Investment Insights:**
Based on the comprehensive analysis combining current market research, technical indicators, and financial metrics, this stock shows varying signals across different timeframes and analysis methods.

**Risk Factors:**
- Market volatility and sector-specific risks
- Macroeconomic factors affecting Indian markets
- Company-specific operational and financial risks

**Opportunity Assessment:**
- Growth potential based on industry trends
- Valuation attractiveness at current levels
- Long-term business prospects
"""

        # Generate recommendation based on analysis
        recommendation = generate_recommendation(gemini_research, codex_analysis, stock_info)

        return summary, recommendation

    except Exception as e:
        raise Exception(f"Claude analysis error: {str(e)}")

def generate_recommendation(gemini_research: str, codex_analysis: str, stock_info: Dict) -> Dict:
    """Generate buy/sell/hold recommendation based on all analysis"""
    try:
        # Simple heuristic-based recommendation
        # In a real implementation, this would use more sophisticated analysis

        day_change = stock_info.get('day_change', 0)
        pnl = stock_info.get('pnl', 0)

        # Look for positive/negative sentiment in research
        research_text = f"{gemini_research} {codex_analysis}".lower()

        positive_keywords = ['bullish', 'positive', 'growth', 'strong', 'good', 'buy', 'outperform', 'upgrade']
        negative_keywords = ['bearish', 'negative', 'decline', 'weak', 'poor', 'sell', 'underperform', 'downgrade']

        positive_score = sum(1 for keyword in positive_keywords if keyword in research_text)
        negative_score = sum(1 for keyword in negative_keywords if keyword in research_text)

        # Factor in current performance
        performance_score = 0
        if day_change > 0:
            performance_score += 1
        if pnl > 0:
            performance_score += 1

        total_positive = positive_score + performance_score
        total_negative = negative_score

        if total_positive > total_negative + 2:
            action = "BUY"
            summary = "Strong positive signals across research, technical analysis, and current performance suggest potential upside."
        elif total_negative > total_positive + 2:
            action = "SELL"
            summary = "Multiple negative indicators suggest potential downside risk. Consider reducing position."
        else:
            action = "HOLD"
            summary = "Mixed signals suggest maintaining current position while monitoring key developments."

        return {
            "action": action,
            "summary": summary,
            "confidence": "Medium",
            "factors": {
                "positive_signals": positive_score,
                "negative_signals": negative_score,
                "current_performance": "Positive" if day_change > 0 else "Negative"
            }
        }

    except Exception as e:
        return {
            "action": "HOLD",
            "summary": f"Unable to generate recommendation due to analysis error: {str(e)}",
            "confidence": "Low",
            "factors": {}
        }
