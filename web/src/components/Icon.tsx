// Line icons (Lucide, ISC license): the same file the command line, cards and badges draw from.
import shapes from "../../../src/promptempo/data/icons.json";

export type IconName = keyof typeof shapes;

/** 18px with a 1.5px line everywhere unless a bigger picture needs it. Takes the color of its text. */
export function Icon({ name, size = 18, stroke = 1.5, className }: { name: string; size?: number; stroke?: number; className?: string }) {
  const body = (shapes as Record<string, string>)[name];
  if (!body) return null;
  return (
    <svg className={"icon" + (className ? " " + className : "")} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth={(stroke * 24) / size} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" dangerouslySetInnerHTML={{ __html: body }} />
  );
}
