from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import httpx
import uuid
import json
import logging
from typing import Optional, Dict, List

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="Jarvis Backend API", version="1.0.0")

OLLAMA_BASE_URL = "http://localhost:11434"
MODEL_NAME = "gemma4:e4b-it-q4_K_M"
OLLAMA_TIMEOUT = 120.0
MAX_HISTORY_PAIRS = 20

conversations: Dict[str, List[Dict[str, str]]] = {}


class ChatRequest(BaseModel):
    message: str
    conversationId: Optional[str] = None


class ChatResponse(BaseModel):
    reply: str
    conversationId: str


class HealthResponse(BaseModel):
    status: str
    version: str


def generate_conversation_id() -> str:
    return str(uuid.uuid4())


def get_conversation_history(conversation_id: str) -> List[Dict[str, str]]:
    return conversations.get(conversation_id, [])


def update_conversation_history(conversation_id: str, user_message: str, assistant_reply: str):
    if conversation_id not in conversations:
        conversations[conversation_id] = []
    history = conversations[conversation_id]
    history.append({"role": "user", "content": user_message})
    history.append({"role": "assistant", "content": assistant_reply})
    if len(history) > MAX_HISTORY_PAIRS * 2:
        conversations[conversation_id] = history[-(MAX_HISTORY_PAIRS * 2):]


@app.get("/api/v1/health", response_model=HealthResponse)
async def get_health():
    return HealthResponse(status="ok", version="1.0.0")


@app.post("/api/v1/chat", response_model=ChatResponse)
async def create_chat_response(request: ChatRequest):
    if not request.message.strip():
        raise HTTPException(status_code=400, detail="message must not be empty")

    conversation_id = request.conversationId or generate_conversation_id()
    history = get_conversation_history(conversation_id)
    messages = history + [{"role": "user", "content": request.message}]

    payload = {"model": MODEL_NAME, "messages": messages, "stream": False, "think": False}
    logger.info("Ollama request: %s (%d messages)", OLLAMA_BASE_URL, len(messages))

    try:
        async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT) as client:
            response = await client.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload)
            response.raise_for_status()
    except httpx.HTTPError as e:
        logger.error("Ollama request failed: %s", str(e))
        raise HTTPException(status_code=500, detail="Failed to communicate with Ollama")

    data = response.json()
    reply = data.get("message", {}).get("content", "").strip()

    if not reply:
        raise HTTPException(status_code=502, detail="Empty response from model")

    update_conversation_history(conversation_id, request.message, reply)
    return ChatResponse(reply=reply, conversationId=conversation_id)


@app.post("/api/v1/chat/stream")
async def stream_chat_response(request: ChatRequest):
    if not request.message.strip():
        raise HTTPException(status_code=400, detail="message must not be empty")

    conversation_id = request.conversationId or generate_conversation_id()
    history = get_conversation_history(conversation_id)
    messages = history + [{"role": "user", "content": request.message}]

    payload = {"model": MODEL_NAME, "messages": messages, "stream": True, "think": False}
    logger.info("Ollama stream request: %s (%d messages)", OLLAMA_BASE_URL, len(messages))

    async def generate():
        full_reply = ""
        try:
            async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT) as client:
                async with client.stream("POST", f"{OLLAMA_BASE_URL}/api/chat", json=payload) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if line:
                            data = json.loads(line)
                            chunk = data.get("message", {}).get("content", "")
                            if chunk:
                                full_reply += chunk
                                yield f"data: {chunk}\n\n"
        except httpx.HTTPError as e:
            logger.error("Ollama stream failed: %s", str(e))
            yield "data: [ERROR]\n\n"
            return
        update_conversation_history(conversation_id, request.message, full_reply)
        yield "data: [DONE]\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
