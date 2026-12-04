import { useState } from 'react'
import { useAuth } from './AuthContext'

export default function LoginPage() {
  const { isSigningIn, login } = useAuth()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    const submittedPassword = password
    setPassword('')
    try {
      await login(username.trim(), submittedPassword)
    } catch {
      setError('Unable to sign in. Check your username and password, then try again.')
    }
  }

  return (
    <main className="login-page">
      <div className="login-backdrop login-backdrop-one" aria-hidden="true" />
      <div className="login-backdrop login-backdrop-two" aria-hidden="true" />
      <section className="login-layout" aria-labelledby="login-title">
        <div className="login-intro">
          <div className="login-brand">
            <span className="login-brand-mark" aria-hidden="true">
              <svg viewBox="0 0 32 32" fill="none">
                <path d="M3 17h6l3-7 5 13 3-6h9" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </span>
            <span>NetPulse</span>
          </div>
          <p className="login-kicker">NETWORK OPERATIONS</p>
          <h1 id="login-title">Your network,<br />in clear view.</h1>
          <p className="login-description">
            Sign in to monitor device health, investigate alerts, and keep your
            infrastructure moving.
          </p>
          <div className="login-signal" aria-hidden="true">
            <span /><span /><span /><span /><span /><span /><span /><span /><span />
          </div>
          <p className="login-intro-caption">One pulse. Every connection.</p>
        </div>

        <div className="login-card">
          <div className="login-card-heading">
            <p className="login-kicker">WELCOME BACK</p>
            <h2>Sign in to NetPulse</h2>
            <p>Use your administrator or viewer account.</p>
          </div>

          <form className="login-form" onSubmit={submit}>
            <label htmlFor="login-username">Username</label>
            <input
              id="login-username"
              name="username"
              type="text"
              autoComplete="username"
              autoCapitalize="none"
              maxLength={255}
              required
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              disabled={isSigningIn}
            />

            <label htmlFor="login-password">Password</label>
            <div className="password-field">
              <input
                id="login-password"
                name="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                maxLength={1024}
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                disabled={isSigningIn}
              />
              <button
                className="password-toggle"
                type="button"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                aria-pressed={showPassword}
                onClick={() => setShowPassword((shown) => !shown)}
                disabled={isSigningIn}
              >
                {showPassword ? 'Hide' : 'Show'}
              </button>
            </div>

            {error && <p className="login-error" role="alert">{error}</p>}

            <button className="login-submit" type="submit" disabled={isSigningIn}>
              {isSigningIn ? (
                <>
                  <span className="login-spinner" aria-hidden="true" />
                  Signing in…
                </>
              ) : 'Sign in'}
            </button>
          </form>

          <p className="login-security-note">
            <span aria-hidden="true">●</span>
            Your session stays private on this device.
          </p>
        </div>
      </section>
      <footer className="login-footer">NETPULSE <span>•</span> NETWORK OVERVIEW</footer>
    </main>
  )
}
