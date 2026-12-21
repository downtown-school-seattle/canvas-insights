import { describe, expect, it } from "vitest";
import { checkSection, checkStudent, type Result, type Section } from "./adjust";
import type { Setup, Student } from "./data";

const sec = (id: string, course: string, n: number, block: string, teacher: string, students: string[], capacity = 2): Section => ({
  id, course, code: course.toUpperCase(), name: course, n, term: "Y", block, teacher, teacher_name: teacher, room: "", room_name: "", students, capacity, size: students.length,
});

const setup = {
  blocks: [{ id: "1", name: "Block 1", day: "" }, { id: "2", name: "Block 2", day: "" }, { id: "3", name: "Block 3", day: "" }],
  teachers: [{ id: "ana", name: "Ana", unavailable: [] }, { id: "ben", name: "Ben", unavailable: ["3"] }],
  courses: [{ id: "eng", name: "English", blocks: [] }, { id: "chem", name: "Chemistry", blocks: ["1", "2"] }],
} as unknown as Setup;

const res: Result = {
  status: "optimal", message: "", warnings: [], stats: {},
  sections: [sec("eng-1", "eng", 1, "1", "ana", ["b"]), sec("eng-2", "eng", 2, "3", "ana", ["a", "c"]), sec("chem-1", "chem", 1, "1", "ben", ["a", "c"], 5)],
  students: {
    a: { sections: ["chem-1", "eng-2"], unmet: [], alternates: [] },
    b: { sections: ["eng-1"], unmet: [], alternates: [] },
    c: { sections: ["chem-1", "eng-2"], unmet: [], alternates: [] },
  },
  duties: [{ duty: "sh", name: "Study hall", block: "2", staff: ["ana"], staff_names: ["Ana"], short: 0 }],
};
const students = [{ id: "a", unavailable: [] }, { id: "b", unavailable: [] }, { id: "c", unavailable: ["2"] }] as unknown as Student[];

describe("moving a section", () => {
  it("says why a block can't take it", () => {
    expect(checkSection(res, setup, res.sections[2], "3").bad).toBe("Chemistry can only meet in Block 1, Block 2.");
    expect(checkSection(res, setup, res.sections[1], "1").bad).toBe("ana teaches eng 1 in Block 1.");
    expect(checkSection(res, setup, res.sections[1], "2").bad).toBe("ana supervises in Block 2.");
  });
  it("counts the students who'd come out", () => {
    const ben = { ...res.sections[2], teacher: "zed" };
    expect(checkSection(res, setup, ben, "2")).toEqual({ lose: [] });
    const moved = { ...res.sections[1], teacher: "dee" };
    expect(checkSection(res, setup, moved, "1").lose).toEqual(["a", "c"]);
  });
});

describe("moving a student", () => {
  it("refuses a clash, and warns about a full section", () => {
    expect(checkStudent(res, students, "a", "eng-2", res.sections[0]).bad).toBe("Has chem 1 then.");
    expect(checkStudent(res, students, "b", "eng-1", res.sections[1]).warn).toBe("Full: 3 for 2 seats.");
    expect(checkStudent(res, students, "b", "", res.sections[1]).bad).toBe("Already in eng 1.");
    expect(checkStudent(res, students, "a", "chem-1", res.sections[2]).bad).toBe("Already in it.");
  });
});
