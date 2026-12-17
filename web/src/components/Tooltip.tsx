// One floating tooltip for the whole app. Charts call tip.show/move/hide; only this component re-renders.
import { useLayoutEffect, useRef, useSyncExternalStore } from "react";
import type { FocusEvent, PointerEvent } from "react";

export interface TipRow { label: string; value: string; color?: string }
interface TipContent { head: string; rows?: TipRow[]; total?: { label: string; value: string }; foot?: string }

type Pt = { x: number; y: number };
let content: TipContent | null = null;
let pos: Pt = { x: 0, y: 0 };
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());
let place: ((p: Pt) => void) | null = null;

type AnyEvt = { clientX?: number; clientY?: number; type: string; currentTarget: EventTarget | null };
function pointOf(e: AnyEvt): Pt {
  if (e.type !== "focus" && typeof e.clientX === "number" && typeof e.clientY === "number" && (e.clientX || e.clientY))
    return { x: e.clientX, y: e.clientY };
  const el = e.currentTarget as Element | null;
  if (el && "getBoundingClientRect" in el) {
    const r = el.getBoundingClientRect();
    return { x: r.left + r.width / 2, y: r.top };
  }
  return pos;
}

export const tip = {
  show(e: AnyEvt, c: TipContent) {
    pos = pointOf(e);
    content = c;
    emit();
  },
  move(e: AnyEvt) {
    pos = pointOf(e);
    if (place) place(pos);
  },
  hide() {
    if (content) {
      content = null;
      emit();
    }
  },
};

/** Spread onto any hoverable/focusable element (SVG or HTML). */
export function hoverProps(get: () => TipContent, on?: () => void, off?: () => void) {
  return {
    onPointerEnter: (e: PointerEvent<Element>) => { on?.(); tip.show(e, get()); },
    onPointerMove: (e: PointerEvent<Element>) => { if (!content) tip.show(e, get()); else tip.move(e); },
    onPointerLeave: () => { tip.hide(); off?.(); },
    onFocus: (e: FocusEvent<Element>) => { on?.(); tip.show(e, get()); },
    onBlur: () => { tip.hide(); off?.(); },
  };
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => listeners.delete(l);
};

export function Tooltip() {
  const c = useSyncExternalStore(subscribe, () => content);
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    place = (p: Pt) => {
      const el = ref.current;
      if (!el) return;
      const w = el.offsetWidth, h = el.offsetHeight;
      let left = p.x + 14, top = p.y - h - 12;
      if (left + w > window.innerWidth - 8) left = p.x - w - 14;
      if (top < 8) top = p.y + 16;
      el.style.left = Math.max(8, left) + "px";
      el.style.top = top + "px";
    };
    if (c) place(pos);
  }, [c]);
  useLayoutEffect(() => {
    const h = () => tip.hide();
    window.addEventListener("scroll", h, { passive: true });
    return () => window.removeEventListener("scroll", h);
  }, []);
  if (!c) return null;
  return (
    <div className="tip" ref={ref} role="tooltip">
      <div className="t-h">{c.head}</div>
      {c.rows?.map((r, i) => (
        <div className="t-row" key={i}>
          <span className="k">{r.color && <i style={{ background: r.color }} />}{r.label}</span>
          <b>{r.value}</b>
        </div>
      ))}
      {c.total && (
        <div className="t-row t-total"><span className="k">{c.total.label}</span><b>{c.total.value}</b></div>
      )}
      {c.foot && <div className="t-foot">{c.foot}</div>}
    </div>
  );
}
