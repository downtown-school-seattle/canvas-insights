// Your settings, in three tabs as in Asana: Profile, Notifications (email and Slack,
// kind by kind) and Integrations (Google, Slack, email sending, Jira import).
import {
  CalendarDaysIcon, CheckCircle2Icon, CircleDashedIcon, DownloadIcon, HardDriveIcon, MailIcon, MessageSquareIcon,
  MonitorIcon, MoonIcon, SunIcon,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { patch, post } from "@/api";
import { connectGoogle } from "@/google";
import { refresh, setData } from "@/data";
import { Link, navigate, usePlace } from "@/router";
import type { Me } from "@/types";
import { Avatar, PageHeader, useMe } from "@/components/common";
import { attempt } from "@/components/toast";
import { Badge, FieldRow, Input, OptionCards, SettingsCard } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Checkbox, Switch } from "@/components/ui/menus";
import { cn } from "@/lib/utils";

const TABS: [string, string][] = [["/settings", "Profile"], ["/settings/notifications", "Notifications"], ["/settings/integrations", "Integrations"]];

const save = (body: unknown, msg?: string) => attempt(async () => setData("/me", await patch<Me>("/me", body)), msg);

export function SettingsPage() {
  const place = usePlace();
  const path = place.path;
  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title="Settings">
        <nav aria-label="Settings" className="mt-3 -mb-px flex gap-5">
          {TABS.map(([to, label]) => (
            <Link key={to} to={to} aria-current={path === to ? "page" : undefined}
              className={cn("border-b-2 border-transparent pb-2 text-[13px] font-medium text-muted-foreground hover:text-foreground hover:no-underline",
                path === to && "border-primary text-foreground")}>{label}</Link>
          ))}
        </nav>
      </PageHeader>
      <div className="flex w-full max-w-3xl flex-col gap-5 px-4 py-6 md:px-6">
        {path === "/settings/notifications" ? <Notifications /> : path === "/settings/integrations" ? <Integrations /> : <Profile />}
      </div>
    </div>
  );
}

function Profile() {
  const me = useMe();
  const [name, setName] = useState(me.my_name);
  return (
    <>
      <form onSubmit={(e) => { e.preventDefault(); void save({ name }, "Saved."); refresh(); }}>
        <SettingsCard title="Profile" footer={<Button type="submit" size="sm" disabled={name === me.my_name}>Save</Button>}>
          <div className="flex items-center gap-4">
            <Avatar email={me.me} size="xl" tip={false} />
            <div><p className="font-medium">{me.my_name || me.me}</p><p className="text-[13px] text-muted-foreground">{me.me}</p>
              <p className="mt-1 flex gap-1">{me.admin && <Badge variant="accent">Admin</Badge>}{me.guest && <Badge variant="warning">Guest</Badge>}</p></div>
          </div>
          <FieldRow label="Your name" hint="as others see it"><Input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="Leave empty to use your email name" /></FieldRow>
        </SettingsCard>
      </form>
      <SettingsCard title="Appearance" description={`The same choice as in ${me.insights}, under Your settings. Text size is there too.`}>
        <OptionCards name="theme" value={me.theme} onChange={(v) => void save({ theme: v })} options={[
          { value: "system", title: "Match my device", body: "Light or dark, as your computer or phone is set.", icon: <MonitorIcon /> },
          { value: "light", title: "Light", body: "Always light.", icon: <SunIcon /> },
          { value: "dark", title: "Dark", body: "Always dark.", icon: <MoonIcon /> },
        ]} />
      </SettingsCard>
    </>
  );
}

function Notifications() {
  const me = useMe();
  const slack = me.slack.enabled;
  return (
    <SettingsCard title="Notifications" description="Everything shows in your Inbox. Choose what also reaches you by email or as a Slack message.">
      <div className="-mx-5 border-t">
        <div className="grid grid-cols-[1fr_4.5rem_4.5rem] items-center gap-2 border-b bg-muted/40 px-5 py-2 text-xs font-medium text-muted-foreground" aria-hidden="true">
          <span>When</span><span className="text-center">Email</span><span className="text-center">Slack</span>
        </div>
        <ul>
          {me.choices.email_kinds.map(([k, label]) => (
            <li key={k} className="grid grid-cols-[1fr_4.5rem_4.5rem] items-center gap-2 border-b px-5 py-3 last:border-0">
              <span className="text-[13px]">{label}</span>
              <span className="flex justify-center">
                <Switch checked={me.mail.on && !!me.email_prefs[k]} disabled={!me.mail.on} aria-label={`Email: ${label}`}
                  onCheckedChange={(v) => void save({ email_prefs: { ...me.email_prefs, [k]: v } })} />
              </span>
              <span className="flex justify-center">
                <Switch checked={slack && !!me.slack.prefs[k]} disabled={!slack} aria-label={`Slack: ${label}`}
                  onCheckedChange={(v) => void save({ slack_prefs: { ...me.slack.prefs, [k]: v } })} />
              </span>
            </li>
          ))}
        </ul>
      </div>
      {(!me.mail.on || !slack) && (
        <p className="text-xs text-muted-foreground">
          {!me.mail.on && "Email is off until Insights can send it. "}
          {!slack && "Slack is off until an Insights admin connects it. "}
          <Link to="/settings/integrations">See integrations</Link>
        </p>
      )}
    </SettingsCard>
  );
}

