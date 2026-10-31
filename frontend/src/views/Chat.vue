<template>
  <!-- 对话主页面：左侧栏 + 右侧对话区 -->
  <div class="chat-page active">
    <!-- 左侧边栏 -->
    <Sidebar />

    <!-- 右侧对话主区域 -->
    <div class="chat-main">
      <!-- 顶部标题栏 -->
      <div class="chat-header">
        <div class="chat-title">{{ chatStore.currentTitle }}</div>
        <div class="chat-status">在线</div>
      </div>

      <!-- 加载中提示 -->
      <div v-if="chatStore.isLoading && chatStore.messages.length === 0" class="loading-tip">
        加载中...
      </div>

      <!-- 消息展示区 -->
      <ChatWindow
        v-else
        ref="chatWindowRef"
        :messages="chatStore.messages"
        :is-generating="chatStore.isGenerating"
        @quick="handleQuick"
      />

      <!-- 底部输入区 -->
      <ChatInput
        ref="chatInputRef"
        :disabled="chatStore.isGenerating"
        @send="handleSend"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, nextTick } from 'vue'
import { useChatStore } from '@/stores/chat'
import Sidebar from '@/components/Sidebar.vue'
import ChatWindow from '@/components/ChatWindow.vue'
import ChatInput from '@/components/ChatInput.vue'

const chatStore = useChatStore()
const chatWindowRef = ref<InstanceType<typeof ChatWindow> | null>(null)
const chatInputRef = ref<InstanceType<typeof ChatInput> | null>(null)

// 页面加载时：加载对话列表 + 确保有当前对话
onMounted(async () => {
  await chatStore.ensureCurrentConversation()
})

// 发送消息
async function handleSend(text: string) {
  // 调用 store 的 sendMessage，onContent 回调中实时滚动
  await chatStore.sendMessage(text, () => {
    nextTick(() => {
      chatWindowRef.value?.scrollToBottom()
    })
  })
  // 回复完成后滚动到底部并聚焦输入框
  nextTick(() => {
    chatWindowRef.value?.scrollToBottom()
    chatInputRef.value?.focus()
  })
}

// 快捷问题
function handleQuick(text: string) {
  handleSend(text)
}
</script>

<style scoped>
.loading-tip {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #999;
  font-size: 14px;
}
</style>
