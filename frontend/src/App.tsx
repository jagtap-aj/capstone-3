import { useEffect, useMemo, useRef, useState } from 'react'
import { ApiError, api, errorMessage, type Alert, type Device, type DeviceRegistration, type DeviceStatus, type DeviceSummary, type DeviceType, type UserProfile } from './api'
import { useAuth } from './AuthContext'
import LoginPage from './LoginPage'

type DashboardData = {
  devices: Device[]
  alerts: Alert[]
  summary: DeviceSummary
}

type DashboardState =
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'loaded'; data: DashboardData }

type RegistrationForm = {
  device_id: string
  name: string
  device_type: DeviceType
  ip_address: string
  status: DeviceStatus
}

const EMPTY_FORM: RegistrationForm = {
  device_id: '',
  name: '',
  device_type: 'router',
  ip_address: '',
  status: 'online',
}

function registrationErrorMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 409) {
    return 'A device with this ID already exists. Choose a different ID.'
  }
  if (error instanceof ApiError && error.status === 422) {
    return 'Some fields are invalid. Review the device details and try again.'
  }
  return errorMessage(error)
}

function App() {
  const { profile } = useAuth()
  if (!profile) return <LoginPage />
  return <Dashboard key={profile.username} profile={profile} />
}

function Dashboard({ profile }: { profile: UserProfile }) {
  const { logout } = useAuth()
  const [state, setState] = useState<DashboardState>({ kind: 'loading' })
  const [reloadKey, setReloadKey] = useState(0)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | DeviceStatus>('all')
  const [typeFilter, setTypeFilter] = useState<'all' | DeviceType>('all')
  const [isFormOpen, setIsFormOpen] = useState(false)
  const [form, setForm] = useState<RegistrationForm>(EMPTY_FORM)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [formError, setFormError] = useState('')
  const [successMessage, setSuccessMessage] = useState('')
  const [permissionError, setPermissionError] = useState('')
  const controllers = useRef(new Set<AbortController>())
  const isAdmin = profile.role === 'admin'

  useEffect(() => {
    const controller = new AbortController()
    controllers.current.add(controller)
    setState({ kind: 'loading' })

    async function loadDashboard() {
      try {
        const [devices, summary, alerts] = await Promise.all([
          api.listDevices(controller.signal),
          api.getSummary(controller.signal),
          api.listAlerts(controller.signal),
        ])
        if (controller.signal.aborted) return
        setState({ kind: 'loaded', data: { devices, summary, alerts } })
      } catch (error) {
        if (controller.signal.aborted) return
        setState({ kind: 'error', message: errorMessage(error) })
      } finally {
        controllers.current.delete(controller)
      }
    }

    void loadDashboard()
    return () => {
      controller.abort()
      controllers.current.delete(controller)
    }
  }, [profile.username, reloadKey])

  useEffect(() => () => {
    for (const controller of controllers.current) controller.abort()
    controllers.current.clear()
  }, [])

  const filteredDevices = useMemo(() => {
    if (state.kind !== 'loaded') return []
    const query = search.trim().toLocaleLowerCase()
    return state.data.devices.filter((device) =>
      (statusFilter === 'all' || device.status === statusFilter) &&
      (typeFilter === 'all' || device.device_type === typeFilter) &&
      (!query || [device.device_id, device.name, device.device_type, device.ip_address]
        .some((value) => value.toLocaleLowerCase().includes(query))),
    )
  }, [state, search, statusFilter, typeFilter])

  function handleUnauthorized(error: unknown): boolean {
    if (error instanceof ApiError && error.status === 401) {
      logout()
      return true
    }
    return false
  }

  async function submitRegistration(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError('')
    setPermissionError('')

    const device = {
      ...form,
      device_id: form.device_id.trim(),
      name: form.name.trim(),
      ip_address: form.ip_address.trim(),
    } satisfies DeviceRegistration
    if (!device.device_id || !device.name || !device.ip_address) {
      setFormError('Complete all required fields before registering.')
      return
    }
    if (device.device_id.length > 255 || device.name.length > 255) {
      setFormError('Device ID and name must be 255 characters or fewer.')
      return
    }

    const octets = device.ip_address.split('.')
    if (
      octets.length !== 4 ||
      octets.some((octet) =>
        !/^\d{1,3}$/.test(octet) ||
        Number(octet) > 255 ||
        (octet.length > 1 && octet.startsWith('0')),
      )
    ) {
      setFormError('Enter a valid IPv4 address, such as 192.168.1.10.')
      return
    }

    const controller = new AbortController()
    controllers.current.add(controller)
    setIsSubmitting(true)
    try {
      const registered = await api.registerDevice(device, controller.signal)
      if (controller.signal.aborted) return
      setSuccessMessage(`${registered.name} was registered successfully.`)
      setForm(EMPTY_FORM)
      setIsFormOpen(false)
      setReloadKey((value) => value + 1)
    } catch (error) {
      if (controller.signal.aborted || handleUnauthorized(error)) return
      if (error instanceof ApiError && error.status === 403) {
        setPermissionError(errorMessage(error))
      } else {
        setFormError(registrationErrorMessage(error))
      }
    } finally {
      controllers.current.delete(controller)
      if (!controller.signal.aborted) setIsSubmitting(false)
    }
  }

  async function changeStatus(device: Device, status: DeviceStatus) {
    setPermissionError('')
    const controller = new AbortController()
    controllers.current.add(controller)
    try {
      await api.updateDeviceStatus(device.device_id, status, controller.signal)
      if (controller.signal.aborted) return
      setSuccessMessage(`${device.name} status updated.`)
      setReloadKey((value) => value + 1)
    } catch (error) {
      if (controller.signal.aborted || handleUnauthorized(error)) return
      setPermissionError(errorMessage(error))
    } finally {
      controllers.current.delete(controller)
    }
  }

  function openRegistrationForm() {
    setSuccessMessage('')
    setPermissionError('')
    setFormError('')
    setForm(EMPTY_FORM)
    setIsFormOpen(true)
  }

  const data = state.kind === 'loaded' ? state.data : null

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 32 32" fill="none"><path d="M3 17h6l3-7 5 13 3-6h9" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </div>
          <div><strong>NetPulse</strong><span>Network overview</span></div>
        </div>
        <p className="sidebar-label">WORKSPACE</p>
        <div className="nav-active" aria-current="page">
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none"><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></svg>
          Dashboard
        </div>
        <div className="sidebar-bottom">
          <span className="sidebar-dot" />
          <div><strong>NetPulse</strong><span>Device monitoring</span></div>
        </div>
      </aside>

      <main className="main-content">
        <header className="page-header">
          <div>
            <p className="eyebrow">OVERVIEW</p>
            <h1>Dashboard</h1>
            <p className="subtitle">A clear view of your network devices.</p>
          </div>
          <div className="header-actions">
            <div className="header-label"><span className="header-dot" /> Network overview</div>
            <div className="profile-menu">
              <span className="profile-name">{profile.username}</span>
              <span className={`role-badge role-${profile.role}`}>{profile.role}</span>
              <button type="button" className="secondary-button logout-button" onClick={logout}>Log out</button>
            </div>
            {isAdmin && (
              <button type="button" className="primary-button add-device-button" onClick={openRegistrationForm}>
                <span aria-hidden="true">+</span> Add Device
              </button>
            )}
          </div>
        </header>

        {successMessage && <div className="success-message" role="status">{successMessage}</div>}
        {permissionError && <div className="permission-message" role="alert">{permissionError}</div>}

        <section aria-labelledby="overview-heading">
          <div className="section-heading">
            <div><h2 id="overview-heading">Device overview</h2><p>Your network at a glance</p></div>
          </div>
          <div className="cards">
            <StatCard label="Total Devices" value={data?.summary.total_devices} kind="total" />
            <StatCard label="Online Devices" value={data?.summary.online_count} kind="online" />
            <StatCard label="Offline Devices" value={data?.summary.offline_count} kind="offline" />
          </div>
        </section>

        <section className="inventory" aria-labelledby="inventory-heading" aria-busy={state.kind === 'loading'}>
          <div className="inventory-heading">
            <div><h2 id="inventory-heading">Device inventory</h2><p>All devices registered on your network</p></div>
            {data && <span className="device-count">{filteredDevices.length} of {data.devices.length} devices</span>}
          </div>
          {data && (
            <div className="inventory-filters">
              <label>
                Search devices
                <input
                  type="search"
                  value={search}
                  maxLength={255}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Name, ID, type, or IP address"
                />
              </label>
              <label>
                Status
                <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value as typeof statusFilter)}>
                  <option value="all">All statuses</option>
                  <option value="online">Online</option>
                  <option value="offline">Offline</option>
                </select>
              </label>
              <label>
                Type
                <select value={typeFilter} onChange={(event) => setTypeFilter(event.target.value as typeof typeFilter)}>
                  <option value="all">All types</option>
                  <option value="router">Router</option>
                  <option value="switch">Switch</option>
                  <option value="server">Server</option>
                </select>
              </label>
            </div>
          )}
          {state.kind === 'loading' && <div className="state-message" role="status">Loading devices...</div>}
          {state.kind === 'error' && (
            <div className="state-message error-message" role="alert">
              <strong>Unable to load dashboard</strong>
              <p>{state.message}</p>
              <button type="button" onClick={() => setReloadKey((value) => value + 1)}>Try again</button>
            </div>
          )}
          {data && filteredDevices.length === 0 && (
            <div className="state-message" role="status">
              <strong>{data.devices.length === 0 ? 'No devices found' : 'No matching devices'}</strong>
              <p>{data.devices.length === 0 ? 'Registered devices will appear here.' : 'Try adjusting your search or filters.'}</p>
            </div>
          )}
          {data && filteredDevices.length > 0 && (
            <div className="table-scroll">
              <table>
                <thead><tr><th scope="col">ID</th><th scope="col">Name</th><th scope="col">Type</th><th scope="col">IP address</th><th scope="col">Status</th></tr></thead>
                <tbody>
                  {filteredDevices.map((device) => (
                    <tr key={device.device_id}>
                      <td className="device-id">{device.device_id}</td>
                      <td className="device-name">{device.name}</td>
                      <td className="device-type">{device.device_type}</td>
                      <td className="ip-address">{device.ip_address}</td>
                      <td>
                        {isAdmin ? (
                          <label className="status-control">
                            <span className="visually-hidden">Status for {device.name}</span>
                            <select
                              className={`status-select status-${device.status}`}
                              value={device.status}
                              onChange={(event) => void changeStatus(device, event.target.value as DeviceStatus)}
                            >
                              <option value="online">Online</option>
                              <option value="offline">Offline</option>
                            </select>
                          </label>
                        ) : (
                          <span className={`status status-${device.status}`}><span aria-hidden="true" />{device.status}</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="alerts-panel" aria-labelledby="alerts-heading" aria-busy={state.kind === 'loading'}>
          <div className="inventory-heading">
            <div><h2 id="alerts-heading">Recent alerts</h2><p>Device status events from your network</p></div>
            {data && <span className="device-count">{data.alerts.length} {data.alerts.length === 1 ? 'alert' : 'alerts'}</span>}
          </div>
          {state.kind === 'loading' && <div className="alerts-empty">Loading alerts…</div>}
          {state.kind === 'error' && <div className="alerts-empty">Alerts are unavailable right now.</div>}
          {data && data.alerts.length === 0 && <div className="alerts-empty">No alerts to show.</div>}
          {data && data.alerts.length > 0 && (
            <ul className="alert-list">
              {data.alerts.map((alert, index) => (
                <li key={`${alert.device_id}-${alert.timestamp}-${index}`}>
                  <span className="alert-indicator" aria-hidden="true" />
                  <span className="alert-message">{alert.message}</span>
                  <time dateTime={alert.timestamp}>{new Date(alert.timestamp).toLocaleString()}</time>
                </li>
              ))}
            </ul>
          )}
        </section>
      </main>
      {isFormOpen && isAdmin && (
        <div className="dialog-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget && !isSubmitting) setIsFormOpen(false)
        }}>
          <section className="registration-dialog" role="dialog" aria-modal="true" aria-labelledby="registration-title">
            <div className="dialog-heading">
              <div>
                <p className="eyebrow">DEVICE INVENTORY</p>
                <h2 id="registration-title">Add a device</h2>
                <p>Enter the device details to add it to your network.</p>
              </div>
              <button
                type="button"
                className="icon-button"
                aria-label="Close registration form"
                disabled={isSubmitting}
                onClick={() => setIsFormOpen(false)}
              >×</button>
            </div>
            <form className="registration-form" onSubmit={(event) => void submitRegistration(event)}>
              <label>
                Device ID <span aria-hidden="true">*</span>
                <input
                  autoFocus
                  required
                  maxLength={255}
                  value={form.device_id}
                  onChange={(event) => setForm({ ...form, device_id: event.target.value })}
                  placeholder="router-01"
                  autoComplete="off"
                />
              </label>
              <label>
                Device name <span aria-hidden="true">*</span>
                <input
                  required
                  maxLength={255}
                  value={form.name}
                  onChange={(event) => setForm({ ...form, name: event.target.value })}
                  placeholder="Main router"
                />
              </label>
              <label>
                Device type <span aria-hidden="true">*</span>
                <select
                  required
                  value={form.device_type}
                  onChange={(event) => setForm({ ...form, device_type: event.target.value as DeviceType })}
                >
                  <option value="router">Router</option>
                  <option value="switch">Switch</option>
                  <option value="server">Server</option>
                </select>
              </label>
              <label>
                IPv4 address <span aria-hidden="true">*</span>
                <input
                  required
                  value={form.ip_address}
                  onChange={(event) => setForm({ ...form, ip_address: event.target.value })}
                  placeholder="192.168.1.10"
                  inputMode="decimal"
                  autoComplete="off"
                />
              </label>
              <label>
                Initial status
                <select
                  value={form.status}
                  onChange={(event) => setForm({ ...form, status: event.target.value as DeviceStatus })}
                >
                  <option value="online">Online</option>
                  <option value="offline">Offline</option>
                </select>
              </label>
              {formError && <p className="form-error" role="alert">{formError}</p>}
              <div className="form-actions">
                <button type="button" className="secondary-button" disabled={isSubmitting} onClick={() => setIsFormOpen(false)}>
                  Cancel
                </button>
                <button type="submit" className="primary-button" disabled={isSubmitting}>
                  {isSubmitting ? 'Registering…' : 'Register device'}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}
    </div>
  )
}

function StatCard({ label, value, kind }: { label: string; value: number | undefined; kind: 'total' | 'online' | 'offline' }) {
  return (
    <article className="stat-card">
      <div className="stat-top">
        <span>{label}</span>
        <span className={`stat-icon icon-${kind}`} aria-hidden="true">
          {kind === 'total' ? (
            <svg viewBox="0 0 24 24" fill="none"><rect x="3" y="4" width="18" height="6" rx="2" /><rect x="3" y="14" width="18" height="6" rx="2" /><path d="M7 7h.01M7 17h.01" strokeLinecap="round" strokeWidth="3" /></svg>
          ) : kind === 'online' ? (
            <svg viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9" /><path d="m8 12 3 3 5-6" strokeLinecap="round" strokeLinejoin="round" /></svg>
          ) : (
            <svg viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9" /><path d="M12 8v4m0 4h.01" strokeLinecap="round" strokeWidth="2" /></svg>
          )}
        </span>
      </div>
      <strong className="stat-value">{value ?? '—'}</strong>
      <span className="stat-caption">{kind === 'total' ? 'Registered devices' : kind === 'online' ? 'Currently online' : 'Currently offline'}</span>
    </article>
  )
}

export default App
