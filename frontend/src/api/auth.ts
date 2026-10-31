import request from './request'

// 用户信息类型
export interface UserInfo {
  id: number
  username: string
  email: string | null
  nickname: string | null
  avatar_url: string | null
  created_at: string
}

// 登录/注册响应
export interface AuthResponse {
  access_token: string
  token_type: string
  user: UserInfo
}

// 注册
export function register(data: { username: string; password: string; confirm_password: string; email?: string }) {
  return request.post<unknown, AuthResponse>('/auth/register', data)
}

// 登录
export function login(data: { username: string; password: string }) {
  return request.post<unknown, AuthResponse>('/auth/login', data)
}

// 获取当前用户信息
export function getCurrentUser() {
  return request.get<unknown, UserInfo>('/auth/me')
}
