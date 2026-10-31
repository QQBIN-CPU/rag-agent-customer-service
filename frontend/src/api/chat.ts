import request from './request'

// 对话类型
export interface Conversation {
  id: number
  title: string
  created_at: string
  updated_at: string
}

// 消息类型
export interface Message {
  id: number
  conversation_id: number
  role: 'user' | 'assistant'
  content: string
  tool_calls: unknown | null
  created_at: string
}

// 对话详情（含消息）
export interface ConversationDetail extends Conversation {
  messages: Message[]
}

// 获取对话列表
export function getConversations() {
  return request.get<unknown, Conversation[]>('/chat/conversations')
}

// 新建对话
export function createConversation(data?: { title?: string }) {
  return request.post<unknown, Conversation>('/chat/conversations', data || {})
}

// 获取对话详情（含消息）
export function getConversation(id: number) {
  return request.get<unknown, ConversationDetail>(`/chat/conversations/${id}`)
}

// 更新对话标题
export function updateConversation(id: number, data: { title: string }) {
  return request.put<unknown, Conversation>(`/chat/conversations/${id}`, data)
}

// 删除对话
export function deleteConversation(id: number) {
  return request.delete<unknown, void>(`/chat/conversations/${id}`)
}
