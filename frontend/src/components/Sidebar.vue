<template>
  <!-- 左侧边栏：品牌标识、新建对话、对话历史列表、用户信息 -->
  <div class="sidebar">
    <!-- 品牌标识 -->
    <div class="sidebar-header">
      <div class="brand">
        <span class="icon">🤖</span>
        <h2>智扫通</h2>
      </div>
    </div>

    <!-- 新建对话按钮 -->
    <div class="new-chat-btn" @click="handleNewChat">
      <span>＋</span> 新建对话
    </div>

    <!-- 对话历史列表 -->
    <div class="conv-list">
      <div v-if="chatStore.isLoading" class="conv-empty">
        加载中...
      </div>
      <div v-else-if="conversations.length === 0" class="conv-empty">
        还没有对话，点击上方新建
      </div>

      <template v-else>
        <!-- 今天的对话 -->
        <div v-if="grouped.today.length > 0">
          <div class="conv-group-title">今天</div>
          <div
            v-for="conv in grouped.today"
            :key="conv.id"
            class="conv-item"
            :class="{ active: conv.id === currentConvId }"
            @click="handleSelect(conv.id)"
          >
            <span class="conv-icon">💬</span>
            <span class="conv-title">{{ conv.title }}</span>
            <span class="conv-del" @click.stop="handleDelete(conv.id)">🗑</span>
          </div>
        </div>

        <!-- 更早的对话 -->
        <div v-if="grouped.earlier.length > 0">
          <div class="conv-group-title">更早</div>
          <div
            v-for="conv in grouped.earlier"
            :key="conv.id"
            class="conv-item"
            :class="{ active: conv.id === currentConvId }"
            @click="handleSelect(conv.id)"
          >
            <span class="conv-icon">💬</span>
            <span class="conv-title">{{ conv.title }}</span>
            <span class="conv-del" @click.stop="handleDelete(conv.id)">🗑</span>
          </div>
        </div>
      </template>
    </div>

    <!-- 底部用户信息 -->
    <div class="sidebar-footer" @click="handleLogout">
      <div class="avatar">{{ userStore.avatarLetter }}</div>
      <div class="user-info">
        <div class="user-name">{{ userStore.userInfo?.username }}</div>
        <div class="user-role">普通用户</div>
      </div>
      <span class="logout">⏻</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useChatStore } from '@/stores/chat'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const chatStore = useChatStore()
const userStore = useUserStore()

// 对话列表
const conversations = computed(() => chatStore.conversations)
const currentConvId = computed(() => chatStore.currentConvId)
const grouped = computed(() => chatStore.groupedConversations)

// 新建对话
async function handleNewChat() {
  await chatStore.newConversation()
}

// 切换对话
async function handleSelect(id: number) {
  await chatStore.selectConversation(id)
}

// 删除对话
async function handleDelete(id: number) {
  if (confirm('确定删除这个对话吗？')) {
    await chatStore.deleteConversation(id)
  }
}

// 退出登录
function handleLogout() {
  if (confirm('确定退出登录吗？')) {
    userStore.logout()
    router.push('/login')
  }
}
</script>
