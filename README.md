# Jarvis Backend API

This is a FastAPI implementation of the Jarvis backend API for the macOS voice assistant app.

## Prerequisites

- Python 3.8+
- Ollama installed and running with the model `gemma4:e4b-it-q4_K_M`

## Installation

1. Clone or download this repository.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

## Running the Server

1. Ensure Ollama is running:
   ```bash
   ollama serve
   ```

2. Pull the model if not already:
   ```bash
   ollama pull gemma4:e4b-it-q4_K_M
   ```

3. Run the FastAPI server:
   ```bash
   python main.py
   ```

The server will start on `http://localhost:8000`.

## API Endpoints

- `GET /api/v1/health` - Health check
- `POST /api/v1/chat` - Generate a single chat response
- `POST /api/v1/chat/stream` - Stream a chat response via Server-Sent Events

## Testing

You can test the health endpoint:
```bash
curl http://localhost:8000/api/v1/health
```

For chat:
```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Hello"}'
```

## Notes

- Conversation history is maintained in memory (not persisted).
- The API uses Ollama's local API for response generation.
- Streaming responses follow the SSE format as specified.