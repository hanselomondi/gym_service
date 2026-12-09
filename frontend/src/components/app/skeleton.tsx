/** Placeholder blocks shown while request-time data streams in. */
export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div className="flex animate-pulse flex-col gap-3" aria-busy="true" aria-label="Loading">
      <div className="h-10 w-64 rounded-lg bg-surface-raised" />
      {Array.from({ length: lines }, (_, i) => (
        <div key={i} className="h-14 rounded-xl bg-surface" />
      ))}
    </div>
  );
}
