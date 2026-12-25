// The top bar: menu, the global Create button, search, help and your account.
import {
  CircleCheckIcon, FolderPlusIcon, KeyboardIcon, LogOutIcon, MenuIcon, MonitorIcon, MoonIcon, PanelLeftIcon, PlusIcon,
  SearchIcon, SettingsIcon, SunIcon, TargetIcon,
 DownloadIcon, LayoutTemplateIcon, NotebookPenIcon,} from "lucide-react";
import { patch } from "@/api";
import { setData } from "@/data";
import { navigate } from "@/router";
import type { Me } from "@/types";
import { Avatar, Name } from "@/components/common";
import { attempt } from "@/components/toast";
import { Kbd } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem,
  DropdownMenuSeparator, DropdownMenuShortcut, DropdownMenuSub, DropdownMenuSubContent, DropdownMenuSubTrigger,
  DropdownMenuTrigger, Tooltip,
} from "@/components/ui/menus";

export function TopBar({ me, onMenu, onToggleSidebar, onSearch, onHelp, onCreateTask }: {
  me: Me; onMenu: () => void; onToggleSidebar: () => void; onSearch: () => void; onHelp: () => void; onCreateTask: () => void;
}) {
  const canProject = me.teams.some((t) => t.can_create);
  return (
    <header className="flex h-12 shrink-0 items-center gap-2 border-b bg-background px-2 md:px-3">
      <Button variant="ghost" size="icon-sm" className="md:hidden" aria-label="Open menu" onClick={onMenu}><MenuIcon /></Button>
      <Tooltip content="Show or hide the sidebar">
        <Button variant="ghost" size="icon-sm" className="hidden md:inline-flex" aria-label="Show or hide the sidebar" onClick={onToggleSidebar}><PanelLeftIcon /></Button>
      </Tooltip>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button size="sm" className="px-3"><PlusIcon />Create</Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-52">
          <DropdownMenuItem onSelect={onCreateTask}><CircleCheckIcon />Task<DropdownMenuShortcut>Tab Q</DropdownMenuShortcut></DropdownMenuItem>
          {canProject && <DropdownMenuItem onSelect={() => navigate("/projects/new")}><FolderPlusIcon />Project</DropdownMenuItem>}
          {!me.guest && <DropdownMenuItem onSelect={() => navigate("/goals?new=1")}><TargetIcon />Goal</DropdownMenuItem>}
          {!me.guest && <DropdownMenuItem onSelect={() => navigate("/templates")}><LayoutTemplateIcon />Project from a template</DropdownMenuItem>}
          {!me.guest && <DropdownMenuItem onSelect={() => navigate("/notes")}><NotebookPenIcon />Tasks from meeting notes</DropdownMenuItem>}
          {!me.guest && <DropdownMenuSeparator />}
          {!me.guest && <DropdownMenuItem onSelect={() => navigate("/import/jira")}><DownloadIcon />Import from Jira</DropdownMenuItem>}
        </DropdownMenuContent>
      </DropdownMenu>
      <div className="flex flex-1 justify-center px-2">
        <button type="button" onClick={onSearch}
          className="flex h-(--field-h) w-full max-w-md items-center gap-2 rounded-[7px] border border-input bg-card px-3 text-[13px] text-muted-foreground transition-colors hover:bg-muted max-sm:size-(--field-h) max-sm:max-w-none max-sm:justify-center max-sm:px-0 max-sm:flex-none max-sm:ml-auto">
          <SearchIcon className="size-4 shrink-0" /><span className="flex-1 text-left max-sm:sr-only">Search</span>
          <Kbd className="max-sm:hidden">Ctrl K</Kbd>
        </button>
      </div>
      <Tooltip content="Keyboard shortcuts">
        <Button variant="ghost" size="icon-sm" className="max-sm:hidden" aria-label="Keyboard shortcuts" onClick={onHelp}><KeyboardIcon /></Button>
      </Tooltip>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button type="button" className="rounded-full focus-visible:ring-[3px] focus-visible:ring-ring/40 focus-visible:outline-none">
            <Avatar email={me.me} size="md" tip={false} /><span className="sr-only"> Your account</span>
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-60">
          <DropdownMenuLabel className="flex items-center gap-2 py-2 text-foreground">
            <Avatar email={me.me} size="lg" tip={false} />
            <span className="min-w-0"><span className="block truncate text-sm font-medium"><Name email={me.me} /></span>
              <span className="block truncate text-xs font-normal text-muted-foreground">{me.me}</span></span>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => navigate("/settings")}><SettingsIcon />Settings</DropdownMenuItem>
          <DropdownMenuSub>
            <DropdownMenuSubTrigger>{me.theme === "dark" ? <MoonIcon /> : me.theme === "light" ? <SunIcon /> : <MonitorIcon />}Theme</DropdownMenuSubTrigger>
            <DropdownMenuSubContent>
              <DropdownMenuRadioGroup value={me.theme} onValueChange={(v) => void attempt(async () => setData("/me", await patch<Me>("/me", { theme: v })))}>
                {me.choices.themes.map(([k, l]) => <DropdownMenuRadioItem key={k} value={k}>{l}</DropdownMenuRadioItem>)}
              </DropdownMenuRadioGroup>
            </DropdownMenuSubContent>
          </DropdownMenuSub>
          <DropdownMenuItem onSelect={onHelp}><KeyboardIcon />Keyboard shortcuts<DropdownMenuShortcut>?</DropdownMenuShortcut></DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem disabled><LogOutIcon />Signed in through Canvas</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </header>
  );
}
