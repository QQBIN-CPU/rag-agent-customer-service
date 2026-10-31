<template>
  <!-- 登录/注册页 -->
  <div class="login-page">
    <div class="login-card">
      <!-- Logo 和标题 -->
      <div class="login-logo">
        <div class="icon">🤖</div>
        <h1>智扫通智能客服</h1>
        <p>基于 RAG 与 Agent 的扫地机器人智能助手</p>
      </div>

      <!-- 登录/注册切换 Tab -->
      <div class="tab-switch">
        <div class="tab" :class="{ active: activeTab === 'login' }" @click="activeTab = 'login'">
          登录
        </div>
        <div class="tab" :class="{ active: activeTab === 'register' }" @click="activeTab = 'register'">
          注册
        </div>
      </div>

      <!-- 登录表单 -->
      <div v-if="activeTab === 'login'">
        <div class="form-group">
          <label>用户名</label>
          <input v-model="loginForm.username" type="text" placeholder="请输入用户名" />
        </div>
        <div class="form-group">
          <label>密码</label>
          <input v-model="loginForm.password" type="password" placeholder="请输入密码" @keyup.enter="handleLogin" />
        </div>
        <button class="btn-primary" @click="handleLogin" :disabled="loading">
          {{ loading ? '登录中...' : '登 录' }}
        </button>
      </div>

      <!-- 注册表单 -->
      <div v-else>
        <div class="form-group">
          <label>用户名</label>
          <input v-model="registerForm.username" type="text" placeholder="3-50个字符" />
        </div>
        <div class="form-group">
          <label>密码</label>
          <input v-model="registerForm.password" type="password" placeholder="至少6个字符" />
        </div>
        <div class="form-group">
          <label>确认密码</label>
          <input v-model="registerForm.confirm" type="password" placeholder="再次输入密码" @keyup.enter="handleRegister" />
        </div>
        <button class="btn-primary" @click="handleRegister" :disabled="loading">
          {{ loading ? '注册中...' : '注 册' }}
        </button>
      </div>

      <!-- 底部提示 -->
      <div class="login-tip">
        <span @click="activeTab = activeTab === 'login' ? 'register' : 'login'">
          {{ activeTab === 'login' ? '还没有账号？立即注册' : '已有账号？立即登录' }}
        </span>
      </div>
    </div>

    <!-- Toast 提示 -->
    <div v-if="toast" class="toast">{{ toast }}</div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const userStore = useUserStore()

const activeTab = ref<'login' | 'register'>('login')
const loading = ref(false)
const toast = ref('')

const loginForm = reactive({
  username: '',
  password: '',
})

const registerForm = reactive({
  username: '',
  password: '',
  confirm: '',
})

// 显示提示
function showToast(msg: string) {
  toast.value = msg
  setTimeout(() => (toast.value = ''), 2500)
}

// 登录
async function handleLogin() {
  if (!loginForm.username.trim()) {
    showToast('请输入用户名')
    return
  }
  if (!loginForm.password) {
    showToast('请输入密码')
    return
  }
  loading.value = true
  try {
    await userStore.login(loginForm.username.trim(), loginForm.password)
    showToast('登录成功')
    router.push('/chat')
  } catch (error) {
    showToast((error as Error).message || '登录失败')
  } finally {
    loading.value = false
  }
}

// 注册
async function handleRegister() {
  if (!registerForm.username.trim() || registerForm.username.length < 3) {
    showToast('用户名至少3个字符')
    return
  }
  if (!registerForm.password || registerForm.password.length < 6) {
    showToast('密码至少6个字符')
    return
  }
  if (registerForm.password !== registerForm.confirm) {
    showToast('两次密码不一致')
    return
  }
  loading.value = true
  try {
    await userStore.register(
      registerForm.username.trim(),
      registerForm.password,
      registerForm.confirm
    )
    showToast('注册成功，已自动登录')
    router.push('/chat')
  } catch (error) {
    showToast((error as Error).message || '注册失败')
  } finally {
    loading.value = false
  }
}
</script>
