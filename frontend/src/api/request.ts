import axios, { type AxiosInstance, type InternalAxiosRequestConfig } from 'axios'
import { useUserStore } from '@/stores/user'
import router from '@/router'

// 创建 axios 实例
const request: AxiosInstance = axios.create({
  baseURL: '/api/v1',  // 所有请求前缀，vite 代理会转发到后端
  timeout: 30000,       // 30秒超时
})

// 请求拦截器：自动注入 JWT Token
request.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const userStore = useUserStore()
    if (userStore.token) {
      config.headers.Authorization = `Bearer ${userStore.token}`
    }
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// 响应拦截器：统一处理错误
request.interceptors.response.use(
  (response) => {
    // 后端统一返回格式 { code, message, data }
    const res = response.data
    if (res.code && res.code !== 200) {
      // 业务错误
      if (res.code === 401) {
        // Token 过期或无效，清除登录状态，跳转到登录页
        const userStore = useUserStore()
        userStore.logout()
        router.push('/login')
      }
      return Promise.reject(new Error(res.message || '请求失败'))
    }
    return res.data  // 直接返回 data 部分
  },
  (error) => {
    // HTTP 错误
    if (error.response?.status === 401) {
      const userStore = useUserStore()
      userStore.logout()
      router.push('/login')
    }
    const message = error.response?.data?.message || error.message || '网络错误'
    return Promise.reject(new Error(message))
  }
)

export default request
