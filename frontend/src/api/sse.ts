// SSE 客户端：POST 方式发送消息，流式接收响应
// 原生 EventSource 只支持 GET，对话发消息需要 POST 传内容，所以用 fetch + ReadableStream 手动解析

export interface SSEEvent {
  type: 'start' | 'content' | 'end' | 'error'
  data: unknown
}

// SSE 流式对话回调
export interface StreamCallbacks {
  onStart?: (conversationId: number) => void      // 开始事件
  onContent?: (chunk: string) => void               // 内容块（逐字）
  onEnd?: (messageId: number) => void               // 结束事件
  onError?: (error: string) => void                 // 错误事件
}

/**
 * 发送消息并流式接收 SSE 响应
 * @param message 用户消息
 * @param conversationId 对话ID（可选，不传则新建对话）
 * @param token JWT Token
 * @param callbacks 流式回调
 */
export async function streamChat(
  message: string,
  conversationId: number | null,
  token: string,
  callbacks: StreamCallbacks
): Promise<void> {
  const response = await fetch('/api/v1/chat/send', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`,
    },
    body: JSON.stringify({
      message,
      conversation_id: conversationId,
    }),
  })

  if (!response.ok) {
    const errorText = await response.text()
    callbacks.onError?.(`请求失败: ${response.status} ${errorText}`)
    return
  }

  if (!response.body) {
    callbacks.onError?.('响应体为空')
    return
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      // 把新收到的字节追加到缓冲区
      buffer += decoder.decode(value, { stream: true })

      // SSE 事件以 \n\n 分隔，逐个解析
      const events = buffer.split('\n\n')
      // 最后一个可能是不完整的事件，留到下一次
      buffer = events.pop() || ''

      for (const eventStr of events) {
        const trimmed = eventStr.trim()
        if (!trimmed) continue

        // SSE 格式：data: {json}
        const dataMatch = trimmed.match(/^data:\s*(.+)$/m)
        if (!dataMatch) continue

        try {
          const event: SSEEvent = JSON.parse(dataMatch[1])
          handleEvent(event, callbacks)
        } catch (e) {
          console.error('SSE 事件解析失败:', e, dataMatch[1])
        }
      }
    }

    // 处理缓冲区中剩余的最后一个事件
    if (buffer.trim()) {
      const dataMatch = buffer.trim().match(/^data:\s*(.+)$/m)
      if (dataMatch) {
        try {
          const event: SSEEvent = JSON.parse(dataMatch[1])
          handleEvent(event, callbacks)
        } catch (e) {
          console.error('SSE 事件解析失败:', e)
        }
      }
    }
  } catch (error) {
    callbacks.onError?.(`流式接收中断: ${error}`)
  } finally {
    reader.releaseLock()
  }
}

// 处理单个 SSE 事件
function handleEvent(event: SSEEvent, callbacks: StreamCallbacks): void {
  switch (event.type) {
    case 'start':
      callbacks.onStart?.((event.data as { conversation_id: number }).conversation_id)
      break
    case 'content':
      callbacks.onContent?.(event.data as string)
      break
    case 'end':
      callbacks.onEnd?.((event.data as { message_id: number }).message_id)
      break
    case 'error':
      callbacks.onError?.(event.data as string)
      break
  }
}
