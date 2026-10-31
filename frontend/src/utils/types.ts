// 全局类型定义

// 用户信息
export interface UserInfo {
  username: string
  loginAt: string
}

// 单条消息
export interface Message {
  role: 'user' | 'assistant'
  content: string
  thought?: string[]  // Agent思考过程步骤（仅AI消息有）
  createdAt: string
}

// 对话
export interface Conversation {
  id: number
  title: string
  createdAt: string
  messages: Message[]
}
