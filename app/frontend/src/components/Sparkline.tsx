/** Tiny trend line beside an amount; decorative, the change is written next to it. */
export default function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2) return <span className="sparkline" aria-hidden="true" />;
  const low = Math.min(...values);
  const range = Math.max(...values) - low;
  const points = values.map((value, index) => {
    const y = range === 0 ? 16 : 30 - ((value - low) / range) * 28;
    return `${((index / (values.length - 1)) * 100).toFixed(1)},${y.toFixed(1)}`;
  });
  return (
    <svg className="sparkline" viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden="true">
      <polyline points={points.join(" ")} />
    </svg>
  );
}
