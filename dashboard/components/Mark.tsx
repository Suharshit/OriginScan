/**
 * The OriginScan mark on its 10 × 10 grid (Brand card v1.0):
 * 01 frame — a square O, the area under review;
 * 02 scan line — the pass across the code;
 * 03 origin — the block pulled out of the corner: where the code came from.
 * Never rounded, rotated, outlined or given effects.
 */
export function Mark({ size = 22, frame = "currentColor", origin = "var(--signal)" }: {
  size?: number;
  frame?: string;
  origin?: string;
}) {
  return (
    <svg width={size} height={size} viewBox="0 0 10 10" shapeRendering="crispEdges" aria-hidden="true">
      <g fill={frame}>
        <rect x="0" y="0" width="10" height="2" />
        <rect x="0" y="0" width="2" height="6" />
        <rect x="8" y="0" width="2" height="10" />
        <rect x="4" y="8" width="6" height="2" />
        <path d="M3 4h4v3H3zM4 5v1h3V5z" fillRule="evenodd" />
      </g>
      <rect x="0" y="7" width="3" height="3" fill={origin} />
    </svg>
  );
}
