import { SkeletonLoader } from "../components/skeleton-loader";

export default function ShellLoading() {
  return (
    <div className="page shell-page">
      <section className="panel">
        <h1>Loading workspace...</h1>
        <p className="muted">Preparing mission control surfaces and operational context.</p>
        <SkeletonLoader label="Loading workspace content..." variant="panel" lines={4} />
      </section>
    </div>
  );
}
