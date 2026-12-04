import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { api, apiClient, type UserProfile } from './api'

type AuthContextValue = {
  profile: UserProfile | null
  isSigningIn: boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [profile, setProfile] = useState<UserProfile | null>(null)
  const [isSigningIn, setIsSigningIn] = useState(false)
  const requestVersion = useRef(0)
  const loginController = useRef<AbortController | null>(null)

  const logout = useCallback(() => {
    requestVersion.current += 1
    loginController.current?.abort()
    loginController.current = null
    apiClient.setAccessToken(null)
    setProfile(null)
    setIsSigningIn(false)
  }, [])

  useEffect(() => {
    apiClient.setUnauthorizedHandler(logout)
    return () => apiClient.setUnauthorizedHandler(null)
  }, [logout])

  const login = useCallback(async (username: string, password: string) => {
    const version = ++requestVersion.current
    loginController.current?.abort()
    const controller = new AbortController()
    loginController.current = controller
    setIsSigningIn(true)
    setProfile(null)
    apiClient.setAccessToken(null)

    try {
      const tokenResponse = await api.login(username, password, controller.signal)
      if (requestVersion.current !== version || controller.signal.aborted) return

      apiClient.setAccessToken(tokenResponse.access_token)
      const user = await api.getProfile(controller.signal)
      if (requestVersion.current !== version || controller.signal.aborted) return
      setProfile(user)
    } catch (error) {
      if (requestVersion.current !== version || controller.signal.aborted) return
      apiClient.setAccessToken(null)
      setProfile(null)
      throw error
    } finally {
      if (requestVersion.current === version) {
        loginController.current = null
        setIsSigningIn(false)
      }
    }
  }, [])

  const value = useMemo(
    () => ({ profile, isSigningIn, login, logout }),
    [profile, isSigningIn, login, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used within AuthProvider')
  return context
}
