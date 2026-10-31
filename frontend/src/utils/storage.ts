// localStorage 封装：统一管理所有本地存储的 key 和读写操作

import type { UserInfo, Conversation } from './types'

// localStorage 的 key 常量
const STORAGE_KEYS = {
  USER: 'zhisaotong_user',
  CONVERSATIONS: 'zhisaotong_conversations',
  CURRENT_CONV_ID: 'zhisaotong_current_conv_id',
} as const

// ========== 用户信息 ==========
export function getUser(): UserInfo | null {
  try {
    const data = localStorage.getItem(STORAGE_KEYS.USER)
    return data ? JSON.parse(data) : null
  } catch {
    return null
  }
}

export function saveUser(user: UserInfo): void {
  localStorage.setItem(STORAGE_KEYS.USER, JSON.stringify(user))
}

export function clearUser(): void {
  localStorage.removeItem(STORAGE_KEYS.USER)
}

// ========== 对话列表 ==========
export function getConversations(): Conversation[] {
  try {
    const data = localStorage.getItem(STORAGE_KEYS.CONVERSATIONS)
    return data ? JSON.parse(data) : []
  } catch {
    return []
  }
}

export function saveConversations(convs: Conversation[]): void {
  localStorage.setItem(STORAGE_KEYS.CONVERSATIONS, JSON.stringify(convs))
}

// ========== 当前对话ID ==========
export function getCurrentConvId(): number | null {
  const id = localStorage.getItem(STORAGE_KEYS.CURRENT_CONV_ID)
  return id ? parseInt(id, 10) : null
}

export function saveCurrentConvId(id: number | null): void {
  if (id === null) {
    localStorage.removeItem(STORAGE_KEYS.CURRENT_CONV_ID)
  } else {
    localStorage.setItem(STORAGE_KEYS.CURRENT_CONV_ID, id.toString())
  }
}
