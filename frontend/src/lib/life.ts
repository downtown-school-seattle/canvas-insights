// Conway's Game of Life: the rules, kept apart from drawing so they can be tested.
// A board is rows × cols of 0/1 in one Uint8Array; the edges wrap round, so gliders fly forever.

export type Board = { rows: number; cols: number; cells: Uint8Array };

export const empty = (rows: number, cols: number): Board => ({ rows, cols, cells: new Uint8Array(rows * cols) });

/** The next generation: a live cell with two or three neighbours lives on; an empty one with three is born. */
export function step(b: Board): Board {
  const { rows, cols, cells } = b;
  const next = new Uint8Array(rows * cols);
  for (let r = 0; r < rows; r++) {
    const up = ((r - 1 + rows) % rows) * cols, here = r * cols, down = ((r + 1) % rows) * cols;
    for (let c = 0; c < cols; c++) {
      const l = (c - 1 + cols) % cols, rt = (c + 1) % cols;
      const n = cells[up + l] + cells[up + c] + cells[up + rt] + cells[here + l] + cells[here + rt]
        + cells[down + l] + cells[down + c] + cells[down + rt];
      next[here + c] = n === 3 || (n === 2 && cells[here + c]) ? 1 : 0;
    }
  }
  return { rows, cols, cells: next };
}

export const alive = (b: Board) => b.cells.reduce((s, v) => s + v, 0);

/** Put a pattern (rows of "." and "O", as Life people write them) with its top-left at r, c. */
export function place(b: Board, r: number, c: number, pattern: string[]): Board {
  const cells = b.cells.slice();
  pattern.forEach((line, i) => [...line].forEach((ch, j) => {
    if (ch === "O") cells[((r + i) % b.rows) * b.cols + ((c + j) % b.cols)] = 1;
  }));
  return { ...b, cells };
}

export const GLIDER = [".O.", "..O", "OOO"];
// Bill Gosper's glider gun (1970): the first pattern found that grows forever.
export const GOSPER = [
  "........................O...........",
  "......................O.O...........",
  "............OO......OO............OO",
  "...........O...O....OO............OO",
  "OO........O.....O...OO..............",
  "OO........O...O.OO....O.O...........",
  "..........O.....O.......O...........",
  "...........O...O....................",
  "............OO......................",
];

/** A fresh board: a glider gun in the corner and a scatter of cells, mostly at the sides so pages stay readable. */
export function seed(rows: number, cols: number, rand = Math.random): Board {
  let b = empty(rows, cols);
  if (rows > 24 && cols > 40) b = place(b, 9, 2, GOSPER);     // below the menu bar, where it can be seen
  const cells = b.cells;
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    const edge = c < cols * 0.18 || c > cols * 0.82;
    if (rand() < (edge ? 0.22 : 0.04)) cells[r * cols + c] = 1;
  }
  return b;
}
