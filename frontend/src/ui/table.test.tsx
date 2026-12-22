import { cleanup, fireEvent, render as rtlRender, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";
import { DataTable, Hl } from "./table";

// The table keeps its find and sort in the address, so it needs a router.
const render = (ui: ReactElement, at = "/") => rtlRender(<MemoryRouter initialEntries={[at]}>{ui}</MemoryRouter>);

type Row = { id: string; name: string; n: number };
const rows: Row[] = [{ id: "1", name: "Chemistry", n: 3 }, { id: "2", name: "Art", n: 10 }, { id: "3", name: "Biology", n: 1 }];
const names = () => screen.getAllByRole("row").slice(1).map((r) => r.querySelector("th")!.textContent);

function Table({ onOpen }: { onOpen?: (r: Row) => void }) {
  return (
    <DataTable id="t" rows={rows} rowKey={(r) => r.id} findText={(r) => r.name} onOpen={onOpen} noun={["course", "courses"]}
      columns={[{ key: "name", label: "Course", rowHeader: true, sort: (r) => r.name, render: (r) => <Hl>{r.name}</Hl> },
        { key: "n", label: "Count", num: true, sort: (r) => r.n, render: (r) => r.n }]} />
  );
}

afterEach(() => { cleanup(); sessionStorage.clear(); });

describe("DataTable", () => {
  it("sorts by a column, then the other way, then back", () => {
    render(<Table />);
    expect(names()).toEqual(["Chemistry", "Art", "Biology"]);
    fireEvent.click(screen.getByRole("button", { name: /Count/ }));
    expect(names()).toEqual(["Biology", "Chemistry", "Art"]);
    fireEvent.click(screen.getByRole("button", { name: /Count/ }));
    expect(names()).toEqual(["Art", "Chemistry", "Biology"]);
    fireEvent.click(screen.getByRole("button", { name: /Count/ }));
    expect(names()).toEqual(["Chemistry", "Art", "Biology"]);
  });

  it("finds as you type, highlights the match, and remembers it", () => {
    render(<Table />);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "bio" } });
    expect(names()).toEqual(["Biology"]);
    expect(screen.getByText("Bio").tagName).toBe("MARK");
    expect(screen.getByText("1 of 3 courses")).toBeTruthy();
    cleanup();
    render(<Table />);
    expect(names()).toEqual(["Biology"]);
  });

  it("opens a row by click, and moves with the keys", () => {
    const opened: string[] = [];
    render(<Table onOpen={(r) => opened.push(r.name)} />);
    fireEvent.click(screen.getByText("Art"));
    expect(opened).toEqual(["Art"]);
    const table = screen.getByRole("table");
    fireEvent.keyDown(table, { key: "ArrowDown" });
    fireEvent.keyDown(table, { key: "Enter" });
    expect(opened).toEqual(["Art", "Biology"]);
  });
});

describe("DataTable in the address", () => {
  it("opens the view a link was copied from", () => {
    render(<Table />, "/?t.sort=-n&t.q=i");
    expect(names()).toEqual(["Chemistry", "Biology"]);
  });
});
