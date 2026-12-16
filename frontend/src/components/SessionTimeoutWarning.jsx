
function formatRemainingTime(totalSeconds) {
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60

  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
}

function SessionTimeoutWarning({
  secondsRemaining,
  onStaySignedIn,
  isRenewing,
  error,
}) {
  if (secondsRemaining === null) {
    return null
  }

  return (
    <div
      className="modal d-block"
      role="alertdialog"
      onPointerDown={(event) => event.stopPropagation()}
      aria-modal="true"
      aria-labelledby="session-timeout-title"
      aria-describedby="session-timeout-description"
      style={{
        backgroundColor: 'rgba(0, 0, 0, 0.5)',
        zIndex: 1055,
      }}
    >
      <div className="modal-dialog modal-dialog-centered">
        <div className="modal-content">
          <div className="modal-header">
            <h2
              className="modal-title fs-5"
              id="session-timeout-title"
            >
              Session timeout warning
            </h2>
          </div>

          <div className="modal-body">
            <p id="session-timeout-description">
              You have been inactive for some time. For your
              security, WorkSphere will automatically sign you
              out when the countdown reaches zero.
            </p>

            <div
              className="text-center my-3"
              aria-live="polite"
              aria-atomic="true"
            >
              <div className="text-body-secondary small">
                Time remaining
              </div>

              <div className="fs-2 fw-semibold">
                {formatRemainingTime(secondsRemaining)}
              </div>
            </div>

            {error && (
              <div className="alert alert-danger mb-0" role="alert">
                {error}
              </div>
            )}
          </div>

          <div className="modal-footer">
            <button
              type="button"
              className="btn btn-primary"
              onClick={onStaySignedIn}
              disabled={isRenewing}
            >
              {isRenewing
                ? 'Renewing session...'
                : 'Stay signed in'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

export default SessionTimeoutWarning
