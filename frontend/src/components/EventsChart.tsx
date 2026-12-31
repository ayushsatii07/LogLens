import type { MinuteBucket } from "../lib/api";

function toTime(minute: string): number {
  // "2026-12-29T10:15" -> UTC milliseconds
  const [datePart, timePart] = minute.split("T");
  const [year, month, day] = datePart.split("-").map(Number);
  const [hour, min] = timePart.split(":").map(Number);
  return Date.UTC(year, month - 1, day, hour, min);
}

function toMinute(ms: number): string {
  return new Date(ms).toISOString().slice(0, 16);
}

function fillGaps(buckets: MinuteBucket[]): MinuteBucket[] {
  if (buckets.length === 0) return [];
  const counts = new Map(buckets.map((b) => [b.minute, b.count]));
  const start = toTime(buckets[0].minute);
  const end = toTime(buckets[buckets.length - 1].minute);
  const series: MinuteBucket[] = [];
  for (let t = start; t <= end && series.length < 120; t += 60_000) {
    const minute = toMinute(t);
    series.push({ minute, count: counts.get(minute) ?? 0 });
  }
  return series;
}

export default function EventsChart({ buckets, events }: { buckets: MinuteBucket[]; events: number }) {
  const series = fillGaps(buckets);
  const peak = series.reduce((max, b) => Math.max(max, b.count), 0);
  const scale = Math.max(1, peak);

  return (
    <section className="panel chart-panel" aria-labelledby="chart-title">
      <div className="panel-head">
        <h2 id="chart-title">Events per minute</h2>
        <span className="pill">{events} events</span>
        {series.length > 0 && (
          <span className="chart-note">
            {series.length} min with data · peak {peak}/min
          </span>
        )}
      </div>
      {series.length === 0 ? (
        <p className="empty">No events yet. The chart fills when the agent sends lines.</p>
      ) : (
        <div className="chart">
          <div className="chart-bars">
            {series.map((b) => (
              <div
                key={b.minute}
                className="chart-col"
                title={`${b.minute.slice(11)} UTC — ${b.count} ${b.count === 1 ? "event" : "events"}`}
              >
                <div className="chart-bar" style={{ height: `${(b.count / scale) * 100}%` }} />
              </div>
            ))}
          </div>
          <div className="chart-axis">
            <span>{series[0].minute.slice(11)} UTC</span>
            <span>{series[series.length - 1].minute.slice(11)} UTC</span>
          </div>
        </div>
      )}
    </section>
  );
}
