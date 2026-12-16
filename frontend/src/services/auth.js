
const API_BASE_URL = '/api/accounts/'

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function readResponse(response) {
  const contentType = response.headers.get('content-type') || ''

  if (contentType.includes('application/json')) {
    return response.json()
  }

  const responseText = await response.text()

  return {
    detail: responseText || 'The request could not be completed.',
  }
}

function getErrorMessage(data, fallback) {
  if (typeof data?.detail === 'string') {
    return data.detail
  }

  return fallback
}

async function getCsrfToken() {
  const response = await fetch(`${API_BASE_URL}csrf/`, {
    method: 'GET',
    credentials: 'include',
  })

  const data = await readResponse(response)

  if (!response.ok) {
    throw new ApiError(
      getErrorMessage(data, 'Unable to initialize security verification.'),
      response.status,
    )
  }

  const csrfCookie = document.cookie
    .split('; ')
    .find((cookie) => cookie.startsWith('csrftoken='))

  if (!csrfCookie) {
    throw new ApiError(
      'CSRF cookie was not found. Please refresh the page and try again.',
      0,
    )
  }

  return decodeURIComponent(
    csrfCookie.substring('csrftoken='.length),
  )
}

export async function login(username, password) {
  const csrfToken = await getCsrfToken()

  const response = await fetch(`${API_BASE_URL}login/`, {
    method: 'POST',
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      'X-CSRFToken': csrfToken,
    },
    body: JSON.stringify({
      username,
      password,
    }),
  })

  const data = await readResponse(response)

  if (!response.ok) {
    throw new ApiError(
      getErrorMessage(data, 'Login failed. Please try again.'),
      response.status,
    )
  }

  return data.user
}

export async function getCurrentUser() {
  const response = await fetch(`${API_BASE_URL}me/`, {
    method: 'GET',
    credentials: 'include',
  })

  const data = await readResponse(response)

  if (!response.ok) {
    throw new ApiError(
      getErrorMessage(data, 'Unable to retrieve the current user.'),
      response.status,
    )
  }

  return data
}

export async function renewSession() {
  const csrfToken = await getCsrfToken()

  const response = await fetch(`${API_BASE_URL}session-activity/`, {
    method: 'POST',
    credentials: 'include',
    headers: {
      'X-CSRFToken': csrfToken,
    },
  })

  const data = await readResponse(response)

  if (!response.ok) {
    throw new ApiError(
      getErrorMessage(data, 'Unable to renew your session.'),
      response.status,
    )
  }

  return data
}

export async function logout() {
  const csrfToken = await getCsrfToken()

  const response = await fetch(`${API_BASE_URL}logout/`, {
    method: 'POST',
    credentials: 'include',
    headers: {
      'X-CSRFToken': csrfToken,
    },
  })

  const data = await readResponse(response)

  if (!response.ok) {
    throw new ApiError(
      getErrorMessage(data, 'Logout failed. Please try again.'),
      response.status,
    )
  }

  return data
}
