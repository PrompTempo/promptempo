import { MO, parseDay } from "./format";

/** Month names on every k-th bar so they never collide; the year under the first and each January. */
export function monthXLabels(months: { key: string }[]) {
  return (i: number, band: number) => {
    const every = Math.max(1, Math.ceil(34 / band));
    const [y, mm] = months[i].key.split("-").map(Number);
    if (i % every !== 0) return null;
    const yearHere = i === 0 || mm <= every;
    return [MO[mm - 1], yearHere && (i === 0 || mm === 1 || every > 1) ? String(y) : null];
  };
}

export function dayXLabels(days: string[], n: number) {
  return (i: number, band: number) => {
    const d = parseDay(days[i]);
    const every = band < 8 ? 0 : band < 22 ? 3 : band < 34 ? 2 : 1;
    if (every ? i % every === 0 || i === n - 1 : d.getDate() === 1)
      return every ? [String(d.getDate()), i === 0 || d.getDate() === 1 ? MO[d.getMonth()] : null] : [MO[d.getMonth()]];
    return null;
  };
}

/** Labels for day or week groups: every k-th one, so they never collide. */
export const bucketXLabels = (bk: { x: string }[]) => (i: number, band: number) => (i % Math.ceil(46 / band) === 0 ? [bk[i].x] : null);
