"use client";

import { useLocale } from "./locale-provider";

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
  headingLevel?: "h1" | "h2";
};

export function ErrorRecoveryCard({
  title,
  message,
  whatYouCanDo,
  errorCode,
  referenceId,
  onRetry,
  onReload,
  retryLabel,
  reloadLabel,
  headingLevel = "h1",
}: ErrorRecoveryCardProps) {
  const { t } = useLocale();
  const resolvedTitle = title ?? t("error.workspaceTitle");
  const resolvedRetryLabel = retryLabel ?? t("error.retryPage");
  const resolvedReloadLabel = reloadLabel ?? t("error.reloadPage");
  const hasMeta = Boolean(errorCode || referenceId);
  const hasActions = Boolean(onRetry || onReload);

  return (
    <section
      className="panel error-recovery-card"
      role="alert"
      aria-live="assertive"
    >
      {headingLevel === "h2" ? <h2>{resolvedTitle}</h2> : <h1>{resolvedTitle}</h1>}
      <p className="error-box">
        <strong>{t("error.whatHappened")}</strong> {message}
      </p>
      {whatYouCanDo ? (
        <p className="help-text">
          <strong>{t("error.whatYouCanDo")}</strong> {whatYouCanDo}
        </p>
      ) : null}
      {hasMeta ? (
        <div className="error-recovery-meta">
          {errorCode ? (
            <p className="help-text">
              <strong>{t("error.errorCode")}</strong> <code>{errorCode}</code>
            </p>
          ) : null}
          {referenceId ? (
            <p className="help-text">
              <strong>{t("error.referenceId")}</strong> <code>{referenceId}</code>
            </p>
          ) : null}
        </div>
      ) : null}
      {hasActions ? (
        <div className="toolbar error-recovery-actions">
          {onRetry ? (
            <button type="button" onClick={onRetry}>
              {resolvedRetryLabel}
            </button>
          ) : null}
          {onReload ? (
            <button type="button" className="secondary-button" onClick={onReload}>
              {resolvedReloadLabel}
            </button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
