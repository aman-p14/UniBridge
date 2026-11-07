import { cn } from "@/lib/utils";

/**
 * A small, generic campus scene drawn in the palette. It is decoration, not a picture of any real
 * campus: no university photos or logos are stored, so cards and headers use this instead of
 * borrowing images whose source and license we can't vouch for. Three styles (a clock-tower hall,
 * a domed hall, modern blocks) are picked per university so a grid doesn't repeat one scene.
 */
export type CampusVariant = "tower" | "dome" | "modern";

const VARIANTS: CampusVariant[] = ["tower", "dome", "modern"];

export function campusVariant(seed: string): CampusVariant {
  let hash = 7;
  for (const char of seed) hash = (hash * 33 + char.charCodeAt(0)) >>> 0;
  return VARIANTS[hash % VARIANTS.length]!;
}

function Tree({ x, r, trunk = 12 }: { x: number; r: number; trunk?: number }) {
  return (
    <g>
      <rect x={x - 1.5} y={92 - trunk} width={3} height={trunk} className="fill-current" opacity={0.25} />
      <circle cx={x} cy={92 - trunk - r + 4} r={r} className="fill-success" opacity={0.3} />
    </g>
  );
}

function Windows({ x, y, cols, rows, gapX = 14, gapY = 11 }: { x: number; y: number; cols: number; rows: number; gapX?: number; gapY?: number }) {
  return (
    <g className="fill-current" opacity={0.22}>
      {Array.from({ length: rows * cols }, (_, i) => (
        <rect key={i} x={x + (i % cols) * gapX} y={y + Math.floor(i / cols) * gapY} width={6} height={7} rx={1} />
      ))}
    </g>
  );
}

export function CampusIllustration({
  variant,
  className,
  slice = true,
}: {
  variant: CampusVariant;
  className?: string;
  /** Fill the box and crop the edges (cards); otherwise fit the whole scene. */
  slice?: boolean;
}) {
  const body = "fill-card stroke-current";
  return (
    <svg
      viewBox="0 0 320 100"
      preserveAspectRatio={slice ? "xMidYMax slice" : "xMidYMax meet"}
      className={cn("text-primary-ink", className)}
      aria-hidden="true"
      focusable="false"
    >
      <rect x={0} y={92} width={320} height={8} className="fill-current" opacity={0.1} />
      <Tree x={36} r={11} />
      <Tree x={58} r={8} trunk={9} />
      <Tree x={268} r={10} />
      <Tree x={290} r={12} trunk={13} />
      {variant === "tower" ? (
        <g strokeOpacity={0.18} strokeWidth={1}>
          <rect x={78} y={72} width={34} height={20} className={body} />
          <rect x={208} y={72} width={34} height={20} className={body} />
          <rect x={110} y={62} width={100} height={30} className={body} />
          <rect x={148} y={44} width={24} height={18} className={body} />
          <polygon points="145,44 160,34 175,44" className="fill-current" opacity={0.22} />
          <circle cx={160} cy={52} r={4.5} className="fill-current" opacity={0.25} />
          <Windows x={117} y={68} cols={6} rows={2} gapX={15} />
          <Windows x={84} y={77} cols={2} rows={1} gapX={14} />
          <Windows x={214} y={77} cols={2} rows={1} gapX={14} />
          <rect x={154} y={80} width={12} height={12} className="fill-current" opacity={0.2} />
        </g>
      ) : variant === "dome" ? (
        <g strokeOpacity={0.18} strokeWidth={1}>
          <path d="M126 66 A34 30 0 0 1 194 66 Z" className="fill-current" opacity={0.2} />
          <rect x={98} y={66} width={124} height={22} className={body} />
          <rect x={92} y={88} width={136} height={4} className="fill-current" opacity={0.18} />
          <g className="fill-current" opacity={0.2}>
            {Array.from({ length: 7 }, (_, i) => (
              <rect key={i} x={106 + i * 17} y={70} width={6} height={18} rx={1} />
            ))}
          </g>
          <rect x={156} y={34} width={8} height={6} className="fill-current" opacity={0.22} />
        </g>
      ) : (
        <g strokeOpacity={0.18} strokeWidth={1}>
          <rect x={84} y={48} width={58} height={44} className={body} />
          <rect x={146} y={60} width={92} height={32} className={body} />
          <rect x={112} y={38} width={20} height={10} className="fill-current" opacity={0.15} />
          <Windows x={92} y={56} cols={3} rows={3} gapX={16} gapY={11} />
          <Windows x={154} y={67} cols={5} rows={2} gapX={16} gapY={11} />
          <rect x={186} y={82} width={14} height={10} className="fill-current" opacity={0.2} />
        </g>
      )}
    </svg>
  );
}
