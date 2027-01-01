// Type "life" (or "conway") in Find: Conway's Game of Life plays quietly behind the page, in the school's colours,
// the way it does behind Google's results. A little surprise (off for anyone who switched surprises off, never for
// students): it draws on a canvas under the page, never over the words, and stops with Esc or ×.

import { useCallback, useEffect, useRef, useState } from "react";
import { alive, seed, step, type Board } from "../lib/life";
import { Button } from "../ui/basics";

const CELL = 12;
const EVENT = "insights:life";

export const startLife = () => window.dispatchEvent(new Event(EVENT));

const reduced = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

export function Life() {
  const [on, setOn] = useState(false);
  const [playing, setPlaying] = useState(true);
  const [drawing, setDrawing] = useState(false);
  const [gen, setGen] = useState(0);
  const [count, setCount] = useState(0);
  const canvas = useRef<HTMLCanvasElement>(null);
  const board = useRef<Board | null>(null);
  const born = useRef<Uint8Array | null>(null);

  const paint = useCallback(() => {
    const cv = canvas.current, b = board.current;
    if (!cv || !b) return;
    const ctx = cv.getContext("2d");
    if (!ctx) return;
    const css = getComputedStyle(document.documentElement);
    const ink = css.getPropertyValue("--brand").trim() || css.getPropertyValue("--ink").trim() || "#1d4f91";
    const spark = css.getPropertyValue("--accent").trim() || ink;
    ctx.clearRect(0, 0, cv.width, cv.height);
    for (let r = 0; r < b.rows; r++) for (let c = 0; c < b.cols; c++) {
      const i = r * b.cols + c;
      if (!b.cells[i]) continue;
      ctx.fillStyle = born.current?.[i] ? spark : ink;
      ctx.fillRect(c * CELL + 1, r * CELL + 1, CELL - 2, CELL - 2);
    }
    setCount(alive(b));
  }, []);

  const fresh = useCallback(() => {
    const cv = canvas.current;
    if (!cv) return;
    cv.width = window.innerWidth;
    cv.height = window.innerHeight;
    board.current = seed(Math.ceil(cv.height / CELL), Math.ceil(cv.width / CELL));
    born.current = null;
    setGen(0);
    paint();
  }, [paint]);

  const advance = useCallback(() => {
    const b = board.current;
    if (!b) return;
    const next = step(b);
    born.current = next.cells.map((v, i) => (v && !b.cells[i] ? 1 : 0));
    board.current = next;
    setGen((g) => g + 1);
    paint();
  }, [paint]);

  useEffect(() => {
    const start = () => { setOn(true); setPlaying(!reduced()); setDrawing(false); };
    window.addEventListener(EVENT, start);
    return () => window.removeEventListener(EVENT, start);
  }, []);

  useEffect(() => {
    if (!on) return;
    document.documentElement.classList.add("u-life-on");
    fresh();
    const keys = (e: KeyboardEvent) => { if (e.key === "Escape") setOn(false); };
    window.addEventListener("keydown", keys);
    window.addEventListener("resize", fresh);
    return () => {
      document.documentElement.classList.remove("u-life-on");
      window.removeEventListener("keydown", keys);
      window.removeEventListener("resize", fresh);
    };
  }, [on, fresh]);

  useEffect(() => {
    if (!on || !playing) return;
    const t = setInterval(() => { if (!document.hidden) advance(); }, 110);
    return () => clearInterval(t);
  }, [on, playing, advance]);

  const poke = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const b = board.current;
    if (!drawing || !b || (e.type === "pointermove" && !e.buttons)) return;
    const r = Math.floor(e.clientY / CELL), c = Math.floor(e.clientX / CELL);
    if (r < 0 || c < 0 || r >= b.rows || c >= b.cols) return;
    b.cells[r * b.cols + c] = 1;
    paint();
  };

  if (!on) return null;
  return (
    <>
      <canvas ref={canvas} className={"u-life" + (drawing ? " is-drawing" : "")} aria-hidden="true" onPointerDown={poke} onPointerMove={poke} />
      <div className="u-life-bar" role="group" aria-label="Conway's Game of Life">
        <span className="u-life-name">Conway's Game of Life</span>
        <span className="u-fine u-life-gen" aria-hidden="true">Generation {gen} · {count} alive</span>
        <Button size="small" onClick={() => setPlaying((p) => !p)}>{playing ? "Pause" : "Play"}</Button>
        {!playing ? <Button size="small" onClick={advance}>Step</Button> : null}
        <Button size="small" aria-pressed={drawing} onClick={() => setDrawing((d) => !d)}>{drawing ? "Done drawing" : "Draw cells"}</Button>
        <Button size="small" onClick={fresh}>New board</Button>
        <Button size="small" variant="quiet" aria-label="Stop the Game of Life" onClick={() => setOn(false)}>×</Button>
      </div>
    </>
  );
}
