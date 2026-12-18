import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ApiError,
  fetchMessages,
  fetchSessions,
  isDemoUser as checkIsDemoUser,
  streamChat,
  switchToDemoUser,
  switchToPersonalUser,
  type ChatMessage,
  type ChatSession,
  type ChatSource,
} from '@/lib/api'

export type ChatStatus = 'idle' | 'streaming' | 'error' | 'rate_limited'

export interface UseChatReturn {
  sessions: ChatSession[]
  activeSessionId: string | null
  messages: ChatMessage[]
  status: ChatStatus
  isStreaming: boolean
  isLoadingSessions: boolean
  isLoadingMessages: boolean
  isDemoUser: boolean
  errorMessage: string | null
  canRetry: boolean
  sendMessage: (content: string) => Promise<void>
  stopStreaming: () => void
  retryLastMessage: () => Promise<void>
  selectSession: (sessionId: string) => Promise<void>
  startNewSession: () => void
  loadDemoChats: () => Promise<void>
  switchToPersonalChats: () => Promise<void>
  refreshSessions: () => Promise<ChatSession[]>
}

function createLocalId(prefix: string): string {
  if (
    typeof crypto !== 'undefined' &&
    typeof crypto.randomUUID === 'function'
  ) {
    return `${prefix}-${crypto.randomUUID()}`
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

export function useChat(): UseChatReturn {
  const [sessions, setSessions] = useState<ChatSession[]>([])
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [status, setStatus] = useState<ChatStatus>('idle')
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [isLoadingSessions, setIsLoadingSessions] = useState<boolean>(false)
  const [isLoadingMessages, setIsLoadingMessages] = useState<boolean>(false)
  const [isDemoUser, setIsDemoUser] = useState<boolean>(() => checkIsDemoUser())

  const abortControllerRef = useRef<AbortController | null>(null)
  const statusRef = useRef<ChatStatus>('idle')
  const activeSessionIdRef = useRef<string | null>(null)
  const lastFailedMessageRef = useRef<{
    content: string
    userMessageId: string
    assistantMessageId: string
  } | null>(null)

  const updateStatus = useCallback((next: ChatStatus) => {
    statusRef.current = next
    setStatus(next)
  }, [])

  const updateActiveSessionId = useCallback((next: string | null) => {
    activeSessionIdRef.current = next
    setActiveSessionId(next)
  }, [])

  const stopStreaming = useCallback(() => {
    const controller = abortControllerRef.current
    if (controller) {
      controller.abort()
      abortControllerRef.current = null
    }
    if (statusRef.current === 'streaming') {
      updateStatus('idle')
    }
  }, [updateStatus])

  const loadSessionMessages = useCallback(
    async (sessionId: string, signal?: AbortSignal) => {
      setIsLoadingMessages(true)
      setErrorMessage(null)
      try {
        const fetched = await fetchMessages(sessionId, signal)
        if (!signal?.aborted) {
          setMessages(fetched)
        }
      } catch (error) {
        if (signal?.aborted) return
        const msg =
          error instanceof Error
            ? error.message
            : 'Failed to load conversation messages.'
        setErrorMessage(msg)
        updateStatus(
          error instanceof ApiError && error.isRateLimited
            ? 'rate_limited'
            : 'error',
        )
      } finally {
        if (!signal?.aborted) {
          setIsLoadingMessages(false)
        }
      }
    },
    [updateStatus],
  )

  const refreshSessions = useCallback(
    async (signal?: AbortSignal): Promise<ChatSession[]> => {
      setIsLoadingSessions(true)
      try {
        const fetched = await fetchSessions(signal)
        if (!signal?.aborted) {
          setSessions(fetched)
        }
        return fetched
      } catch (error) {
        if (signal?.aborted) return []
        const msg =
          error instanceof Error ? error.message : 'Failed to load sessions.'
        setErrorMessage(msg)
        return []
      } finally {
        if (!signal?.aborted) {
          setIsLoadingSessions(false)
        }
      }
    },
    [],
  )

  const selectSession = useCallback(
    async (sessionId: string) => {
      stopStreaming()
      lastFailedMessageRef.current = null
      setErrorMessage(null)
      updateStatus('idle')
      updateActiveSessionId(sessionId)
      await loadSessionMessages(sessionId)
    },
    [loadSessionMessages, stopStreaming, updateActiveSessionId, updateStatus],
  )

  const startNewSession = useCallback(() => {
    stopStreaming()
    lastFailedMessageRef.current = null
    setErrorMessage(null)
    updateStatus('idle')
    updateActiveSessionId(null)
    setMessages([])
  }, [stopStreaming, updateActiveSessionId, updateStatus])

  const restoreUserSessions = useCallback(
    async (signal?: AbortSignal) => {
      const restored = await refreshSessions(signal)
      if (signal?.aborted) return

      if (restored.length > 0) {
        const initialSessionId = restored[0].id
        updateActiveSessionId(initialSessionId)
        await loadSessionMessages(initialSessionId, signal)
      } else {
        updateActiveSessionId(null)
        setMessages([])
      }
    },
    [loadSessionMessages, refreshSessions, updateActiveSessionId],
  )

  const loadDemoChats = useCallback(async () => {
    stopStreaming()
    lastFailedMessageRef.current = null
    setErrorMessage(null)
    updateStatus('idle')
    switchToDemoUser()
    setIsDemoUser(true)
    await restoreUserSessions()
  }, [restoreUserSessions, stopStreaming, updateStatus])

  const switchToPersonalChats = useCallback(async () => {
    stopStreaming()
    lastFailedMessageRef.current = null
    setErrorMessage(null)
    updateStatus('idle')
    switchToPersonalUser()
    setIsDemoUser(false)
    await restoreUserSessions()
  }, [restoreUserSessions, stopStreaming, updateStatus])

  const sendMessage = useCallback(
    async (rawContent: string) => {
      const content = rawContent.trim()
      if (!content || statusRef.current === 'streaming') {
        return
      }

      const controller = new AbortController()
      abortControllerRef.current = controller

      const userMessageId = createLocalId('user')
      const assistantMessageId = createLocalId('assistant')
      const nowIso = new Date().toISOString()

      lastFailedMessageRef.current = {
        content,
        userMessageId,
        assistantMessageId,
      }

      setErrorMessage(null)
      updateStatus('streaming')

      setMessages((prev) => [
        ...prev,
        {
          id: userMessageId,
          role: 'user',
          content,
          created_at: nowIso,
        },
        {
          id: assistantMessageId,
          role: 'assistant',
          content: '',
          created_at: nowIso,
        },
      ])

      const currentSessionId = activeSessionIdRef.current

      await streamChat({
        sessionId: currentSessionId,
        message: content,
        signal: controller.signal,
        onToken: (token: string) => {
          if (controller.signal.aborted) return
          setMessages((prev) =>
            prev.map((msg) =>
              msg.id === assistantMessageId
                ? { ...msg, content: msg.content + token }
                : msg,
            ),
          )
        },
        onSources: (sources: ChatSource[]) => {
          if (controller.signal.aborted) return
          setMessages((prev) =>
            prev.map((msg) =>
              msg.id === assistantMessageId ? { ...msg, sources } : msg,
            ),
          )
        },
        onDone: (payload) => {
          if (abortControllerRef.current === controller) {
            abortControllerRef.current = null
          }
          lastFailedMessageRef.current = null
          updateStatus('idle')

          const resolvedSessionId = payload?.sessionId ?? currentSessionId
          if (resolvedSessionId && resolvedSessionId !== currentSessionId) {
            updateActiveSessionId(resolvedSessionId)
          }
          // Sync session list in background (picks up newly created session title)
          void refreshSessions()
        },
        onError: (error: ApiError) => {
          if (abortControllerRef.current === controller) {
            abortControllerRef.current = null
          }
          setErrorMessage(error.message)
          updateStatus(error.isRateLimited ? 'rate_limited' : 'error')

          // Remove empty assistant placeholder on error so UI stays clean
          setMessages((prev) =>
            prev.filter(
              (msg) =>
                !(msg.id === assistantMessageId && msg.content.length === 0),
            ),
          )
        },
      })

      // Ensure abortControllerRef is cleared if stream ended via AbortError
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null
        updateStatus('idle')
      }
    },
    [refreshSessions, updateActiveSessionId, updateStatus],
  )

  const retryLastMessage = useCallback(async () => {
    if (statusRef.current === 'streaming') return

    const lastAttempt = lastFailedMessageRef.current
    if (!lastAttempt) {
      // Fallback: retry the latest user message in state if available
      const lastUserMsg = [...messages]
        .reverse()
        .find((msg) => msg.role === 'user')
      if (!lastUserMsg) return
      await sendMessage(lastUserMsg.content)
      return
    }

    // Remove the failed turn's messages before re-sending to avoid duplicate bubbles
    setMessages((prev) =>
      prev.filter(
        (msg) =>
          msg.id !== lastAttempt.userMessageId &&
          msg.id !== lastAttempt.assistantMessageId,
      ),
    )

    await sendMessage(lastAttempt.content)
  }, [messages, sendMessage])

  // Auto-restore sessions on mount and abort any in-flight request on unmount
  useEffect(() => {
    const mountController = new AbortController()
    void restoreUserSessions(mountController.signal)

    return () => {
      mountController.abort()
      abortControllerRef.current?.abort()
      abortControllerRef.current = null
    }
  }, [restoreUserSessions])

  const canRetry =
    (status === 'error' || status === 'rate_limited') &&
    (lastFailedMessageRef.current !== null ||
      messages.some((msg) => msg.role === 'user'))

  return {
    sessions,
    activeSessionId,
    messages,
    status,
    isStreaming: status === 'streaming',
    isLoadingSessions,
    isLoadingMessages,
    isDemoUser,
    errorMessage,
    canRetry,
    sendMessage,
    stopStreaming,
    retryLastMessage,
    selectSession,
    startNewSession,
    loadDemoChats,
    switchToPersonalChats,
    refreshSessions,
  }
}
