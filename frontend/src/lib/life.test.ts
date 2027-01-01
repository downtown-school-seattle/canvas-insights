import { describe, expect, it } from "vitest";
import { GLIDER, alive, empty, place, seed, step } from "./life";

describe("the Game of Life", () => {
  it("turns a blinker on its side and back", () => {
    const b = place(empty(5, 5), 2, 1, ["OOO"]);
    const one = step(b);
    expect([...one.cells].flatMap((v, i) => (v ? [i] : []))).toEqual([7, 12, 17]);
    expect(step(one).cells).toEqual(b.cells);
  });

  it("keeps a block still and lets a lone cell die", () => {
    expect(step(place(empty(4, 4), 1, 1, ["OO", "OO"])).cells).toEqual(place(empty(4, 4), 1, 1, ["OO", "OO"]).cells);
    expect(alive(step(place(empty(3, 3), 1, 1, ["O"])))).toBe(0);
  });

  it("flies a glider one cell down and right every four generations, wrapping at the edges", () => {
    let b = place(empty(8, 8), 0, 0, GLIDER);
    for (let i = 0; i < 4; i++) b = step(b);
    expect(b.cells).toEqual(place(empty(8, 8), 1, 1, GLIDER).cells);
    for (let i = 0; i < 4 * 8; i++) b = step(b);
    expect(b.cells).toEqual(place(empty(8, 8), 1, 1, GLIDER).cells);
    expect(alive(b)).toBe(5);
  });

  it("seeds a board with a glider gun and cells mostly at the sides", () => {
    const b = seed(30, 100, () => 0.1);
    const middle = [...b.cells].filter((v, i) => v && i % 100 > 40 && i % 100 < 70).length;
    expect(middle).toBe(0);
    expect(alive(b)).toBeGreaterThan(36);
  });
});
