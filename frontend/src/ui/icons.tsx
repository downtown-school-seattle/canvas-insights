// Line icons, drawn to the same 20-unit grid and stroke as the classic pages.
import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement> & { size?: number };
const base = (size = 17): SVGProps<SVGSVGElement> => ({
  viewBox: "0 0 20 20", width: size, height: size, fill: "none", stroke: "currentColor", strokeWidth: 1.7,
  strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": true, focusable: false,
});

export const Search = ({ size, ...p }: P) => (<svg {...base(size ?? 15)} {...p}><circle cx="8.5" cy="8.5" r="5.5" /><path d="m13 13 4 4" /></svg>);
export const Bell = ({ size, ...p }: P) => (<svg {...base(size)} {...p}><path d="M5 14V9a5 5 0 0 1 10 0v5l1.5 2h-13zM8 17.5a2 2 0 0 0 4 0" /></svg>);
export const Running = ({ size, ...p }: P) => (<svg {...base(size)} {...p}><circle cx="10" cy="10" r="6.5" /><path d="M10 6v4l2.6 1.6" /></svg>);
export const Refresh = ({ size, ...p }: P) => (<svg {...base(size)} {...p}><path d="M16 10a6 6 0 1 1-1.8-4.3M16 3.5v3.7h-3.7" /></svg>);
export const LinkIcon = ({ size, ...p }: P) => (<svg {...base(size)} {...p}><path d="M8.5 11.5a3.5 3.5 0 0 0 5 0l2.5-2.5a3.5 3.5 0 0 0-5-5l-1 1M11.5 8.5a3.5 3.5 0 0 0-5 0L4 11a3.5 3.5 0 0 0 5 5l1-1" /></svg>);
export const Sliders = ({ size, ...p }: P) => (<svg {...base(size)} {...p}><path d="M3 5.5h8M15 5.5h2M3 10h3M10 10h7M3 14.5h9M16 14.5h1" /><circle cx="13" cy="5.5" r="1.9" /><circle cx="8" cy="10" r="1.9" /><circle cx="14" cy="14.5" r="1.9" /></svg>);
export const Close = ({ size, ...p }: P) => (<svg {...base(size ?? 16)} {...p}><path d="m5 5 10 10M15 5 5 15" /></svg>);
export const Up = ({ size, ...p }: P) => (<svg {...base(size ?? 15)} {...p}><path d="m5 12 5-5 5 5" /></svg>);
export const Down = ({ size, ...p }: P) => (<svg {...base(size ?? 15)} {...p}><path d="m5 8 5 5 5-5" /></svg>);
export const Home = ({ size, ...p }: P) => (<svg {...base(size)} {...p}><path d="M3.5 9 10 3.5 16.5 9v7.5h-4.5v-4.5h-4v4.5H3.5z" /></svg>);
export const Check = ({ size, ...p }: P) => (<svg {...base(size)} {...p}><path d="m4 10.5 4 4 8-9" /></svg>);
export const Person = ({ size, ...p }: P) => (<svg {...base(size)} {...p}><circle cx="10" cy="7" r="3.2" /><path d="M3.8 17c.8-3.2 3.3-5 6.2-5s5.4 1.8 6.2 5" /></svg>);
export const Undo = ({ size, ...p }: P) => (<svg {...base(size)} {...p}><path d="M7 5 3.5 8.5 7 12" /><path d="M3.5 8.5H12a4.5 4.5 0 0 1 0 9H9" /></svg>);
export const Redo = ({ size, ...p }: P) => (<svg {...base(size)} {...p}><path d="m13 5 3.5 3.5L13 12" /><path d="M16.5 8.5H8a4.5 4.5 0 0 0 0 9h3" /></svg>);
export const Grip = ({ size, ...p }: P) => (<svg {...base(size ?? 14)} {...p} strokeWidth={2.4}><path d="M7.5 5h.01M12.5 5h.01M7.5 10h.01M12.5 10h.01M7.5 15h.01M12.5 15h.01" /></svg>);
export const Panel = ({ size, ...p }: P) => (<svg {...base(size)} {...p}><rect x="3" y="4" width="14" height="12" rx="2" /><path d="M12 4v12" /></svg>);
export const Plus = ({ size, ...p }: P) => (<svg {...base(size ?? 15)} {...p}><path d="M10 4v12M4 10h12" /></svg>);
