**Implementation notes**

- Current app request/response models are:
  - `ChatRequest`
    - `message: string`
    - `conversationId: string | null`
  - `ChatResponse`
    - `reply: string`
    - `conversationId: string`
  - `HealthResponse`
    - `status: string`
    - `version: string`

- Current app behavior:
  - `POST /api/v1/chat` is the main endpoint in use
  - `POST /api/v1/chat/stream` is supported by the service layer
  - non-2xx on `/chat` is treated as failure
  - `/chat/stream` must end with `data: [DONE]`

If you want, I can next give you the matching `FastAPI` server code file with Pydantic models and all three endpoints implemented exactly to this spec.


openapi: 3.1.0
info:
title: Jarvis Backend API
version: 1.0.0
summary: Backend API for the Jarvis macOS voice assistant app
description: |
This API powers the current Jarvis app.


Current app expectations:

- Base URL: http://localhost:8000
- JSON chat endpoint: used now by the app
- Health endpoint: used for backend availability checks
- SSE streaming endpoint: supported by the client service layer


The app currently sends a transcribed voice command as `message`

and expects a single assistant reply in `reply`.


servers:
• url: http://localhost:8000
description: Local development server


tags:
• name: Health
description: Backend health and readiness

• name: Chat
description: Non-streaming and streaming assistant responses


paths:
/api/v1/health:
get:

  tags: [Health]

  operationId: getHealth

  summary: Health check

  description: Returns backend health and version information.

  responses:

    '200':

      description: Backend is healthy

      content:

        application/json:

          schema:

            $ref: '#/components/schemas/HealthResponse'

          examples:

            ok:

              value:

                status: ok

                version: 0.1.0

    '500':

      description: Backend is unhealthy

      content:

        application/json:

          schema:

            $ref: '#/components/schemas/ErrorResponse'


/api/v1/chat:
post:

  tags: [Chat]

  operationId: createChatResponse

  summary: Generate a single assistant response

  description: |

    Accepts a user message and returns one final assistant reply.


    This is the primary endpoint used by the current Jarvis app.

  requestBody:

    required: true

    content:

      application/json:

        schema:

          $ref: '#/components/schemas/ChatRequest'

        examples:

          newConversation:

            value:

              message: Turn on the lights

              conversationId: null

          existingConversation:

            value:

              message: What did I ask you before?

              conversationId: conv_123456

  responses:

    '200':

      description: Assistant reply generated successfully

      content:

        application/json:

          schema:

            $ref: '#/components/schemas/ChatResponse'

          examples:

            success:

              value:

                reply: Certainly. Turning on the lights now.

                conversationId: conv_123456

    '400':

      description: Invalid request payload

      content:

        application/json:

          schema:

            $ref: '#/components/schemas/ErrorResponse'

          examples:

            invalid:

              value:

                error:

                  code: invalid_request

                  message: message must not be empty

    '401':

      description: Unauthorized

      content:

        application/json:

          schema:

            $ref: '#/components/schemas/ErrorResponse'

    '429':

      description: Rate limited

      content:

        application/json:

          schema:

            $ref: '#/components/schemas/ErrorResponse'

    '500':

      description: Backend/model failure

      content:

        application/json:

          schema:

            $ref: '#/components/schemas/ErrorResponse'


/api/v1/chat/stream:
post:

  tags: [Chat]

  operationId: streamChatResponse

  summary: Stream an assistant response over SSE

  description: |

    Streams the assistant response as Server-Sent Events.


    The current client expects each chunk in this exact form:


    data: <chunk>


    and completion as:


    data: [DONE]


    Important:

    - Content-Type must be text/event-stream
    - Each event should end with a blank line
    - The client currently concatenates each `data:` payload as plain text

  requestBody:

    required: true

    content:

      application/json:

        schema:

          $ref: '#/components/schemas/ChatRequest'

        examples:

          streaming:

            value:

              message: Explain arc reactors

              conversationId: conv_123456

  responses:

    '200':

      description: Streaming assistant response

      content:

        text/event-stream:

          schema:

            type: string

            description: |

              SSE stream where each event is a plain text chunk.


              Example:

              data: Certainly,


              data: here is your answer.


              data: [DONE]

          examples:

            stream:

              value: |-

                data: Certainly,


                data: here is your answer.


                data: [DONE]

    '400':

      description: Invalid request payload

    '401':

      description: Unauthorized

    '429':

      description: Rate limited

    '500':

      description: Backend/model failure


components:
schemas:
ChatRequest:

  type: object

  additionalProperties: false

  required:

    - message

  properties:

    message:

      type: string

      minLength: 1

      description: |

        The user's transcribed speech or typed message.

      examples:

        - Turn on the lights
        - What's the weather today?

    conversationId:

      type:

        - string
        - 'null'

      description: |

        Conversation/session identifier.


        Send null or omit for a new conversation.

        Send an existing value to continue context.

      examples:

        - null
        - conv_123456


ChatResponse:

  type: object

  additionalProperties: false

  required:

    - reply
    - conversationId

  properties:

    reply:

      type: string

      minLength: 1

      description: |

        Final assistant response text.


        This text is displayed in the app and spoken aloud via TTS,

        so keep it clean and natural for speech output.

      examples:

        - Certainly. Turning on the lights now.

    conversationId:

      type: string

      minLength: 1

      description: |

        Stable conversation identifier returned by the backend.

      examples:

        - conv_123456


HealthResponse:

  type: object

  additionalProperties: false

  required:

    - status
    - version

  properties:

    status:

      type: string

      description: Health status string

      examples:

        - ok

    version:

      type: string

      description: Backend version string

      examples:

        - 0.1.0


ErrorResponse:

  type: object

  additionalProperties: false

  required:

    - error

  properties:

    error:

      type: object

      additionalProperties: false

      required:

        - code
        - message

      properties:

        code:

          type: string

          description: Machine-readable error code

          examples:

            - invalid_request
            - unauthorized
            - rate_limited
            - internal_error

        message:

          type: string

          description: Human-readable error description

          examples:

            - message must not be empty


responses:
BadRequest:

  description: Invalid request

  content:

    application/json:

      schema:

        $ref: '#/components/schemas/ErrorResponse'

Unauthorized:

  description: Unauthorized

  content:

    application/json:

      schema:

        $ref: '#/components/schemas/ErrorResponse'

RateLimited:

  description: Rate limited

  content:

    application/json:

      schema:

        $ref: '#/components/schemas/ErrorResponse'

InternalError:

  description: Internal server error

  content:

    application/json:

      schema:

        $ref: '#/components/schemas/ErrorResponse'


