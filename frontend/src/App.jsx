import StatCard from './components/StatCard'
import SessionTimeoutWarning from './components/SessionTimeoutWarning'
import {
  useEffect,
  useRef,
  useState,
} from 'react'
import {
  Activity,
  Bell,
  Building2,
  CalendarCheck,
  CalendarDays,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  Clock3,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  ShieldCheck,
  Users,
  UserRound,
  X,
} from 'lucide-react'

import { useAuth } from './context/useAuth'
import './App.css'

const navigationByRole = {
  SUPER_ADMIN: [
    {
      section: 'WORKSPACE',
      items: [
        { label: 'Dashboard', icon: LayoutDashboard },
        { label: 'Employees', icon: Users },
        { label: 'Departments', icon: Building2 },
        { label: 'Attendance', icon: CalendarCheck },
        { label: 'Leave Management', icon: CalendarDays },
        { label: 'Notifications', icon: Bell },
      ],
    },
    {
      section: 'ADMINISTRATION',
      items: [
        { label: 'User Management', icon: ShieldCheck },
        { label: 'Organization Settings', icon: Settings },
      ],
    },
  ],
  ADMIN: [
    {
      section: 'WORKSPACE',
      items: [
        { label: 'Dashboard', icon: LayoutDashboard },
        { label: 'Employees', icon: Users },
        { label: 'Departments', icon: Building2 },
        { label: 'Attendance', icon: CalendarCheck },
        { label: 'Leave Management', icon: CalendarDays },
        { label: 'Notifications', icon: Bell },
      ],
    },
    {
      section: 'PREFERENCES',
      items: [
        { label: 'Settings', icon: Settings },
      ],
    },
  ],
  HR: [
    {
      section: 'WORKSPACE',
      items: [
        { label: 'Dashboard', icon: LayoutDashboard },
        { label: 'Employees', icon: Users },
        { label: 'Attendance', icon: CalendarCheck },
        { label: 'Leave Management', icon: CalendarDays },
        { label: 'Notifications', icon: Bell },
      ],
    },
    {
      section: 'PREFERENCES',
      items: [
        { label: 'Settings', icon: Settings },
      ],
    },
  ],
  EMPLOYEE: [
    {
      section: 'MY WORKSPACE',
      items: [
        { label: 'Dashboard', icon: LayoutDashboard },
        { label: 'My Attendance', icon: CalendarCheck },
        { label: 'My Leaves', icon: CalendarDays },
        { label: 'Notifications', icon: Bell },
        { label: 'My Profile', icon: UserRound },
      ],
    },
  ],
}

const dashboardStats = [
  {
    label: 'Total Employees',
    value: '—',
    note: 'Employee data integration pending',
    icon: Users,
    color: 'blue',
  },
  {
    label: 'Present Today',
    value: '—',
    note: 'Attendance data integration pending',
    icon: CalendarCheck,
    color: 'green',
  },
  {
    label: 'Pending Leave Requests',
    value: '—',
    note: 'Leave data integration pending',
    icon: CalendarDays,
    color: 'orange',
  },
  {
    label: 'Departments',
    value: '—',
    note: 'Department data integration pending',
    icon: Building2,
    color: 'purple',
  },
]

function getInitials(username = '') {
  const parts = username.trim().split(/[\s._-]+/).filter(Boolean)

  if (parts.length === 0) return 'U'

  if (parts.length === 1) {
    return parts[0].slice(0, 2).toUpperCase()
  }

  return `${parts[0][0]}${parts[1][0]}`.toUpperCase()
}

function getUserDisplayId(user) {
  return (
    user.employee_id ||
    user.onboarding_reference ||
    user.username
  )
}

