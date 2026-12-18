export const DEMO_USER_ID = 'demo-judge-seed'

const ANON_USER_ID_STORAGE_KEY = 'serene_anon_user_id'
const PERSONAL_USER_ID_BACKUP_KEY = 'serene_personal_anon_user_id'

const RAW_API_URL =
  (import.meta.env.VITE_API_URL as string | undefined)?.trim() ||
  'http://localhost:8000'

/** Base API URL with any trailing slashes stripped. */
export const API_BASE_URL = RAW_API_URL.replace(/\/+$/, '')

export const API_ENDPOINTS = {
  health: '/health',
  sessions: '/api/sessions',
  sessionMessages: (sessionId: string) =>
    `/api/sessions/${encodeURIComponent(sessionId)}/messages`,
  chat: '/api/chat',
} as const

export interface HealthResponse {
  status: string
  [key: string]: unknown
}

export interface ChatSource {
  id?: string
  title?: string
  url?: string
  snippet?: string
  score?: number
  metadata?: Record<string, unknown>
}

export interface ChatSession {
  id: string
  title: string
  created_at?: string
  updated_at?: string
  message_count?: number
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  sources?: ChatSource[]
  created_at?: string
}

export interface StreamDonePayload {
  sessionId?: string
  messageId?: string
  [key: string]: unknown
}

export interface StreamChatParams {
  sessionId?: string | null
  message: string
  signal?: AbortSignal
  onToken: (token: string) => void
  onSources?: (sources: ChatSource[]) => void
  onDone?: (payload?: StreamDonePayload) => void
  onError?: (error: ApiError) => void
}

export class ApiError extends Error {
  readonly status?: number
  readonly isRateLimited: boolean
  readonly retryAfter?: number

  constructor(
    message: string,
    options?: {
      status?: number
      isRateLimited?: boolean
      retryAfter?: number
    },
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = options?.status
    this.isRateLimited = options?.isRateLimited ?? options?.status === 429
    this.retryAfter = options?.retryAfter
  }
}

function generateUuid(): string {
  if (
    typeof crypto !== 'undefined' &&
    typeof crypto.randomUUID === 'function'
  ) {
    return crypto.randomUUID()
  }
  // RFC4122 v4 fallback for environments without crypto.randomUUID
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (char) => {
    const rand = Math.floor(Math.random() * 16)
    const value = char === 'x' ? rand : (rand & 0x3) | 0x8
    return value.toString(16)
  })
}

function safeReadStorage(key: string): string | null {
  if (typeof window === 'undefined') return null
  try {
    return window.localStorage.getItem(key)
  } catch {
    return null
  }
}

function safeWriteStorage(key: string, value: string): void {
  if (typeof window === 'undefined') return
  try {
    window.localStorage.setItem(key, value)
  } catch {
    // Ignore storage quota or private-mode errors
  }
}

export function hasDemoQueryParam(): boolean {
  if (typeof window === 'undefined') return false
  try {
    const params = new URLSearchParams(window.location.search)
    return params.get('demo') === '1'
  } catch {
    return false
  }
}

/**
 * Returns the active anonymous user ID.
 * Automatically activates `"demo-judge-seed"` when `?demo=1` is present in the URL.
 */
export function getAnonUserId(): string {
  if (hasDemoQueryParam()) {
    const existing = safeReadStorage(ANON_USER_ID_STORAGE_KEY)
    if (existing && existing !== DEMO_USER_ID) {
      safeWriteStorage(PERSONAL_USER_ID_BACKUP_KEY, existing)
    }
    safeWriteStorage(ANON_USER_ID_STORAGE_KEY, DEMO_USER_ID)
    return DEMO_USER_ID
  }

  const stored = safeReadStorage(ANON_USER_ID_STORAGE_KEY)
  if (stored && stored.trim().length > 0) {
    return stored
  }

  const freshId = generateUuid()
  safeWriteStorage(ANON_USER_ID_STORAGE_KEY, freshId)
  return freshId
}

export function isDemoUser(): boolean {
  return getAnonUserId() === DEMO_USER_ID
}

/** Switches the active user to `"demo-judge-seed"` so judges can inspect pre-seeded chats. */
export function switchToDemoUser(): string {
  const current = safeReadStorage(ANON_USER_ID_STORAGE_KEY)
  if (current && current !== DEMO_USER_ID) {
    safeWriteStorage(PERSONAL_USER_ID_BACKUP_KEY, current)
  }
  safeWriteStorage(ANON_USER_ID_STORAGE_KEY, DEMO_USER_ID)
  return DEMO_USER_ID
}

/** Restores the user's personal anonymous UUID (or creates a fresh one). */
export function switchToPersonalUser(): string {
  const backup = safeReadStorage(PERSONAL_USER_ID_BACKUP_KEY)
  const nextId =
    backup && backup !== DEMO_USER_ID ? backup : generateUuid()
  safeWriteStorage(ANON_USER_ID_STORAGE_KEY, nextId)
  return nextId
}

