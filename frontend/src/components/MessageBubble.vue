<template>
  <!-- 单条消息气泡：用户消息右对齐，AI消息左对齐 -->
  <div class="message-wrapper" :class="message.role">
    <div class="message-avatar">
      {{ message.role === 'user' ? '👤' : '🤖' }}
    </div>
    <div class="message-bubble">
      <!-- AI 消息显示思考过程卡片 -->
      <ThoughtCard v-if="message.role === 'assistant' && message.thought" :steps="message.thought" />
      <!-- 消息内容（支持换行） -->
      <span>{{ message.content }}</span>
      <!-- 正在生成时显示打字光标 -->
      <span v-if="isTyping" class="typing-cursor"></span>
    </div>
  </div>
</template>

<script setup lang="ts">
import type { Message } from '@/utils/types'
import ThoughtCard from './ThoughtCard.vue'

// 组件属性
defineProps<{
  message: Message
  isTyping?: boolean  // 是否正在打字（仅最后一条AI消息为true）
}>()
</script>
