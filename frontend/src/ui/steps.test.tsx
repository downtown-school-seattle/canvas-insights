import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";
import { Steps } from "./steps";

function Flow({ done }: { done?: () => void }) {
  const [ticked, setTicked] = useState(false);
  return <Steps id="f" label="Copy courses" finish={<button type="button" onClick={done}>Copy</button>}
    steps={[
      { key: "pick", title: "Choose", ready: ticked ? true : "Tick one.", body: <label><input type="checkbox" checked={ticked} onChange={(e) => setTicked(e.target.checked)} /> A course</label> },
      { key: "check", title: "Check", body: <p>Ready to copy</p> },
    ]} />;
}
const at = (url: string) => render(<MemoryRouter initialEntries={[url]}><Flow /></MemoryRouter>);

afterEach(cleanup);

describe("Steps", () => {
  it("moves on only once a step is ready, and says what's missing", () => {
    at("/");
    expect(screen.getByRole("heading", { name: /Step 1 of 2.*Choose/ })).toBeTruthy();
    expect((screen.getByRole("button", { name: "Next: Check" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Tick one.")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Next: Check" }));
    expect(screen.getByText("Ready to copy")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Copy" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByRole("heading", { name: /Choose/ })).toBeTruthy();
  });

  it("opens the first unfinished step when a link skips ahead", () => {
    at("/?f.step=check");
    expect(screen.getByRole("heading", { name: /Step 1 of 2.*Choose/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Copy" })).toBeNull();
  });
});
