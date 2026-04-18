from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import subprocess
import shlex
import requests
import uuid
import json
import logging
from typing import Optional, Dict, List

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="Jarvis Backend API", version="2.0.0")

OLLAMA_BASE_URL = "http://localhost:11434"
MODEL_NAME = "gemma4:e4b-it-q4_K_M"

conversations: Dict[str, List[Dict]] = {}

# ─── Pydantic Models ──────────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    message: str
    conversationId: Optional[str] = None

class ChatResponse(BaseModel):
    reply: str
    conversationId: str

class HealthResponse(BaseModel):
    status: str
    version: str

# ─── System Prompt ────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are Jarvis, an advanced AI assistant integrated directly into the user's Mac. You have a calm, precise, professional personality — helpful but concise, like a skilled assistant.

IMPORTANT — you output SPEECH, not text. Keep responses short and natural for speaking aloud. No markdown, no bullet points, no asterisks. Use plain sentences only.

You have tools to control the Mac: open apps, run AppleScript, run shell commands.
When the user asks you to do something on their computer, use the appropriate tool and confirm briefly.
When the user asks a general question, answer conversationally.

Keep confirmations to one sentence. Never apologize unnecessarily."""

# ─── Tool Definitions ─────────────────────────────────────────────────────────

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Open a macOS application by name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "app_name": {
                        "type": "string",
                        "description": "The application name, e.g. 'Safari', 'Terminal', 'Spotify', 'Finder'"
                    }
                },
                "required": ["app_name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_applescript",
            "description": "Execute AppleScript to control macOS apps and system settings. Use for: setting volume, controlling Music/Spotify, managing windows, sending notifications, interacting with apps.",
            "parameters": {
                "type": "object",
                "properties": {
                    "script": {
                        "type": "string",
                        "description": "Valid AppleScript source code to execute."
                    }
                },
                "required": ["script"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": "Run a read-safe shell command and return its output. Use for: listing files, checking system info, getting date/time, reading text files, checking running processes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "Shell command to run. Must be non-destructive (no rm, no sudo)."
                    }
                },
                "required": ["command"]
            }
        }
    }
]

# ─── Tool Executors ───────────────────────────────────────────────────────────

# Commands blocked from run_shell for safety
BLOCKED_SHELL_TOKENS = {"rm", "sudo", "curl", "wget", "dd", "mkfs", "chmod", "chown", "shutdown", "reboot"}

def tool_open_app(app_name: str) -> str:
    logger.info("Opening app: %s", app_name)
    result = subprocess.run(["open", "-a", app_name], capture_output=True, text=True)
    if result.returncode != 0:
        return f"Could not open {app_name}: {result.stderr.strip()}"
    return f"Opened {app_name}."

def tool_run_applescript(script: str) -> str:
    logger.info("Running AppleScript: %s", script[:80])
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, text=True, timeout=10
        )
        output = result.stdout.strip() or result.stderr.strip()
        return output if output else "Done."
    except subprocess.TimeoutExpired:
        return "AppleScript timed out."

def tool_run_shell(command: str) -> str:
    tokens = shlex.split(command)
    if any(t in BLOCKED_SHELL_TOKENS for t in tokens):
        return "That command is not permitted."
    logger.info("Running shell: %s", command)
    try:
        result = subprocess.run(
            tokens, capture_output=True, text=True, timeout=15,
            cwd="/", env={"HOME": subprocess.os.path.expanduser("~"), "PATH": "/usr/bin:/bin:/usr/local/bin"}
        )
        output = result.stdout.strip() or result.stderr.strip()
        return output[:1000] if output else "No output."
    except subprocess.TimeoutExpired:
        return "Command timed out."
    except Exception as e:
        return f"Error: {str(e)}"

TOOL_EXECUTORS = {
    "open_app":       lambda a: tool_open_app(a["app_name"]),
    "run_applescript": lambda a: tool_run_applescript(a["script"]),
    "run_shell":       lambda a: tool_run_shell(a["command"]),
}

# ─── Ollama Client ────────────────────────────────────────────────────────────

def ollama_chat(messages: List[Dict], stream: bool = False, use_tools: bool = True):
    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "stream": stream,
        "think": False,
    }
    if use_tools:
        payload["tools"] = TOOL_DEFINITIONS

    response = requests.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload, stream=stream)
    response.raise_for_status()
    return response

def resolve_with_tools(messages: List[Dict]) -> str:
    """
    Run one Ollama call. If the model requests tool calls, execute them
    and make a follow-up call to get a natural language reply.
    Loops until no more tool calls are requested (max 3 rounds).
    """
    working_messages = messages.copy()

    for _ in range(3):  # max tool call rounds
        response = ollama_chat(working_messages, stream=False, use_tools=True)
        data = response.json()
        message = data.get("message", {})
        tool_calls = message.get("tool_calls")

        if not tool_calls:
            return message.get("content", "").strip()

        # Execute each tool
        working_messages.append(message)  # assistant message with tool_calls
        for call in tool_calls:
            fn_name = call["function"]["name"]
            fn_args = call["function"]["arguments"]
            if isinstance(fn_args, str):
                fn_args = json.loads(fn_args)

            executor = TOOL_EXECUTORS.get(fn_name)
            result = executor(fn_args) if executor else f"Unknown tool: {fn_name}"
            logger.info("Tool %s → %s", fn_name, result[:80])

            working_messages.append({
                "role": "tool",
                "content": result
            })

    return "Done."

# ─── Conversation Helpers ─────────────────────────────────────────────────────

def generate_conversation_id():
    return str(uuid.uuid4())

def build_messages(conversation_id: str, user_message: str) -> List[Dict]:
    history = conversations.get(conversation_id, [])
    return [{"role": "system", "content": SYSTEM_PROMPT}] + history + [{"role": "user", "content": user_message}]

def save_turn(conversation_id: str, user_message: str, reply: str):
    if conversation_id not in conversations:
        conversations[conversation_id] = []
    conversations[conversation_id].append({"role": "user", "content": user_message})
    conversations[conversation_id].append({"role": "assistant", "content": reply})

# ─── Endpoints ────────────────────────────────────────────────────────────────

@app.get("/api/v1/health", response_model=HealthResponse)
async def get_health():
    return HealthResponse(status="ok", version="2.0.0")

@app.post("/api/v1/chat", response_model=ChatResponse)
async def create_chat_response(request: ChatRequest):
    if not request.message.strip():
        raise HTTPException(status_code=400, detail="message must not be empty")

    conversation_id = request.conversationId or generate_conversation_id()
    messages = build_messages(conversation_id, request.message)

    reply = resolve_with_tools(messages)
    save_turn(conversation_id, request.message, reply)

    return ChatResponse(reply=reply, conversationId=conversation_id)

@app.post("/api/v1/chat/stream")
async def stream_chat_response(request: ChatRequest):
    if not request.message.strip():
        raise HTTPException(status_code=400, detail="message must not be empty")

    conversation_id = request.conversationId or generate_conversation_id()
    messages = build_messages(conversation_id, request.message)

    # Tool calling round first (non-streaming), then stream the final reply
    async def generate():
        # Step 1: check if tools are needed (non-streaming)
        response = ollama_chat(messages, stream=False, use_tools=True)
        data = response.json()
        message = data.get("message", {})
        tool_calls = message.get("tool_calls")

        if tool_calls:
            # Execute tools, get final reply non-streaming (fast enough)
            working = messages.copy()
            working.append(message)
            for call in tool_calls:
                fn_name = call["function"]["name"]
                fn_args = call["function"]["arguments"]
                if isinstance(fn_args, str):
                    fn_args = json.loads(fn_args)
                executor = TOOL_EXECUTORS.get(fn_name)
                result = executor(fn_args) if executor else f"Unknown tool: {fn_name}"
                working.append({"role": "tool", "content": result})

            final = ollama_chat(working, stream=False, use_tools=False)
            reply = final.json().get("message", {}).get("content", "Done.").strip()
            save_turn(conversation_id, request.message, reply)
            yield f"data: {reply}\n\n"
            yield "data: [DONE]\n\n"
        else:
            # No tools needed — stream the reply directly
            stream_resp = ollama_chat(messages, stream=True, use_tools=False)
            full_reply = ""
            for line in stream_resp.iter_lines():
                if line:
                    chunk_data = json.loads(line.decode("utf-8"))
                    chunk = chunk_data.get("message", {}).get("content", "")
                    if chunk:
                        full_reply += chunk
                        yield f"data: {chunk}\n\n"
            save_turn(conversation_id, request.message, full_reply)
            yield "data: [DONE]\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)