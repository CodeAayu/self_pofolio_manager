import asyncio
import json
import uuid
from typing import Dict, Set, Optional
from fastapi import Request
from fastapi.responses import StreamingResponse
import logging

logger = logging.getLogger(__name__)

class LogStreamManager:
    """Manages real-time log streaming to multiple clients"""

    def __init__(self):
        self.active_streams: Dict[str, Set[asyncio.Queue]] = {}
        self.stream_status: Dict[str, str] = {}

    def create_stream(self, stream_id: str) -> str:
        """Create a new log stream and return the stream ID"""
        if stream_id not in self.active_streams:
            self.active_streams[stream_id] = set()
            self.stream_status[stream_id] = "active"
        return stream_id

    def add_client(self, stream_id: str, queue: asyncio.Queue) -> None:
        """Add a client queue to a stream"""
        if stream_id not in self.active_streams:
            self.active_streams[stream_id] = set()
        self.active_streams[stream_id].add(queue)

    def remove_client(self, stream_id: str, queue: asyncio.Queue) -> None:
        """Remove a client queue from a stream"""
        if stream_id in self.active_streams:
            self.active_streams[stream_id].discard(queue)
            if not self.active_streams[stream_id]:
                # Clean up empty streams after a delay
                asyncio.create_task(self._cleanup_stream_later(stream_id))

    async def _cleanup_stream_later(self, stream_id: str, delay: int = 60):
        """Clean up empty stream after delay"""
        await asyncio.sleep(delay)
        if stream_id in self.active_streams and not self.active_streams[stream_id]:
            del self.active_streams[stream_id]
            self.stream_status.pop(stream_id, None)

    async def send_log(self, stream_id: str, level: str, message: str, step: Optional[str] = None, data: Optional[dict] = None):
        """Send a log message to all clients of a stream"""
        if stream_id not in self.active_streams:
            return

        log_entry = {
            "timestamp": asyncio.get_event_loop().time(),
            "level": level,
            "message": message,
            "step": step
        }
        if data is not None:
            # Attach structured payload if provided
            log_entry["data"] = data

        # Send to all active clients
        dead_queues = set()
        for queue in self.active_streams[stream_id].copy():
            try:
                await queue.put(log_entry)
            except Exception as e:
                logger.warning(f"Failed to send log to client queue: {e}")
                dead_queues.add(queue)

        # Remove dead queues
        for queue in dead_queues:
            self.active_streams[stream_id].discard(queue)

    async def complete_stream(self, stream_id: str):
        """Mark a stream as completed"""
        self.stream_status[stream_id] = "completed"
        await self.send_log(stream_id, "INFO", "Analysis completed", "completion")

        # Send completion signal to all clients
        if stream_id in self.active_streams:
            for queue in self.active_streams[stream_id].copy():
                try:
                    await queue.put(None)  # None signals completion
                except Exception:
                    pass

    async def error_stream(self, stream_id: str, error_message: str):
        """Mark a stream as errored"""
        self.stream_status[stream_id] = "error"
        await self.send_log(stream_id, "ERROR", f"Analysis failed: {error_message}", "error")

        # Send error signal to all clients
        if stream_id in self.active_streams:
            for queue in self.active_streams[stream_id].copy():
                try:
                    await queue.put({"error": error_message})
                except Exception:
                    pass

# Global instance
log_stream_manager = LogStreamManager()

async def create_log_stream(request: Request, stream_id: str):
    """Create a Server-Sent Events stream for logs"""

    async def event_generator():
        queue = asyncio.Queue()
        log_stream_manager.add_client(stream_id, queue)

        try:
            # Send initial connection message
            yield f"data: {json.dumps({'level': 'INFO', 'message': 'Connected to log stream', 'step': 'connection'})}\n\n"

            while True:
                # Check if client disconnected
                if await request.is_disconnected():
                    break

                try:
                    # Wait for log entry with timeout
                    log_entry = await asyncio.wait_for(queue.get(), timeout=30.0)

                    if log_entry is None:
                        # Stream completed
                        yield f"data: {json.dumps({'completed': True})}\n\n"
                        break
                    elif isinstance(log_entry, dict) and "error" in log_entry:
                        # Stream errored
                        yield f"data: {json.dumps({'error': log_entry['error']})}\n\n"
                        break
                    else:
                        # Regular log entry
                        yield f"data: {json.dumps(log_entry)}\n\n"

                except asyncio.TimeoutError:
                    # Send keepalive ping
                    yield f"data: {json.dumps({'type': 'ping'})}\n\n"

        except Exception as e:
            logger.error(f"Error in log stream: {e}")
            yield f"data: {json.dumps({'error': str(e)})}\n\n"
        finally:
            log_stream_manager.remove_client(stream_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        }
    )