function buildHeaders(
  userId: string,
  extra?: Record<string, string>,
): HeadersInit {
  return {
    'X-Anon-User-Id': userId,
    ...extra,
  }
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  const retryAfterHeader = response.headers.get('Retry-After')
  const retryAfter = retryAfterHeader
    ? Number.parseInt(retryAfterHeader, 10)
    : undefined
  const isRateLimited = response.status === 429

  let message = isRateLimited
    ? 'Rate limit reached. Please wait a moment and try again.'
    : `Request failed with status ${response.status}`

  try {
    const contentType = response.headers.get('content-type') ?? ''
    if (contentType.includes('application/json')) {
      const body = (await response.json()) as Record<string, unknown>
      const detail = body.detail ?? body.error ?? body.message
      if (typeof detail === 'string' && detail.trim().length > 0) {
        message = detail
      }
    } else {
      const text = (await response.text()).trim()
      if (text.length > 0) {
        message = text
      }
    }
  } catch {
    // Fall back to default message
  }

  return new ApiError(message, {
    status: response.status,
    isRateLimited,
    retryAfter: Number.isFinite(retryAfter) ? retryAfter : undefined,
  })
}

function isAbortError(error: unknown): boolean {
  return (
    error instanceof DOMException
      ? error.name === 'AbortError'
      : error instanceof Error && error.name === 'AbortError'
  )
}

function normalizeSession(raw: Record<string, unknown>): ChatSession {
  const id = String(raw.id ?? raw.session_id ?? '')
  const title =
    typeof raw.title === 'string' && raw.title.trim().length > 0
      ? raw.title
      : 'New Chat'
  return {
    id,
    title,
    created_at:
      typeof raw.created_at === 'string' ? raw.created_at : undefined,
    updated_at:
      typeof raw.updated_at === 'string' ? raw.updated_at : undefined,
    message_count:
      typeof raw.message_count === 'number' ? raw.message_count : undefined,
  }
}

function normalizeMessage(
  raw: Record<string, unknown>,
  index: number,
): ChatMessage {
  const roleRaw = raw.role
  const role: ChatMessage['role'] =
    roleRaw === 'user' || roleRaw === 'assistant' || roleRaw === 'system'
      ? roleRaw
      : 'assistant'

  return {
    id: String(raw.id ?? raw.message_id ?? `msg-${index}`),
    role,
    content: typeof raw.content === 'string' ? raw.content : '',
    sources: Array.isArray(raw.sources)
      ? (raw.sources as ChatSource[])
      : undefined,
    created_at:
      typeof raw.created_at === 'string' ? raw.created_at : undefined,
  }
}

