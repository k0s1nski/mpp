import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { shortDay } from "../format";

export type ChartPoint = { date: string; value: number };
export type ChartMarker = { date: string; label: string };

type LineChartProps = {
  points: ChartPoint[];
  /** Dashed comparison series sharing the same dates (e.g. invested amount). */
  comparison?: ChartPoint[];
  comparisonLabel?: string;
  /** Horizontal reference line (e.g. average cost per share). */
  reference?: { value: number; label: string };
  markers?: ChartMarker[];
  formatValue: (value: number) => string;
  label: string;
  height?: number;
};

const PAD = { top: 16, right: 12, bottom: 26, left: 12 };

export default function LineChart({
  points,
  comparison,
  comparisonLabel,
  reference,
  markers = [],
  formatValue,
  label,
  height = 260,
}: LineChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(720);
  const [active, setActive] = useState<number | null>(null);

  useEffect(() => {
    const element = containerRef.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(240, entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const geometry = useMemo(() => {
    const values = [
      ...points.map((point) => point.value),
      ...(comparison ?? []).map((point) => point.value),
      ...(reference ? [reference.value] : []),
    ];
    const low = Math.min(...values);
    const high = Math.max(...values);
    const margin = (high - low || Math.abs(high) || 1) * 0.08;
    const min = low - margin;
    const max = high + margin;
    const innerWidth = width - PAD.left - PAD.right;
    const innerHeight = height - PAD.top - PAD.bottom;
    const x = (index: number) => PAD.left + (points.length === 1 ? innerWidth / 2 : (index / (points.length - 1)) * innerWidth);
    const y = (value: number) => PAD.top + (1 - (value - min) / (max - min)) * innerHeight;
    const path = (series: ChartPoint[]) => series.map((point, index) => `${index ? "L" : "M"}${x(index).toFixed(1)},${y(point.value).toFixed(1)}`).join(" ");
    const indexByDate = new Map(points.map((point, index) => [point.date, index]));
    return { x, y, path, indexByDate, baseline: height - PAD.bottom };
  }, [points, comparison, reference, width, height]);

  if (points.length === 0) return null;

  const linePath = geometry.path(points);
  const areaPath = `${linePath} L${geometry.x(points.length - 1).toFixed(1)},${geometry.baseline} L${geometry.x(0).toFixed(1)},${geometry.baseline} Z`;
  const focus = active ?? points.length - 1;
  const focusPoint = points[focus];
  const focusComparison = comparison?.[focus];
  const markerIndexes = markers
    .map((marker) => ({ ...marker, index: nearestIndex(points, marker.date) }))
    .filter((marker) => marker.index !== null) as (ChartMarker & { index: number })[];

  function pointerMove(event: PointerEvent<SVGSVGElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const relative = (event.clientX - bounds.left - PAD.left) / (bounds.width - PAD.left - PAD.right);
    setActive(Math.min(points.length - 1, Math.max(0, Math.round(relative * (points.length - 1)))));
  }

  function keyDown(event: KeyboardEvent<SVGSVGElement>) {
    const step = event.shiftKey ? 10 : 1;
    if (event.key === "ArrowLeft") setActive(Math.max(0, focus - step));
    else if (event.key === "ArrowRight") setActive(Math.min(points.length - 1, focus + step));
    else if (event.key === "Home") setActive(0);
    else if (event.key === "End") setActive(points.length - 1);
    else return;
    event.preventDefault();
  }

  return (
    <div className="line-chart" ref={containerRef}>
      <div className="chart-readout" aria-live="polite">
        <strong>{formatValue(focusPoint.value)}</strong>
        <span>{shortDay(focusPoint.date)}</span>
        {focusComparison && comparisonLabel && <span className="readout-comparison">{comparisonLabel} {formatValue(focusComparison.value)}</span>}
        {markerIndexes.filter((marker) => marker.index === focus).map((marker) => <span className="readout-marker" key={marker.label}>{marker.label}</span>)}
      </div>
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`${label}. Use the left and right arrow keys to read values.`}
        tabIndex={0}
        onPointerMove={pointerMove}
        onPointerLeave={() => setActive(null)}
        onKeyDown={keyDown}
        onBlur={() => setActive(null)}
      >
        <defs>
          <linearGradient id={`fill-${label.replace(/\W/g, "")}`} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="var(--accent)" stopOpacity=".22" />
            <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d={areaPath} fill={`url(#fill-${label.replace(/\W/g, "")})`} />
        {reference && (
          <g className="chart-reference">
            <line x1={PAD.left} x2={width - PAD.right} y1={geometry.y(reference.value)} y2={geometry.y(reference.value)} />
            <text x={width - PAD.right} y={geometry.y(reference.value) - 6} textAnchor="end">{reference.label} {formatValue(reference.value)}</text>
          </g>
        )}
        {comparison && <path className="chart-comparison" d={geometry.path(comparison)} />}
        <path className="chart-line" d={linePath} />
        {markerIndexes.map((marker) => (
          <circle key={`${marker.date}-${marker.label}`} className="chart-marker" cx={geometry.x(marker.index)} cy={geometry.y(points[marker.index].value)} r={5}>
            <title>{marker.label}</title>
          </circle>
        ))}
        <line className="chart-cursor" x1={geometry.x(focus)} x2={geometry.x(focus)} y1={PAD.top} y2={geometry.baseline} opacity={active === null ? 0 : 1} />
        <circle className="chart-focus" cx={geometry.x(focus)} cy={geometry.y(focusPoint.value)} r={4.5} />
        <text className="chart-axis-label" x={PAD.left} y={height - 6}>{shortDay(points[0].date)}</text>
        <text className="chart-axis-label" x={width - PAD.right} y={height - 6} textAnchor="end">{shortDay(points[points.length - 1].date)}</text>
      </svg>
    </div>
  );
}

/** Index of the first point on or after `date`, or the last point when `date` is later. */
function nearestIndex(points: ChartPoint[], date: string): number | null {
  if (!points.length || date < points[0].date) return points.length ? 0 : null;
  const index = points.findIndex((point) => point.date >= date);
  return index === -1 ? points.length - 1 : index;
}
