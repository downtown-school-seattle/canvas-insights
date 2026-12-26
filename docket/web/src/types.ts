// The shapes the API (docket/api.py) sends. Only what the screens use.
export type Level = "view" | "comment" | "edit" | "lead";
export type Status = "todo" | "doing" | "waiting" | "done";
export type Choice = [string, string];

export interface Person { name: string; initials: string; color: number }
export type Names = Record<string, Person>;

export interface TeamRef { id: string; name: string; slack: string; guests_allowed: boolean }
export interface MeTeam extends TeamRef { member: boolean; lead: boolean; can_manage: boolean; can_create: boolean }

export interface Project {
  key: string; name: string; own: boolean; level: Level | null; archived: boolean;
  visibility: "staff" | "private"; guests_allowed: boolean; description: string; team: TeamRef | null;
  sections: Section[];
}
export interface Section { id: string; name: string }
export interface ProjectRef { key: string; name: string; own: boolean; level: Level | null; archived: boolean }

export interface Task {
  id: string; key: string; title: string; status: Status; priority: "high" | "normal" | "low";
  assignees: string[]; start: string | null; due: string | null; labels: string[]; repeat: string;
  parent_id: string | null; milestone_id: string | null; section_id: string | null; rank: number;
  checklist_done: number; checklist_total: number;
  links_count: number; updated: string | null; created: string | null; done_at: string | null; project: ProjectRef;
  // project lists add these
  subtasks_done?: number; subtasks_total?: number; parent_key?: string | null; waits_on?: string[];
}
export interface Link {
  url: string; title: string; label: string; kind: string; added_by: string; made_by_docket: boolean;
  uploaded: boolean; from_drive: boolean; mime: string; size: number | null;
}
// A rich-text document, as the editor and the server keep it.
export interface DocNode { type: string; attrs?: Record<string, any>; content?: DocNode[]; text?: string; marks?: { type: string; attrs?: Record<string, any> }[] }
export interface FullTask extends Task {
  description: string; description_doc: DocNode | null; checklist: { text: string; done: boolean }[]; links: Link[]; watchers: string[];
  created_by: string; repeated_to: string | null; source: { label: string; href: string } | null;
  requested_by: string | null; request_form: string;
  approval: { to: string; asked_by: string; asked_at: string; note: string; state: "waiting" | "approved" | "sent_back"; decided_at: string | null; reply: string } | null;
}
export interface Comment { id: string; author: string; body: string; doc: DocNode | null; created: string; edited: string | null }
export interface SchoolDate { name: string; kind: "break" | "exams" | "event"; start: string; end: string }
export interface Milestone { id: string; name: string; date: string }

export interface Me {
  me: string; admin: boolean; guest: boolean; title: string; insights: string; logo: string; env: string; today: string; unread: number; to_approve: number;
  school_dates: SchoolDate[];
  teams: MeTeam[]; projects: Project[]; own_key: string; can_start_project: boolean;
  google: { enabled: boolean; connected: boolean; calendar: boolean; files: boolean; search: boolean };
  mail: { enabled: boolean; on: boolean }; my_name: string; email_prefs: Record<string, boolean>;
  theme: "system" | "light" | "dark";
  slack: { enabled: boolean; prefs: Record<string, boolean> };
  choices: {
    statuses: Choice[]; priorities: Choice[]; repeats: Choice[]; levels: Level[]; guest_levels: Level[];
    goal_statuses: Choice[]; sorts: Choice[]; due: Choice[]; email_kinds: Choice[]; file_kinds: Choice[]; themes: Choice[];
  };
  names: Names;
}

export interface TaskDetail {
  task: FullTask; project: Project; parent: { key: string; title: string } | null; subtasks: Task[];
  waits_on: { key: string; title: string; status: Status }[]; comments: Comment[];
  history: { actor: string; text: string; at: string }[]; people: string[]; milestones: Milestone[];
  labels: string[]; can_delete: boolean; watching: boolean; can_make_files: boolean; on_calendar: boolean;
  /** The goals this task counts toward, and every goal to pick from (both empty for outside accounts). */
  goals: GoalRef[]; goal_choices: GoalRef[];
  note: string | null; names: Names;
}

export interface GoalRef { id: string; title: string }

export interface ProjectData {
  project: Project; tasks: Task[]; milestones: Milestone[]; people: string[]; labels: string[]; names: Names;
}

export interface TimelineRow {
  kind: "task" | "group" | "milestone"; key?: string; title?: string; status?: Status; status_label?: string;
  start?: number; span?: number; clipped?: boolean; late?: boolean; at_risk?: boolean; start_iso?: string;
  due_iso?: string; waits_on?: string[]; assignees?: string[]; name?: string; at?: number; date?: string;
}
export interface Timeline {
  begin: string; days: number; today: number | null; rows: TimelineRow[];
  ticks: { at: number; label: string; month: string; month_start: boolean }[];
  weekends: { at: number; span: number }[]; undated: { key: string; title: string; status: Status }[];
}

export interface Goal {
  id: string; title: string; description: string; owner: string; due: string | null;
  /** A private project the reader can't see has no key and reads "A private project". */
  projects: { key: string | null; name: string; team: string; done: number; total: number }[];
  done: number; total: number; percent: number; can_edit: boolean;
  /** Tasks linked to the goal one by one. A private one shows with no key, as "A private task". */
  tasks: { key: string | null; title: string; status: Status; project: string }[];
  latest: { status: string; body: string; at: string; author: string } | null;
  updates: { status: string; body: string; at: string; author: string }[];
}

export interface ProjectStats {
  total: number; open: number; done: number; overdue: number; due_this_week: number; no_date: number; unassigned: number;
  done_this_week: number; by_status: Record<string, number>; by_priority: Record<string, number>;
  by_section: { name: string; open: number; done: number }[]; by_person: { email: string | null; open: number; overdue: number }[];
  weeks: { week: string; created: number; completed: number; total: number; done: number }[];
}