export async function fetchHealth(
  signal?: AbortSignal,
): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE_URL}${API_ENDPOINTS.health}`, {
    method: 'GET',
    signal,
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  return (await response.json()) as HealthResponse
}

export async function fetchSessions(
  signal?: AbortSignal,
): Promise<ChatSession[]> {
  const userId = getAnonUserId()
  const url = new URL(`${API_BASE_URL}${API_ENDPOINTS.sessions}`)
  url.searchParams.set('anon_user_id', userId)

  const response = await fetch(url.toString(), {
    method: 'GET',
    headers: buildHeaders(userId),
    signal,
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  const data = (await response.json()) as
    | Record<string, unknown>[]
    | { sessions?: Record<string, unknown>[] }

  const list = Array.isArray(data)
    ? data
    : Array.isArray(data.sessions)
      ? data.sessions
      : []

  return list.map(normalizeSession).filter((s) => s.id.length > 0)
}

export async function fetchMessages(
  sessionId: string,
  signal?: AbortSignal,
): Promise<ChatMessage[]> {
  const userId = getAnonUserId()
  const url = new URL(
    `${API_BASE_URL}${API_ENDPOINTS.sessionMessages(sessionId)}`,
  )
  url.searchParams.set('anon_user_id', userId)

  const response = await fetch(url.toString(), {
    method: 'GET',
    headers: buildHeaders(userId),
    signal,
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  const data = (await response.json()) as
    | Record<string, unknown>[]
    | { messages?: Record<string, unknown>[] }

  const list = Array.isArray(data)
    ? data
    : Array.isArray(data.messages)
      ? data.messages
      : []

  return list.map(normalizeMessage)
}

interface ParsedSseEvent {
  event: string
  data: string
}

function parseSseBlock(block: string): ParsedSseEvent | null {
  const lines = block.split('\n')
  let eventName = 'message'
  const dataLines: string[] = []

  for (const line of lines) {
    if (!line || line.startsWith(':')) {
      continue
    }
    const colonIdx = line.indexOf(':')
    const field = colonIdx === -1 ? line : line.slice(0, colonIdx)
    let value = colonIdx === -1 ? '' : line.slice(colonIdx + 1)
    if (value.startsWith(' ')) {
      value = value.slice(1)
    }

    if (field === 'event') {
      eventName = value.trim() || 'message'
    } else if (field === 'data') {
      dataLines.push(value)
    }
  }

  if (dataLines.length === 0) {
    return null
  }

  return {
    event: eventName,
    data: dataLines.join('\n'),
  }
}

/**
 * Streams a chat response over SSE using native `fetch` + `ReadableStream` + `TextDecoder`,
 * buffering partial SSE lines across chunks cleanly.
 */
export async function streamChat({
  sessionId,
  message,
  signal,
  onToken,
  onSources,
  onDone,
  onError,
}: StreamChatParams): Promise<void> {
  const userId = getAnonUserId()
  let completed = false
  let errored = false

  const emitDone = (payload?: StreamDonePayload) => {
    if (completed || errored) return
    completed = true
    onDone?.(payload)
  }

  const emitError = (error: ApiError) => {
    if (errored || signal?.aborted) return
    errored = true
    onError?.(error)
  }

  const dispatchSseEvent = (sse: ParsedSseEvent) => {
    const trimmed = sse.data.trim()
    if (trimmed === '[DONE]') {
      emitDone()
      return
    }

    let parsed: unknown = null
    try {
      parsed = JSON.parse(sse.data)
    } catch {
      // Plain-text SSE data payload
      if (sse.event === 'error') {
        emitError(new ApiError(sse.data || 'Streaming error'))
        return
      }
      if (sse.event === 'done') {
        emitDone()
        return
      }
      if (sse.data.length > 0) {
        onToken(sse.data)
      }
      return
    }

    if (typeof parsed !== 'object' || parsed === null) {
      if (typeof parsed === 'string' && parsed.length > 0) {
        onToken(parsed)
      }
      return
    }

    const payload = parsed as Record<string, unknown>
    const eventType =
      sse.event !== 'message'
        ? sse.event
        : typeof payload.type === 'string'
          ? payload.type
          : 'message'

    if (eventType === 'error') {
      const msg =
        (typeof payload.error === 'string' && payload.error) ||
        (typeof payload.message === 'string' && payload.message) ||
        (typeof payload.detail === 'string' && payload.detail) ||
        'An error occurred while generating the response.'
      const status =
        typeof payload.status === 'number' ? payload.status : undefined
      emitError(
        new ApiError(msg, {
          status,
          isRateLimited: status === 429 || payload.code === 'rate_limited',
        }),
      )
      return
    }

    if (eventType === 'sources' || Array.isArray(payload.sources)) {
      const sources = Array.isArray(payload.sources)
        ? (payload.sources as ChatSource[])
        : Array.isArray(parsed)
          ? (parsed as ChatSource[])
          : []
      if (sources.length > 0) {
        onSources?.(sources)
      }
      if (eventType === 'sources') {
        return
      }
    }

    if (eventType === 'done') {
      emitDone({
        ...payload,
        sessionId:
          typeof payload.session_id === 'string'
            ? payload.session_id
            : typeof payload.sessionId === 'string'
              ? payload.sessionId
              : undefined,
        messageId:
          typeof payload.message_id === 'string'
            ? payload.message_id
            : typeof payload.messageId === 'string'
              ? payload.messageId
              : undefined,
      })
      return
    }

    const token =
      typeof payload.token === 'string'
        ? payload.token
        : typeof payload.delta === 'string'
          ? payload.delta
          : typeof payload.content === 'string'
            ? payload.content
            : typeof payload.text === 'string'
              ? payload.text
              : null

    if (token !== null && token.length > 0) {
      onToken(token)
    }
  }

  try {
    const response = await fetch(`${API_BASE_URL}${API_ENDPOINTS.chat}`, {
      method: 'POST',
      headers: buildHeaders(userId, {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      }),
      body: JSON.stringify({
        session_id: sessionId ?? undefined,
        message,
        anon_user_id: userId,
      }),
      signal,
    })

    if (!response.ok) {
      emitError(await parseErrorResponse(response))
      return
    }

    if (!response.body) {
      emitError(new ApiError('Streaming response body is unavailable.'))
      return
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder('utf-8')
    let buffer = ''

    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')

        let boundaryIdx = buffer.indexOf('\n\n')
        while (boundaryIdx !== -1) {
          const rawBlock = buffer.slice(0, boundaryIdx)
          buffer = buffer.slice(boundaryIdx + 2)

          const parsedEvent = parseSseBlock(rawBlock)
          if (parsedEvent) {
            dispatchSseEvent(parsedEvent)
          }

          boundaryIdx = buffer.indexOf('\n\n')
        }
      }

      // Flush any trailing bytes from the decoder and process leftover SSE data
      buffer += decoder.decode().replace(/\r\n/g, '\n')
      if (buffer.trim().length > 0) {
        const remainingBlocks = buffer.split('\n\n')
        for (const block of remainingBlocks) {
          const parsedEvent = parseSseBlock(block)
          if (parsedEvent) {
            dispatchSseEvent(parsedEvent)
          }
        }
      }

      emitDone()
    } finally {
      reader.releaseLock()
    }
  } catch (error) {
    if (isAbortError(error) || signal?.aborted) {
      return
    }
    if (error instanceof ApiError) {
      emitError(error)
      return
    }
    emitError(
      new ApiError(
        error instanceof Error
          ? error.message
          : 'Network error while streaming response.',
      ),
    )
  }
}
