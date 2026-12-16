
import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from 'react'

import {
  getCurrentUser,
  login as loginRequest,
  logout as logoutRequest,
  renewSession,
} from '../services/auth'

import { AuthContext } from './auth-context'

const SESSION_IDLE_TIMEOUT = 20 * 60 * 1000
const SESSION_WARNING_DURATION = 5 * 60 * 1000
const ACTIVITY_DEBOUNCE = 1000
const SESSION_RENEWAL_INTERVAL = 30 * 1000
const SESSION_CHANNEL_NAME = 'worksphere-session'

function getTimestampInMilliseconds(timestamp) {
  const parsedTimestamp = Number(timestamp)

  if (!Number.isFinite(parsedTimestamp) || parsedTimestamp <= 0) {
    return Date.now()
  }

  return parsedTimestamp * 1000
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [isInitializing, setIsInitializing] = useState(true)
  const [authError, setAuthError] = useState('')
  const [lastActivityAt, setLastActivityAt] = useState(null)
  const [sessionWarningSeconds, setSessionWarningSeconds] = useState(null)
  const [isRenewingSession, setIsRenewingSession] = useState(false)
  const [sessionActionError, setSessionActionError] = useState('')

  const lastActivityAtRef = useRef(null)
  const lastServerRenewalAtRef = useRef(null)
  const lastInputAtRef = useRef(0)
  const activityDebounceRef = useRef(null)
  const channelRef = useRef(null)
  const isRenewingRef = useRef(false)

  const updateLastActivity = useCallback((timestamp) => {
    lastActivityAtRef.current = timestamp
    setLastActivityAt(timestamp)
  }, [])

  const expireSession = useCallback((
    message = 'Your session expired due to inactivity. Please sign in again.',
  ) => {
    channelRef.current?.postMessage({
      type: 'expired',
    })

    setUser(null)
    setLastActivityAt(null)
    lastActivityAtRef.current = null
    lastServerRenewalAtRef.current = null
    setSessionWarningSeconds(null)
    setSessionActionError('')
    setAuthError(message)
  }, [])

  const renewActiveSession = useCallback(async () => {
    if (isRenewingRef.current) {
      return
    }

    isRenewingRef.current = true
    setIsRenewingSession(true)

    try {
      const response = await renewSession()

      const renewedAt = getTimestampInMilliseconds(
        response.session_last_activity,
      )

      lastServerRenewalAtRef.current = renewedAt
      updateLastActivity(renewedAt)
      setSessionWarningSeconds(null)
      setSessionActionError('')

      channelRef.current?.postMessage({
        type: 'activity',
        timestamp: renewedAt,
      })
    } catch (error) {
      if (error.status === 401 || error.status === 403) {
        expireSession()
      } else {
        setSessionActionError(
          'Unable to renew your session. Please check your connection and try again.',
        )
      }
    } finally {
      isRenewingRef.current = false
      setIsRenewingSession(false)
    }
  }, [expireSession, updateLastActivity])

  useEffect(() => {
    let isMounted = true

    async function restoreSession() {
      try {
        const currentUser = await getCurrentUser()

        if (isMounted) {
          const restoredActivity = getTimestampInMilliseconds(
            currentUser.session_last_activity,
          )

          lastActivityAtRef.current = restoredActivity
          lastServerRenewalAtRef.current = restoredActivity

          setLastActivityAt(restoredActivity)
          setUser(currentUser)
        }
      } catch (error) {
        if (isMounted) {
          if (error.status === 401) {
            setAuthError(
              'Your session expired. Please sign in again.',
            )
          } else if (error.status !== 403) {
            setAuthError(
              'Unable to connect to WorkSphere. Please check that the backend server is running.',
            )
          }
        }
      } finally {
        if (isMounted) {
          setIsInitializing(false)
        }
      }
    }

    restoreSession()

    return () => {
      isMounted = false
    }
  }, [])

  useEffect(() => {
    if (!user) {
      return undefined
    }

    if (typeof BroadcastChannel === 'undefined') {
      return undefined
    }

    const channel = new BroadcastChannel(SESSION_CHANNEL_NAME)

    channelRef.current = channel

    channel.onmessage = (event) => {
      const message = event.data

      if (message?.type === 'activity') {
        const timestamp = Number(message.timestamp)

        if (Number.isFinite(timestamp)) {
          updateLastActivity(timestamp)
        }
      }

      if (message?.type === 'logout' || message?.type === 'expired') {
        setUser(null)
        setLastActivityAt(null)
        lastActivityAtRef.current = null
        lastServerRenewalAtRef.current = null
        setSessionWarningSeconds(null)
        setSessionActionError('')

        if (message.type === 'expired') {
          setAuthError(
            'Your session expired due to inactivity. Please sign in again.',
          )
        } else {
          setAuthError('')
        }
      }
    }

    return () => {
      channel.close()

      if (channelRef.current === channel) {
        channelRef.current = null
      }
    }
  }, [user, updateLastActivity])

  useEffect(() => {
    if (!user) {
      return undefined
    }

    function handleActivity() {
      const now = Date.now()

      // Avoid excessive updates from frequent browser events.
      if (now - lastInputAtRef.current < 1000) {
        return
      }

      lastInputAtRef.current = now

      updateLastActivity(now)
      setSessionActionError('')

      channelRef.current?.postMessage({
        type: 'activity',
        timestamp: now,
      })

      if (activityDebounceRef.current) {
        clearTimeout(activityDebounceRef.current)
      }

      activityDebounceRef.current = setTimeout(() => {
        const lastServerRenewal = lastServerRenewalAtRef.current

        if (
          lastServerRenewal === null ||
          Date.now() - lastServerRenewal >= SESSION_RENEWAL_INTERVAL
        ) {
          renewActiveSession()
        }
      }, ACTIVITY_DEBOUNCE)
    }

    const activityEvents = [
      'pointerdown',
      'keydown',
      'touchstart',
      'wheel',
      'scroll',
    ]

    activityEvents.forEach((eventName) => {
      window.addEventListener(eventName, handleActivity, {
        passive: true,
      })
    })

    return () => {
      activityEvents.forEach((eventName) => {
        window.removeEventListener(eventName, handleActivity)
      })

      if (activityDebounceRef.current) {
        clearTimeout(activityDebounceRef.current)
        activityDebounceRef.current = null
      }
    }
  }, [user, renewActiveSession, updateLastActivity])

  useEffect(() => {
    if (!user || lastActivityAt === null) {
      return undefined
    }

    function checkSessionTimeout() {
      const elapsed = Date.now() - lastActivityAtRef.current
      const remaining = SESSION_IDLE_TIMEOUT - elapsed

      if (remaining <= 0) {
        expireSession()
        return
      }

      if (remaining <= SESSION_WARNING_DURATION) {
        setSessionWarningSeconds(
          Math.ceil(remaining / 1000),
        )
      } else {
        setSessionWarningSeconds(null)
      }
    }

    checkSessionTimeout()

    const intervalId = setInterval(checkSessionTimeout, 1000)

    return () => {
      clearInterval(intervalId)
    }
  }, [user, lastActivityAt, expireSession])

  async function login(username, password) {
    setAuthError('')
    setSessionActionError('')

    const authenticatedUser = await loginRequest(username, password)

    const loginActivity = getTimestampInMilliseconds(
      authenticatedUser.session_last_activity,
    )

    lastActivityAtRef.current = loginActivity
    lastServerRenewalAtRef.current = loginActivity

    setLastActivityAt(loginActivity)
    setSessionWarningSeconds(null)
    setUser(authenticatedUser)

    return authenticatedUser
  }

  async function logout() {
    await logoutRequest()

    channelRef.current?.postMessage({
      type: 'logout',
    })

    setUser(null)
    setLastActivityAt(null)
    lastActivityAtRef.current = null
    lastServerRenewalAtRef.current = null
    setSessionWarningSeconds(null)
    setSessionActionError('')
    setAuthError('')
  }

  async function staySignedIn() {
    await renewActiveSession()
  }

  function clearAuthError() {
    setAuthError('')
  }

  const value = {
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
  }

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  )
}
