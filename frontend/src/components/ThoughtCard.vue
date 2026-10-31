<template>
  <!-- Agent 思考过程卡片：展示任务规划、工具调用等步骤，可折叠 -->
  <div class="thought-card" :class="{ collapsed: !expanded }">
    <div class="thought-header" @click="expanded = !expanded">
      <span class="thought-title">🧠 Agent 思考过程</span>
      <span class="thought-toggle">▼</span>
    </div>
    <div class="thought-body">
      <div
        v-for="(step, index) in steps"
        :key="index"
        class="thought-step done"
      >
        <span class="step-icon">✓</span>
        <span class="step-text">{{ step }}</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

// 组件属性：思考步骤列表
defineProps<{
  steps: string[]
}>()

// 默认展开
const expanded = ref(true)
</script>
