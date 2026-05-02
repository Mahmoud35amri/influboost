import type { ReactNode } from "react";
import clsx from "clsx";

export function Eyebrow({
  children,
  accent = false,
  className,
}: {
  children: ReactNode;
  accent?: boolean;
  className?: string;
}) {
  return (
    <span className={clsx(accent ? "eyebrow-accent" : "eyebrow", className)}>
      {children}
    </span>
  );
}

export function SectionHead({
  title,
  meta,
}: {
  title: string;
  meta?: ReactNode;
}) {
  return (
    <div className="section-head">
      <Eyebrow>{title}</Eyebrow>
      {meta ? <span className="eyebrow">{meta}</span> : null}
    </div>
  );
}

/** Hand-drawn red slash used on welcome H1 (echoes the OUT OF THE BRIEF poster). */
export function BrandSlash({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 200 80"
      preserveAspectRatio="none"
      className={className}
      aria-hidden="true"
    >
      <path
        d="M6 70 C 50 30, 110 18, 196 8"
        stroke="#E63946"
        strokeWidth="9"
        strokeLinecap="round"
        fill="none"
        style={{ filter: "url(#rough)" }}
      />
      <defs>
        <filter id="rough">
          <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" />
          <feDisplacementMap in="SourceGraphic" scale="2" />
        </filter>
      </defs>
    </svg>
  );
}

/** Square 3SG-style monogram for the welcome corner. */
export function ThreeSGMark({ size = 28 }: { size?: number }) {
  return (
    <div
      className="inline-flex items-center justify-center bg-white text-bg display"
      style={{ width: size, height: size, fontSize: size * 0.42, lineHeight: 1 }}
      aria-label="3SG"
    >
      3<span className="text-accent">SG</span>
    </div>
  );
}
