export type DeviceType = 'router' | 'switch' | 'server'
export type DeviceStatus = 'online' | 'offline'
export type UserRole = 'admin' | 'viewer'

export type Device = {
  device_id: string
  name: string
  device_type: DeviceType
  ip_address: string
  status: DeviceStatus
}

export type DeviceRegistration = Omit<Device, 'status'> & {
  status?: DeviceStatus
}

export type DeviceSummary = {
  total_devices: number
  online_count: number
  offline_count: number
  device_types: DeviceType[]
}

export type Alert = {
  device_id: string
  message: string
  timestamp: string
}

export type UserProfile = {
  username: string
  role: UserRole
  is_active: boolean
  created_at: string
}

type RequestOptions = {
  method?: 'GET' | 'POST' | 'PATCH'
  body?: unknown
  signal?: AbortSignal
  authenticated?: boolean
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly detail: unknown,
  ) {
    super(`Request failed with status ${status}`)
    this.name = 'ApiError'
  }
}

const configuredApiBase = (import.meta.env.VITE_API_BASE_URL?.trim() || '/api').replace(/\/+$/, '')

function getApiUrl(path: string): URL {
  const base = new URL(configuredApiBase, window.location.origin)
  return new URL(`${base.pathname}/${path.replace(/^\/+/, '')}`, base.origin)
}

async function readErrorDetail(response: Response): Promise<unknown> {
  const body = await response.text()
  if (!body) return undefined

  try {
    const parsed: unknown = JSON.parse(body)
    if (typeof parsed === 'object' && parsed !== null && 'detail' in parsed) {
      return parsed.detail
    }
    return parsed
  } catch {
    return undefined
  }
}

function isDevice(value: unknown): value is Device {
  if (typeof value !== 'object' || value === null) return false
  const device = value as Record<string, unknown>
  return (
    typeof device.device_id === 'string' &&
    typeof device.name === 'string' &&
    (device.device_type === 'router' || device.device_type === 'switch' || device.device_type === 'server') &&
    typeof device.ip_address === 'string' &&
    (device.status === 'online' || device.status === 'offline')
  )
}

function isUserProfile(value: unknown): value is UserProfile {
  if (typeof value !== 'object' || value === null) return false
  const user = value as Record<string, unknown>
  return (
    typeof user.username === 'string' &&
    (user.role === 'admin' || user.role === 'viewer') &&
    typeof user.is_active === 'boolean' &&
    typeof user.created_at === 'string'
  )
}

class ApiClient {
  private accessToken: string | null = null
  private unauthorizedHandler: (() => void) | null = null

  setAccessToken(token: string | null): void {
    this.accessToken = token
  }

  setUnauthorizedHandler(handler: (() => void) | null): void {
    this.unauthorizedHandler = handler
  }

  async request<T>(
    path: string,
    options: RequestOptions,
    validate: (value: unknown) => value is T,
  ): Promise<T> {
    const url = getApiUrl(path)
    const token = options.authenticated === false ? null : this.accessToken
    const headers = new Headers()
    if (options.body !== undefined) headers.set('Content-Type', 'application/json')
    if (token && url.origin === new URL(configuredApiBase, window.location.origin).origin) {
      headers.set('Authorization', `Bearer ${token}`)
    }

    const response = await fetch(url, {
      method: options.method ?? 'GET',
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    })

    if (!response.ok) {
      const detail = await readErrorDetail(response)
      if (response.status === 401 && token !== null && token === this.accessToken) {
        this.setAccessToken(null)
        this.unauthorizedHandler?.()
      }
      throw new ApiError(response.status, detail)
    }

    const value: unknown = await response.json()
    if (!validate(value)) throw new Error('The server returned an invalid response.')
    return value
  }
}

export const apiClient = new ApiClient()

function isDeviceList(value: unknown): value is Device[] {
  return Array.isArray(value) && value.every(isDevice)
}

function isSummary(value: unknown): value is DeviceSummary {
  if (typeof value !== 'object' || value === null) return false
  const summary = value as Record<string, unknown>
  return (
    typeof summary.total_devices === 'number' &&
    typeof summary.online_count === 'number' &&
    typeof summary.offline_count === 'number' &&
    Array.isArray(summary.device_types)
  )
}

function isAlertList(value: unknown): value is Alert[] {
  return (
    Array.isArray(value) &&
    value.every((item) =>
      typeof item === 'object' &&
      item !== null &&
      typeof item.device_id === 'string' &&
      typeof item.message === 'string' &&
      typeof item.timestamp === 'string',
    )
  )
}

function isTokenResponse(value: unknown): value is { access_token: string; token_type: 'bearer' } {
  if (typeof value !== 'object' || value === null) return false
  const token = value as Record<string, unknown>
  return typeof token.access_token === 'string' && token.token_type === 'bearer'
}

export const api = {
  login(username: string, password: string, signal?: AbortSignal) {
    return apiClient.request(
      'auth/login',
      { method: 'POST', body: { username, password }, signal, authenticated: false },
      isTokenResponse,
    )
  },
  getProfile(signal?: AbortSignal) {
    return apiClient.request('auth/me', { signal }, isUserProfile)
  },
  listDevices(signal?: AbortSignal) {
    return apiClient.request('devices', { signal }, isDeviceList)
  },
  getSummary(signal?: AbortSignal) {
    return apiClient.request('devices/summary', { signal }, isSummary)
  },
  listAlerts(signal?: AbortSignal) {
    return apiClient.request('alerts', { signal }, isAlertList)
  },
  registerDevice(device: DeviceRegistration, signal?: AbortSignal) {
    return apiClient.request(
      'devices',
      { method: 'POST', body: device, signal },
      isDevice,
    )
  },
  updateDeviceStatus(deviceId: string, status: DeviceStatus, signal?: AbortSignal) {
    return apiClient.request(
      `devices/${encodeURIComponent(deviceId)}/status`,
      { method: 'PATCH', body: { status }, signal },
      isDevice,
    )
  },
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 403) return 'You do not have permission to perform this action.'
    if (error.status === 409) return 'A device with this ID already exists.'
    if (error.status === 422) return 'Some fields are invalid. Review your input and try again.'
    if (error.status >= 500) return 'The service is temporarily unavailable. Please try again.'
    return 'The request could not be completed. Please try again.'
  }
  if (error instanceof TypeError) return 'Could not reach the service. Check your connection and try again.'
  return 'An unexpected error occurred. Please try again.'
}
