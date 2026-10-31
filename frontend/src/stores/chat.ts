import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import * as chatApi from '@/api/chat'
import { streamChat } from '@/api/sse'
import { useUserStore } from '@/stores/user'

// 前端用的消息类型
export interface ChatMessage {
  id?: number
  role: 'user' | 'assistant'
  content: string
  thought?: string[]
  createdAt: string
}

// 前端用的对话类型
export interface ChatConversation {
  id: number
  title: string
  createdAt: string
}

const CURRENT_CONV_KEY = 'zhisaotong_current_conv_id'

// 对话状态管理：对话列表从后端获取 + SSE 流式接收
export const useChatStore = defineStore('chat', () => {
  // ========== 状态 ==========
  const conversations = ref<ChatConversation[]>([])
  // 注意：ref 不支持函数惰性初始化，必须用 IIFE 立即计算初始值
  const initialConvId = (() => {
    const id = localStorage.getItem(CURRENT_CONV_KEY)
    return id ? parseInt(id, 10) : null
  })()
  const currentConvId = ref<number | null>(initialConvId)
  const messages = ref<ChatMessage[]>([])
  const isGenerating = ref(false)
  const isLoading = ref(false)

  // ========== 计算属性 ==========
  const currentConversation = computed(() => {
    return conversations.value.find(c => c.id === currentConvId.value) || null
  })

  const currentTitle = computed(() => currentConversation.value?.title || '新对话')

  // 按日期分组（今天 / 更早）
  const groupedConversations = computed(() => {
    const today = new Date()
    today.setHours(0, 0, 0, 0)
    const todayList: ChatConversation[] = []
    const earlierList: ChatConversation[] = []
    conversations.value.forEach(c => {
      const date = new Date(c.createdAt)
      if (date >= today) todayList.push(c)
      else earlierList.push(c)
    })
    return { today: todayList, earlier: earlierList }
  })

  // ========== 内部方法 ==========
  // 保存当前对话ID到 localStorage
  function saveCurrentId() {
    if (currentConvId.value) {
      localStorage.setItem(CURRENT_CONV_KEY, currentConvId.value.toString())
    } else {
      localStorage.removeItem(CURRENT_CONV_KEY)
    }
  }

  // ========== API 方法 ==========

  // 加载对话列表
  async function loadConversations() {
    isLoading.value = true
    try {
      const list = await chatApi.getConversations()
      // 后端字段 snake_case 转前端 camelCase
      conversations.value = list.map(c => ({
        id: c.id,
        title: c.title,
        createdAt: c.created_at,
      }))
    } finally {
      isLoading.value = false
    }
  }

  // 加载对话详情（含消息）
  async function loadConversation(id: number) {
    const detail = await chatApi.getConversation(id)
    messages.value = detail.messages.map(m => ({
      id: m.id,
      role: m.role,
      content: m.content,
      createdAt: m.created_at,
    }))
  }

  // 切换对话
  async function selectConversation(id: number) {
    currentConvId.value = id
    saveCurrentId()
    await loadConversation(id)
  }

  // 新建对话
  async function newConversation() {
    const conv = await chatApi.createConversation()
    const newConv: ChatConversation = {
      id: conv.id,
      title: conv.title,
      createdAt: conv.created_at,
    }
    conversations.value.unshift(newConv)
    currentConvId.value = newConv.id
    messages.value = []
    saveCurrentId()
    return newConv.id
  }

  // 删除对话
  async function deleteConversation(id: number) {
    await chatApi.deleteConversation(id)
    conversations.value = conversations.value.filter(c => c.id !== id)
    if (currentConvId.value === id) {
      if (conversations.value.length > 0) {
        await selectConversation(conversations.value[0].id)
      } else {
        currentConvId.value = null
        messages.value = []
        saveCurrentId()
      }
    }
  }

  // 确保有当前对话（页面加载时调用）
  async function ensureCurrentConversation() {
    // 先加载对话列表
    await loadConversations()

    // 如果有保存的当前对话ID，尝试加载
    if (currentConvId.value) {
      try {
        await loadConversation(currentConvId.value)
        return currentConvId.value
      } catch {
        // 对话不存在，继续往下
      }
    }

    // 如果有对话列表，选第一个
    if (conversations.value.length > 0) {
      await selectConversation(conversations.value[0].id)
      return conversations.value[0].id
    }

    // 都没有，新建一个
    return await newConversation()
  }

  // 发送消息 + SSE 流式接收
  async function sendMessage(text: string, onContent: (chunk: string) => void) {
    if (isGenerating.value) return

    const userStore = useUserStore()

    // 1. 添加用户消息到本地（乐观更新）
    const userMsg: ChatMessage = {
      role: 'user',
      content: text,
      createdAt: new Date().toISOString(),
    }
    messages.value.push(userMsg)

    // 2. 如果是新对话第一条消息，更新标题
    const userMsgCount = messages.value.filter(m => m.role === 'user').length
    if (userMsgCount === 1 && currentConvId.value) {
      try {
        await chatApi.updateConversation(currentConvId.value, { title: text.slice(0, 20) })
        const conv = conversations.value.find(c => c.id === currentConvId.value)
        if (conv) conv.title = text.slice(0, 20)
      } catch {
        // 标题更新失败不影响对话
      }
    }

    // 3. 添加 AI 消息占位（流式填充内容）
    const aiMsg: ChatMessage = {
      role: 'assistant',
      content: '',
      createdAt: new Date().toISOString(),
    }
    messages.value.push(aiMsg)
    const aiIndex = messages.value.length - 1

    isGenerating.value = true

    try {
      // 4. 调用 SSE 流式接口
      await streamChat(
        text,
        currentConvId.value,
        userStore.token,
        {
          // start 事件：后端创建对话后返回 conversation_id
          onStart: (convId) => {
            if (!currentConvId.value) {
              currentConvId.value = convId
              saveCurrentId()
              loadConversations()  // 刷新对话列表
            }
          },
          // content 事件：逐字更新 AI 消息内容
          onContent: (chunk) => {
            messages.value[aiIndex].content += chunk
            onContent(chunk)
          },
          // end 事件：流式结束，刷新对话列表
          onEnd: () => {
            loadConversations()
          },
          // error 事件：出错
          onError: (error) => {
            messages.value[aiIndex].content += `\n\n[出错] ${error}`
          },
        }
      )
    } catch (error) {
      messages.value[aiIndex].content += `\n\n[请求失败] ${error}`
    } finally {
      isGenerating.value = false
    }
  }

  return {
    // 状态
    conversations,
    currentConvId,
    messages,
    isGenerating,
    isLoading,
    // 计算属性
    currentConversation,
    currentTitle,
    groupedConversations,
    // 方法
    loadConversations,
    selectConversation,
    newConversation,
    deleteConversation,
    ensureCurrentConversation,
    sendMessage,
  }
})
