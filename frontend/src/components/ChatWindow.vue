<template>
  <!-- 消息展示区：欢迎页 + 消息列表 -->
  <div class="chat-messages" ref="messagesRef">
    <!-- 欢迎页（没有消息时显示） -->
    <div v-if="messages.length === 0 && !isGenerating" class="welcome">
      <div class="welcome-icon">🤖</div>
      <h2>你好，我是智扫通智能客服</h2>
      <p>有任何扫地机器人相关的问题，都可以问我</p>
      <div class="quick-questions">
        <div
          v-for="q in quickQuestions"
          :key="q"
          class="quick-q"
          @click="$emit('quick', q)"
        >
          {{ q }}
        </div>
      </div>
    </div>

    <!-- 消息列表 -->
    <MessageBubble
      v-for="(msg, index) in messages"
      :key="index"
      :message="msg"
      :is-typing="isGenerating && index === messages.length - 1 && msg.role === 'assistant'"
    />

    <!-- AI 正在生成但还没有消息时，显示占位 -->
    <div v-if="isGenerating && messages.length > 0 && messages[messages.length - 1].role === 'user'" class="message-wrapper assistant">
      <div class="message-avatar">🤖</div>
      <div class="message-bubble">
        <div class="thought-card">
          <div class="thought-header">
            <span class="thought-title">🧠 Agent 思考过程</span>
          </div>
          <div class="thought-body">
            <div class="thought-step running">
              <span class="step-icon">⏳</span>
              <span class="step-text">任务规划中...</span>
            </div>
          </div>
        </div>
        <span class="typing-cursor"></span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch, nextTick } from 'vue'
import type { Message } from '@/utils/types'
import MessageBubble from './MessageBubble.vue'

// 组件属性
const props = defineProps<{
  messages: Message[]
  isGenerating: boolean
}>()

// 快捷问题
const quickQuestions = [
  '机器人不开机怎么办',
  '扫地机器人怎么选',
  '日常怎么维护保养',
  '吸力变小了怎么办',
]

// 消息容器引用，用于自动滚动到底部
const messagesRef = ref<HTMLElement | null>(null)

// 监听消息变化，自动滚动到底部
watch(
  () => props.messages.length,
  () => {
    nextTick(() => {
      if (messagesRef.value) {
        messagesRef.value.scrollTop = messagesRef.value.scrollHeight
      }
    })
  }
)

// 暴露滚动方法给父组件
defineExpose({
  scrollToBottom() {
    if (messagesRef.value) {
      messagesRef.value.scrollTop = messagesRef.value.scrollHeight
    }
  },
})

// 快捷问题点击事件
defineEmits<{
  (e: 'quick', text: string): void
}>()
</script>
