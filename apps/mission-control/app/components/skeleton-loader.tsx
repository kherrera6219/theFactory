export type SkeletonLoaderProps = {
  label?: string;
  lines?: number;
  variant?: "panel" | "list" | "cards";
  className?: string;
};

const LINE_WIDTH_CLASSES = [
  "skeleton-line-title",
  "skeleton-line-full",
  "skeleton-line-medium",
  "skeleton-line-short",
] as const;

export function SkeletonLoader({
  label = "Loading workspace...",
  lines,
  variant = "panel",
  className,
}: SkeletonLoaderProps) {
  const defaultLines = variant === "panel" ? 4 : 3;
  const count = Math.max(1, Math.floor(lines ?? defaultLines));
  const indices = Array.from({ length: count }, (_, idx) => idx);
  const rootClassName = className ? `skeleton-region ${className}` : "skeleton-region";

  return (
    <div
      className={rootClassName}
      role="status"
      aria-busy="true"
      aria-live="polite"
    >
      <span className="sr-only">{label}</span>

      {variant === "cards" ? (
        <div className="skeleton-grid" aria-hidden="true">
          {indices.map((idx) => (
            <div key={idx} className="skeleton-card">
              <span className="skeleton-line skeleton-line-title" />
              <span className="skeleton-line skeleton-line-full" />
              <span className="skeleton-line skeleton-line-short" />
            </div>
          ))}
        </div>
      ) : null}

      {variant === "list" ? (
        <div className="skeleton-list" aria-hidden="true">
          {indices.map((idx) => (
            <div key={idx} className="skeleton-card">
              <span className="skeleton-line skeleton-line-title" />
              <span className="skeleton-line skeleton-line-medium" />
            </div>
          ))}
        </div>
      ) : null}

      {variant === "panel" ? (
        <div className="skeleton-stack" aria-hidden="true">
          {indices.map((idx) => (
            <span
              key={idx}
              className={`skeleton-line ${LINE_WIDTH_CLASSES[idx % LINE_WIDTH_CLASSES.length]}`}
            />
          ))}
        </div>
      ) : null}
    </div>
  );
}
