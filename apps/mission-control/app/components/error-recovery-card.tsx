"use client";

export type ErrorRecoveryCardProps = {
  title?: string;
  message: string;
  whatYouCanDo?: string;
  errorCode?: string;
  referenceId?: string;
  onRetry?: () => void;
  onReload?: () => void;
  retryLabel?: string;
  reloadLabel?: string;
};

export function ErrorRecoveryCard({
  title = "Workspace Error",
  message,
  whatYouCanDo,
  errorCode,
  referenceId,
  onRetry,
  onReload,
  retryLabel = "Retry Page",
  reloadLabel = "Reload Page",
}: ErrorRecoveryCardProps) {
  const hasMeta = Boolean(errorCode || referenceId);
  const hasActions = Boolean(onRetry || onReload);

  return (
    <section
      className="panel error-recovery-card"
      role="alert"
      aria-live="assertive"
    >
      <h1>{title}</h1>
      <p className="error-box">
        <strong>What happened:</strong> {message}
      </p>
      {whatYouCanDo ? (
        <p className="help-text">
          <strong>What you can do:</strong> {whatYouCanDo}
        </p>
      ) : null}
      {hasMeta ? (
        <div className="error-recovery-meta">
          {errorCode ? (
            <p className="help-text">
              <strong>Error code:</strong> <code>{errorCode}</code>
            </p>
          ) : null}
          {referenceId ? (
            <p className="help-text">
              <strong>Reference ID:</strong> <code>{referenceId}</code>
            </p>
          ) : null}
        </div>
      ) : null}
      {hasActions ? (
        <div className="toolbar error-recovery-actions">
          {onRetry ? (
            <button type="button" onClick={onRetry}>
              {retryLabel}
            </button>
          ) : null}
          {onReload ? (
            <button type="button" className="secondary-button" onClick={onReload}>
              {reloadLabel}
            </button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
