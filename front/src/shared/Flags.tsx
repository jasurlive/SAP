import { useId } from "react";

// inline SVG flags: emoji flags don't render on Windows, these look the same everywhere.
// 3:2 box; the CSS (.flag) sets the size.

export function FlagGB() {
  const id = useId();
  return (
    <svg className="flag" viewBox="0 0 60 40" aria-hidden="true" preserveAspectRatio="xMidYMid slice">
      <clipPath id={`${id}t`}>
        <path d="M30,20 h30 v20 z v20 h-30 z h-30 v-20 z v-20 h30 z" />
      </clipPath>
      <rect width="60" height="40" fill="#012169" />
      <path d="M0,0 L60,40 M60,0 L0,40" stroke="#fff" strokeWidth="8" />
      <path d="M0,0 L60,40 M60,0 L0,40" stroke="#C8102E" strokeWidth="4" clipPath={`url(#${id}t)`} />
      <path d="M30,0 v40 M0,20 h60" stroke="#fff" strokeWidth="12" />
      <path d="M30,0 v40 M0,20 h60" stroke="#C8102E" strokeWidth="7" />
    </svg>
  );
}

export function FlagES() {
  return (
    <svg className="flag" viewBox="0 0 60 40" aria-hidden="true">
      <rect width="60" height="40" fill="#AA151B" />
      <rect y="10" width="60" height="20" fill="#F1BF00" />
    </svg>
  );
}

export function FlagUZ() {
  // blue / white / green with thin red lines; crescent and 12 stars on the blue band
  const stars = [
    [24, 4], [28, 4], [32, 4], [36, 4],
    [20, 8], [24, 8], [28, 8], [32, 8],
    [16, 12], [20, 12], [24, 12], [28, 12],
  ];
  return (
    <svg className="flag" viewBox="0 0 60 40" aria-hidden="true">
      <rect width="60" height="40" fill="#1EB53A" />
      <rect width="60" height="26.4" fill="#CE1126" />
      <rect width="60" height="25.6" fill="#fff" />
      <rect width="60" height="13.6" fill="#CE1126" />
      <rect width="60" height="12.8" fill="#0099B5" />
      <circle cx="9" cy="6.4" r="4.6" fill="#fff" />
      <circle cx="10.8" cy="6.4" r="4.2" fill="#0099B5" />
      {stars.map(([x, y]) => (
        <circle key={`${x}-${y}`} cx={x - 2} cy={y - 1.5} r="0.9" fill="#fff" />
      ))}
    </svg>
  );
}

export function FlagRU() {
  return (
    <svg className="flag" viewBox="0 0 60 40" aria-hidden="true">
      <rect width="60" height="40" fill="#D52B1E" />
      <rect width="60" height="26.67" fill="#0039A6" />
      <rect width="60" height="13.33" fill="#fff" />
    </svg>
  );
}
