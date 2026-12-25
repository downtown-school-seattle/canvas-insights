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

  it("folds three or more filters behind one button on a phone, and keeps them out of the way elsewhere", () => {
    const wide = (q: string) => ({ matches: q.includes("max-width") ? phone : false, addEventListener() {}, removeEventListener() {} });
    let phone = true;
    const old = window.matchMedia;
    (window as unknown as { matchMedia: unknown }).matchMedia = wide;
    const tools = <><select aria-label="One"><option>a</option></select><select aria-label="Two"><option>b</option></select><select aria-label="Three"><option>c</option></select></>;
    const table = <DataTable id="f" rows={rows} rowKey={(r) => r.id} findText={(r) => r.name} tools={tools}
      columns={[{ key: "name", label: "Course", rowHeader: true, render: (r) => r.name }, { key: "n", label: "Count", num: true, render: (r) => r.n }]} />;
    try {
      render(table);
      expect(screen.getByText("Filters and sort").closest("details")).not.toBeNull();
      cleanup();
      phone = false;
      render(table);
      expect(screen.queryByText("Filters and sort")).toBeNull();
      expect(screen.getByLabelText("Three")).toBeTruthy();
    } finally {
      (window as unknown as { matchMedia: unknown }).matchMedia = old;
    }
  });
});


describe("DataTable groups", () => {
  it("puts rows under a band for each group, in order, and sorts inside each", () => {
    render(<DataTable id="g" rows={rows} rowKey={(r) => r.id} group={{ of: (r) => (r.n > 2 ? "Many" : "Few"), order: ["Few", "Many"] }}
      columns={[{ key: "name", label: "Course", rowHeader: true, sort: (r) => r.name, render: (r) => r.name }, { key: "n", label: "Count", num: true, render: (r) => r.n }]} />);
    const cells = screen.getAllByRole("row").slice(1).map((r) => r.querySelector("th")!.textContent);
    expect(cells).toEqual(["Few1", "Biology", "Many2", "Chemistry", "Art"]);
    fireEvent.click(screen.getByRole("button", { name: /Course/ }));
    expect(screen.getAllByRole("row").slice(1).map((r) => r.querySelector("th")!.textContent)).toEqual(["Few1", "Biology", "Many2", "Art", "Chemistry"]);
  });
});
