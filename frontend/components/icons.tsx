import type { ReactNode, SVGProps } from "react";

// Stroke icons in the Lucide style, drawn here so no icon package is needed. 16px, 1.75 stroke, current colour.
function Icon({ children, ...rest }: SVGProps<SVGSVGElement> & { children: ReactNode }) {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...rest}>
      {children}
    </svg>
  );
}

export const ArrowUp = (p: SVGProps<SVGSVGElement>) => <Icon {...p}><path d="M12 19V5" /><path d="m5 12 7-7 7 7" /></Icon>;
export const ArrowDown = (p: SVGProps<SVGSVGElement>) => <Icon {...p}><path d="M12 5v14" /><path d="m19 12-7 7-7-7" /></Icon>;
export const ArrowRight = (p: SVGProps<SVGSVGElement>) => <Icon {...p}><path d="M5 12h14" /><path d="m12 5 7 7-7 7" /></Icon>;
export const ChevronRight = (p: SVGProps<SVGSVGElement>) => <Icon {...p}><path d="m9 6 6 6-6 6" /></Icon>;
export const Square = (p: SVGProps<SVGSVGElement>) => <Icon {...p} fill="currentColor" strokeWidth="0"><rect x="6" y="6" width="12" height="12" rx="2" /></Icon>;
export const Copy = (p: SVGProps<SVGSVGElement>) => <Icon {...p}><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V6a2 2 0 0 1 2-2h9" /></Icon>;
export const Check = (p: SVGProps<SVGSVGElement>) => <Icon {...p}><path d="m5 12 5 5 9-10" /></Icon>;
export const Retry = (p: SVGProps<SVGSVGElement>) => <Icon {...p}><path d="M3 12a9 9 0 1 0 3-6.7" /><path d="M3 4v5h5" /></Icon>;
export const Search = (p: SVGProps<SVGSVGElement>) => <Icon {...p}><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></Icon>;
export const FileText = (p: SVGProps<SVGSVGElement>) => <Icon {...p}><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5" /><path d="M9 13h6" /><path d="M9 17h6" /></Icon>;
export const Scale = (p: SVGProps<SVGSVGElement>) => <Icon {...p}><path d="M12 3v18" /><path d="M5 7h14" /><path d="m5 7-3 7a3.5 3.5 0 0 0 6 0z" /><path d="m19 7-3 7a3.5 3.5 0 0 0 6 0z" /></Icon>;
export const Sparkle = (p: SVGProps<SVGSVGElement>) => <Icon {...p}><path d="M12 3v4M12 17v4M3 12h4M17 12h4" /><path d="m6.3 6.3 2.4 2.4M15.3 15.3l2.4 2.4M6.3 17.7l2.4-2.4M15.3 8.7l2.4-2.4" /></Icon>;