function LoginPage({ login, authError, clearAuthError }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    clearAuthError()
    setIsSubmitting(true)

    try {
      await login(username.trim(), password)
      setPassword('')
    } catch (loginError) {
      setError(loginError.message || 'Unable to log in. Please try again.')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <main className="login-page min-vh-100 d-flex align-items-center justify-content-center p-3">
      <div className="card login-card border-0 shadow-sm">
        <div className="card-body p-4 p-md-5">
          <div className="text-center mb-4">
            <div className="brand-symbol login-brand-symbol mx-auto mb-3">W</div>
            <h2 className="fw-bold text-primary mb-2">WorkSphere</h2>
            <p className="text-secondary mb-0">
              Human Resource Management System
            </p>
          </div>

          <h4 className="fw-semibold">Welcome back</h4>
          <p className="text-secondary small mb-4">
            Sign in to access your WorkSphere workspace.
          </p>

          {(error || authError) && (
            <div className="alert alert-danger" role="alert">
              {error || authError}
            </div>
          )}

          <form onSubmit={handleSubmit}>
            <div className="mb-3">
              <label htmlFor="username" className="form-label fw-semibold">
                Username
              </label>
              <input
                id="username"
                type="text"
                className="form-control form-control-lg"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                autoComplete="username"
                required
                disabled={isSubmitting}
                placeholder="Enter your username"
              />
            </div>

            <div className="mb-4">
              <label htmlFor="password" className="form-label fw-semibold">
                Password
              </label>
              <input
                id="password"
                type="password"
                className="form-control form-control-lg"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="current-password"
                required
                disabled={isSubmitting}
                placeholder="Enter your password"
              />
            </div>

            <button
              type="submit"
              className="btn btn-primary btn-lg w-100"
              disabled={isSubmitting}
            >
              {isSubmitting ? 'Signing in...' : 'Sign in'}
            </button>
          </form>

          <p className="text-secondary text-center small mt-4 mb-0">
            Secure access to your organization
          </p>
        </div>
      </div>
    </main>
  )
}


function DashboardHome({ user, onNavigate, quickActions }) {
  const organizationName =
    user.organization?.name || 'Your organization'

  return (
    <>
      <section className="welcome-panel">
        <div className="welcome-content">
          <span className="welcome-eyebrow">
            <Activity size={14} />
            ORGANIZATION OVERVIEW
          </span>

          <h1>Welcome back, {getUserDisplayId(user)}</h1>

          <p>
            Here's your WorkSphere workspace. Manage your people
            and HR operations from one place.
          </p>

          <div className="welcome-organization">
            <Building2 size={16} />
            <span>{organizationName}</span>
          </div>
        </div>

        <div className="welcome-decoration" aria-hidden="true">
          <div className="decoration-circle decoration-circle-one" />
          <div className="decoration-circle decoration-circle-two" />
          <div className="decoration-icon">
            <Users size={54} strokeWidth={1.2} />
          </div>
        </div>
      </section>

      <section className="dashboard-section">
        <div className="section-heading">
          <div>
            <h2>Organization overview</h2>
            <p>Your key workforce indicators</p>
          </div>

          <span className="section-period">
            <Clock3 size={14} />
            Live data integration pending
          </span>
        </div>

        <div className="stats-grid">
          {dashboardStats.map((stat) => (
            <StatCard key={stat.label} stat={stat} />
          ))}
        </div>

      </section>

      <section className="dashboard-bottom-grid">
        <article className="content-card activity-card">
          <div className="content-card-heading">
            <div>
              <h2>Recent activity</h2>
              <p>Latest updates from your organization</p>
            </div>

            <Activity size={20} className="heading-icon" />
          </div>

          <div className="empty-state">
            <div className="empty-state-icon">
              <FileText size={25} />
            </div>

            <h3>Activity will appear here</h3>

            <p>
              Recent employee, attendance and leave updates
              will be displayed once the activity feed is connected.
            </p>
          </div>
        </article>

        <article className="content-card quick-actions-card">
          <div className="content-card-heading">
            <div>
              <h2>Quick access</h2>
              <p>Navigate to your workspace modules</p>
            </div>
          </div>

          <div className="quick-action-list">
            {quickActions.map((action) => {
              const Icon = action.icon

              return (
                <button
                  className="quick-action"
                  key={action.label}
                  type="button"
                  onClick={() => onNavigate(action.label)}
                >
                  <span className="quick-action-icon">
                    <Icon size={18} />
                  </span>

                    <span>{action.label}</span>

                  <ChevronRight size={17} className="quick-action-arrow" />
                </button>
              )
            })}
          </div>
        </article>
      </section>
    </>
  )
}

