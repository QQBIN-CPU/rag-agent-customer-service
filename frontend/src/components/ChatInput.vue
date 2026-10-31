<template>
  <!-- 底部输入区：输入框 + 发送按钮 -->
  <div class="chat-input-area">
    <div class="input-wrapper" :class="{ focused: isFocused }">
      <textarea
        v-model="inputText"
        ref="inputRef"
        placeholder="输入你的问题，回车发送，Shift+回车换行"
        :rows="1"
        :disabled="disabled"
        @keydown="handleKeydown"
        @focus="isFocused = true"
        @blur="isFocused = false"
        @input="autoResize"
      ></textarea>
      <button
        class="send-btn"
        :disabled="disabled || !inputText.trim()"
        @click="handleSend"
      >
        ➤
      </button>
    </div>
    <div class="input-tip">
      智扫通可能会出错，请核实重要信息 · 对话已自动保存
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, nextTick } from 'vue'

const props = defineProps<{
  disabled?: boolean
}>()

const emit = defineEmits<{
  (e: 'send', text: string): void
}>()

const inputText = ref('')
const inputRef = ref<HTMLTextAreaElement | null>(null)
const isFocused = ref(false)

// 发送消息
function handleSend() {
  const text = inputText.value.trim()
  if (!text || props.disabled) return
  emit('send', text)
  inputText.value = ''
  nextTick(() => autoResize())
}

// 键盘事件：回车发送，Shift+回车换行
function handleKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    handleSend()
  }
}

// 输入框自动调整高度
function autoResize() {
  const el = inputRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = Math.min(el.scrollHeight, 120) + 'px'
}

// 暴露聚焦方法
defineExpose({
  focus() {
    inputRef.value?.focus()
  },
})
</script>