function Status({ on, children }: { on: boolean; children: ReactNode }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-xs font-medium", on ? "text-success" : "text-muted-foreground")}>
      {on ? <CheckCircle2Icon className="size-3.5" /> : <CircleDashedIcon className="size-3.5" />}{children}
    </span>
  );
}

function App({ icon, title, status, children, actions }: { icon: ReactNode; title: string; status: ReactNode; children: ReactNode; actions?: ReactNode }) {
  return (
    <li className="flex flex-col gap-3 border-b px-5 py-4 last:border-0 sm:flex-row sm:items-start">
      <span className="flex size-10 shrink-0 items-center justify-center rounded-lg border bg-muted/40 [&_svg]:size-5 [&_svg]:text-muted-foreground">{icon}</span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1"><h3 className="text-sm font-semibold">{title}</h3>{status}</div>
        <div className="mt-1 text-[13px] text-muted-foreground">{children}</div>
      </div>
      {actions && <div className="flex shrink-0 flex-wrap gap-2 sm:justify-end">{actions}</div>}
    </li>
  );
}

function Integrations() {
  const me = useMe();
  const g = me.google;
  const [ask, setAsk] = useState(false);
  const [removeCal, setRemoveCal] = useState(false);
  const notSetUp = "Not set up for your school yet (see Docket's setup guide).";
  const connect = (label: string) => <Button size="sm" variant="outline" onClick={connectGoogle}>{label}</Button>;
  return (
    <>
      <SettingsCard title="Your Google account" description="Connect once, for your calendar, your files and Drive search. Docket only gets the narrowest permissions Google offers.">
        <ul className="-mx-5 border-t">
          <App icon={<CalendarDaysIcon />} title="Google Calendar" status={<Status on={g.calendar}>{g.calendar ? "On" : g.enabled ? "Off" : "Not set up"}</Status>}
            actions={g.enabled && !g.connected ? <Button size="sm" onClick={connectGoogle}>Connect Google</Button> : undefined}>
            {g.enabled ? "Tasks assigned to you, with due dates, appear on a Docket calendar in Google Calendar and move when the task changes." : notSetUp}
          </App>
          <App icon={<HardDriveIcon />} title="Google Drive" status={<Status on={g.files}>{g.files && g.search ? "Files and search" : g.files ? "Files only" : g.enabled ? "Off" : "Not set up"}</Status>}
            actions={g.connected && (!g.files || !g.search) ? connect(g.files ? "Allow Drive search" : "Allow files") : undefined}>
            {g.enabled ? "Make Docs, Sheets and Slides from a task, upload files into your Drive, and search your Drive for a file to attach. Docket sees names and links, never what's inside." : notSetUp}
          </App>
        </ul>
        {g.connected && (
          <div className="flex items-center justify-between gap-3 rounded-lg bg-muted/50 px-3 py-2 text-[13px]">
            <span>Connected as {me.me}</span>
            <Button variant="ghost" size="sm" className="text-destructive hover:text-destructive" onClick={() => setAsk(true)}>Disconnect</Button>
          </div>
        )}
      </SettingsCard>

      <SettingsCard title="For everyone at school" description="Shared with Insights: set up once, in its Settings.">
        <ul className="-mx-5 border-t">
          <App icon={<MailIcon />} title="Email notifications" status={<Status on={me.mail.on}>{me.mail.on ? "Sending" : "Not set up"}</Status>}>
            {me.mail.on ? "Sent the way Insights sends its emails, as each person chooses in Notifications."
              : "Starts working when Insights' notices job and sending address are set up."}
          </App>
          <App icon={<MessageSquareIcon />} title="Slack" status={<Status on={me.slack.enabled}>{me.slack.enabled ? "Connected" : "Not set up"}</Status>}
            actions={me.slack.enabled ? <Button size="sm" variant="outline" asChild><Link to="/settings/notifications">Choose messages</Link></Button> : undefined}>
            {me.slack.enabled
              ? <>New and finished tasks post to each team's channel (set on the team). You can also get your own notifications as direct messages.</>
              : "An Insights admin connects Slack in Insights, under Settings."}
          </App>
        </ul>
      </SettingsCard>

      {!me.guest && (
        <SettingsCard title="Bring work in">
          <ul className="-mx-5 border-t">
            <App icon={<DownloadIcon />} title="Import from Jira" status={<Status on>Ready</Status>}
              actions={<Button size="sm" onClick={() => navigate("/import/jira")}>Import</Button>}>
              Upload the CSV file Jira exports. Docket makes the tasks, with their status, priority, assignees, dates, labels,
              subtasks and comments. No Jira password or token needed.
            </App>
          </ul>
        </SettingsCard>
      )}

      <Dialog open={ask} onOpenChange={setAsk} label="Disconnect Google" className="max-w-md">
        <DialogHeader><DialogTitle>Disconnect Google?</DialogTitle><DialogDescription>Docket stops updating your calendar and can't make, find or attach files for you until you connect again.</DialogDescription></DialogHeader>
        {g.calendar && <label className="flex items-center gap-2 text-[13px]"><Checkbox checked={removeCal} onCheckedChange={(v) => setRemoveCal(!!v)} />Also delete the Docket calendar from Google Calendar</label>}
        <DialogFooter>
          <Button variant="outline" onClick={() => setAsk(false)}>Cancel</Button>
          <Button variant="destructive" onClick={() => { setAsk(false); void attempt(async () => { await post("/me/google/disconnect", { remove_calendar: removeCal }); refresh("/me"); }, "Google disconnected."); }}>Disconnect</Button>
        </DialogFooter>
      </Dialog>
    </>
  );
}