function ModulePlaceholder({ title }) {
  return (
    <section className="module-placeholder">
      <div className="module-placeholder-icon">
        <LayoutDashboard size={30} />
      </div>

      <span className="module-status">MODULE FOUNDATION</span>

      <h1>{title}</h1>

      <p>
        The {title.toLowerCase()} interface will be implemented
        and connected to the existing WorkSphere Django APIs
        in the next development milestones.
      </p>

      <div className="module-note">
        <ShieldCheck size={18} />
        Backend permissions remain the authority for access control.
      </div>
    </section>
  )
}

function App() {
  const {
    user,
    isInitializing,
    authError,
    login,
    logout,
    clearAuthError,
    sessionWarningSeconds,
    staySignedIn,
    isRenewingSession,
    sessionActionError,
  } = useAuth()

  const [activePage, setActivePage] = useState('Dashboard')
  const [isSidebarOpen, setIsSidebarOpen] = useState(false)
  const [isLoggingOut, setIsLoggingOut] = useState(false)
  const [logoutError, setLogoutError] = useState('')
  const [isAccountMenuOpen, setIsAccountMenuOpen] = useState(false)

  const accountMenuRef = useRef(null)

  useEffect(() => {
    if (!isAccountMenuOpen) {
      return undefined
    }

    function handleOutsideClick(event) {
      if (!accountMenuRef.current?.contains(event.target)) {
        setIsAccountMenuOpen(false)
      }
    }

    function handleEscape(event) {
      if (event.key === 'Escape') {
        setIsAccountMenuOpen(false)
      }
    }

    document.addEventListener('mousedown', handleOutsideClick)
    document.addEventListener('keydown', handleEscape)

    return () => {
      document.removeEventListener('mousedown', handleOutsideClick)
      document.removeEventListener('keydown', handleEscape)
    }
  }, [isAccountMenuOpen])

  if (isInitializing) {
    return (
      <div className="app-loading">
        <div className="brand-symbol">W</div>
        <div className="spinner-border text-primary" role="status">
          <span className="visually-hidden">Loading...</span>
        </div>
        <p>Preparing your workspace...</p>
      </div>
    )
  }

  if (!user) {
    return (
      <LoginPage
        login={login}
        authError={authError}
        clearAuthError={clearAuthError}
      />
    )
  }

  const role = (user.role || '').toUpperCase()
  const navigation = navigationByRole[role] || navigationByRole.EMPLOYEE


  const quickActions = navigation
    .flatMap((group) => group.items)
    .filter((item) => item.label !== 'Dashboard')
    .slice(0, 4)
  const organizationName =
    user.organization?.name || 'WorkSphere'

  async function handleLogout() {
    setLogoutError('')
    setIsLoggingOut(true)

    try {
      await logout()
    } catch (error) {
      setLogoutError(
        error.message || 'Unable to log out. Please try again.',
      )
    } finally {
      setIsLoggingOut(false)
    }
  }

  function navigateTo(page) {
    setActivePage(page)
    setIsSidebarOpen(false)
  }

  return (
    <div className={`worksphere-layout role-theme-${role.toLowerCase()}`}>
      <SessionTimeoutWarning
        secondsRemaining={sessionWarningSeconds}
        onStaySignedIn={staySignedIn}
        isRenewing={isRenewingSession}
        error={sessionActionError}
      />
      {isSidebarOpen && (
        <button
          type="button"
          className="sidebar-backdrop"
          aria-label="Close navigation"
          onClick={() => setIsSidebarOpen(false)}
        />
      )}

      <aside className={`worksphere-sidebar ${isSidebarOpen ? 'sidebar-open' : ''}`}>
        <div className="sidebar-brand">
          <div className="brand-symbol">W</div>

          <div className="brand-copy">
            <span>WorkSphere</span>
            <small>PEOPLE MANAGEMENT</small>
          </div>

          <button
            type="button"
            className="sidebar-close"
            aria-label="Close navigation"
            onClick={() => setIsSidebarOpen(false)}
          >
            <X size={20} />
          </button>
        </div>

        <div className="sidebar-organization">
          <div className="organization-symbol">
            <Building2 size={18} />
          </div>

          <div className="organization-copy">
            <small>YOUR ORGANIZATION</small>
            <span title={organizationName}>{organizationName}</span>
          </div>
        </div>

        <nav className="sidebar-navigation" aria-label="Main navigation">
          {navigation.map((group) => (
            <div className="navigation-group" key={group.section}>
              <p className="navigation-section-title">{group.section}</p>

              {group.items.map((item) => {
                const Icon = item.icon
                const isActive = activePage === item.label

                return (
                  <button
                    type="button"
                    key={item.label}
                    className={`navigation-link ${isActive ? 'active' : ''}`}
                    onClick={() => navigateTo(item.label)}
                    aria-current={isActive ? 'page' : undefined}
                  >
                    <Icon size={19} strokeWidth={1.8} />
                    <span>{item.label}</span>

                    {isActive && (
                      <span className="active-indicator" />
                    )}
                  </button>
                )
              })}
            </div>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-help">
            <CircleHelp size={19} />
            <div>
              <strong>Need help?</strong>
              <span>WorkSphere support</span>
            </div>
          </div>

          <div className="sidebar-version">WORKSPHERE · V1</div>
        </div>
      </aside>

      <div className="worksphere-main">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="mobile-menu-button"
              aria-label="Open navigation"
              onClick={() => setIsSidebarOpen(true)}
            >
              <Menu size={22} />
            </button>

            <div className="breadcrumb">
              <span>Workspace</span>
              <ChevronRight size={15} />
              <strong>{activePage}</strong>
            </div>
          </div>

          <div className="topbar-right">
            <span className="topbar-role">
              {role.replaceAll('_', ' ')}
            </span>

            <div className="topbar-divider" />

            <div className="account-menu-container" ref={accountMenuRef}>
              <button
                type="button"
                className="account-menu-trigger"
                aria-label="Open account menu"
                aria-haspopup="menu"
                aria-expanded={isAccountMenuOpen}
                onClick={() => setIsAccountMenuOpen((previous) => !previous)}
              >
                <span className="user-avatar">
                  {getInitials(user.username)}
                </span>

                <span className="topbar-user">
                  <strong>{getUserDisplayId(user)}</strong>
                  <span>{role.replaceAll('_', ' ')}</span>
                </span>

                <ChevronDown
                  size={16}
                  className={`account-menu-chevron ${
                    isAccountMenuOpen ? 'open' : ''
                  }`}
                />
              </button>

              {isAccountMenuOpen && (
                <div className="account-dropdown" role="menu">
                  <div className="account-dropdown-header">
                    <div className="user-avatar account-dropdown-avatar">
                      {getInitials(user.username)}
                    </div>

                    <div className="account-dropdown-user">
                      <strong>{getUserDisplayId(user)}</strong>
                      <span>{role.replaceAll('_', ' ')}</span>
                    </div>
                  </div>

                  <div className="account-dropdown-divider" />

                  <button
                    type="button"
                    className="account-menu-item"
                    role="menuitem"
                    disabled
                    title="Profile page coming soon"
                  >
                    <UserRound size={17} />
                    <span>My Profile</span>
                    <small>Coming soon</small>
                  </button>

                  <button
                    type="button"
                    className="account-menu-item"
                    role="menuitem"
                    disabled
                    title="Account settings coming soon"
                  >
                    <Settings size={17} />
                    <span>Account Settings</span>
                    <small>Coming soon</small>
                  </button>

                  <div className="account-dropdown-divider" />

                  <button
                    type="button"
                    className="account-menu-item account-logout-item"
                    role="menuitem"
                    onClick={() => {
                      setIsAccountMenuOpen(false)
                      handleLogout()
                    }}
                    disabled={isLoggingOut}
                  >
                    <LogOut size={17} />
                    <span>
                      {isLoggingOut ? 'Signing out...' : 'Logout'}
                    </span>
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="workspace-content">
          {logoutError && (
            <div className="alert alert-danger" role="alert">
              {logoutError}
            </div>
          )}

          {activePage === 'Dashboard' ? (
            <DashboardHome
              user={user}
              onNavigate={navigateTo}
              quickActions={quickActions}
            />
          ) : (
            <ModulePlaceholder title={activePage} />
          )}

          <footer className="workspace-footer">
            <span>© 2026 WorkSphere</span>
            <span>Built for better people management</span>
          </footer>
        </main>
      </div>
    </div>
  )
}

export default App
