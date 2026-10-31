import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { UserInfo } from '@/api/auth'
import * as authApi from '@/api/auth'

// localStorage 的 key
const TOKEN_KEY = 'zhisaotong_token'
const USER_KEY = 'zhisaotong_user'

// 用户状态管理：登录/注册/退出 + JWT Token + localStorage 持久化
export const useUserStore = defineStore('user', () => {
  // 状态：JWT Token 和用户信息（从 localStorage 初始化）
  const token = ref<string>(localStorage.getItem(TOKEN_KEY) || '')
  // 注意：ref 不支持函数惰性初始化，必须用 IIFE 立即计算初始值
  const initialUser = (() => {
    const data = localStorage.getItem(USER_KEY)
    return data ? JSON.parse(data) : null
  })()
  const userInfo = ref<UserInfo | null>(initialUser)

  // 计算属性：是否已登录
  const isLoggedIn = computed(() => !!token.value)

  // 计算属性：用户名首字母（用于头像）
  const avatarLetter = computed(() => {
    if (!userInfo.value) return 'U'
    return userInfo.value.username.charAt(0).toUpperCase()
  })

  // 保存登录状态到 localStorage
  function saveAuth(tokenVal: string, user: UserInfo) {
    token.value = tokenVal
    userInfo.value = user
    localStorage.setItem(TOKEN_KEY, tokenVal)
    localStorage.setItem(USER_KEY, JSON.stringify(user))
  }

  // 登录：调用后端 API
  async function login(username: string, password: string) {
    const res = await authApi.login({ username, password })
    saveAuth(res.access_token, res.user)
    return res
  }

  // 注册：调用后端 API，注册成功自动登录
  async function register(username: string, password: string, confirmPassword: string, email?: string) {
    const res = await authApi.register({
      username,
      password,
      confirm_password: confirmPassword,
      email,
    })
    saveAuth(res.access_token, res.user)
    return res
  }

  // 退出登录：清除 state 和 localStorage
  function logout() {
    token.value = ''
    userInfo.value = null
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USER_KEY)
  }

  return {
    // 状态
    token,
    userInfo,
    // 计算属性
    isLoggedIn,
    avatarLetter,
    // 方法
    login,
    register,
    logout,
  }
})
