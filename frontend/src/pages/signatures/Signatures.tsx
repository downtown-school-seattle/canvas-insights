// Email signatures (insights/signatures.py): templates made of blocks, campaigns on dates, the fields people fill in
// themselves, and the images signatures use. Account changes sets them in Gmail. The preview is the server's own
// rendering, in a sandboxed frame.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { appName } from "../../lib/boot";
import { remember } from "../../shell/Find";
import { AppLink } from "../../shell/Shell";
import { Button, Check, Labelled, Loading, Notice, NumberInput, PageHead, Select, Sheet, TextArea, TextInput, plural } from "../../ui/basics";
import { FieldGroup, Full } from "../../ui/fieldgroup";
import { useConfirm } from "../../ui/overlay";
import { Segmented } from "../../ui/pick";
import { toast } from "../../ui/toast";
import PhotoPicker from "./PhotoPicker";
import "./signatures.css";

const KEY = ["/api/signatures"];
const BLOCK_NAMES: Record<string, string> = { text: "Line of text", image: "Image", photo: "Person's photo", links: "Links or icons",
  divider: "Divider", space: "Space", campaign: "Campaign banner", html: "Pasted HTML" };
const STYLE_NAMES: Record<string, string> = { name: "Name (large, bold)", title: "Title (grey)", normal: "Normal", bold: "Bold", small: "Small print" };
const NEW_BLOCK: Record<string, any> = { text: { text: "", style: "normal" }, image: { asset: "", width: 120 }, photo: { width: 120, shape: "round" },
  links: { items: [{ label: "", url: "" }], size: 24 }, space: { height: 12 } };

function ColorPick({ label, value, fallback, onChange, none = "Default" }: { label: string; value: string; fallback: string; onChange: (v: string) => void; none?: string }) {
  return <Labelled label={label}>{(id) => <span className="sg-color-pick">
    <input id={id} type="color" value={/^#[0-9a-f]{6}$/i.test(value) ? value : fallback} onChange={(e) => onChange(e.target.value)} />
    {value ? <><code>{value}</code><Button size="small" onClick={() => onChange("")}>{none}</Button></> : <span className="u-small u-muted">{none}</span>}
  </span>}</Labelled>;
}
const FONT_NAMES: Record<string, string> = { sans: "Arial", serif: "Georgia", verdana: "Verdana", trebuchet: "Trebuchet" };
const err = (e: unknown) => toast((e as Error).message, { kind: "error" });
const split = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
const uid = () => Math.random().toString(36).slice(2, 10);

export default function Signatures() {
  const q = useQuery<any>({ queryKey: KEY });
  const [tab, setTab] = useState("templates");
  useEffect(() => { document.title = `Email signatures · ${appName()}`; remember("Email signatures"); }, []);
  if (q.isPending) return <><PageHead kicker="Admin" title="Email signatures" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Admin" title="Email signatures" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  return (
    <div className="sg-page">
      <PageHead kicker="Admin" title="Email signatures" actions={<Segmented label="Show" value={tab} onChange={setTab}
        options={[["templates", "Templates"], ["campaigns", "Campaigns"], ["fields", "People's fields"], ["images", "Images"]]} />} />
      <Notice>Signatures go into Gmail from <AppLink href="/lifecycle">Account changes</AppLink> (switch on <strong>Set everyone's Gmail signature</strong> there): each person's own, on every address they send as, whenever it changes.</Notice>
      {tab === "templates" ? <Templates d={d} /> : tab === "campaigns" ? <Campaigns d={d} /> : tab === "fields" ? <Fields d={d} /> : <Images d={d} />}
    </div>
  );
}

function useSave() {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const save = async (body: any, done = "Saved.") => {
    setBusy(true);
    try { qc.setQueryData(KEY, await api<any>("/api/signatures", body)); toast(done); return true; }
    catch (e) { err(e); return false; } finally { setBusy(false); }
  };
  return [busy, save] as const;
}

function Preview({ d, template, stamp }: { d: any; template?: string; stamp: number }) {
  const [email, setEmail] = useState<string>("");
  const src = `/api/signatures/preview?${template ? `template=${encodeURIComponent(template)}&` : ""}${email ? `email=${encodeURIComponent(email)}&` : ""}v=${stamp}`;
  return (
    <div className="sg-preview">
      <Labelled label="Preview as">{(id) => <Select id={id} value={email} onChange={setEmail}
        options={[["", "You"], ...d.people.map((p: any) => [p.email, `${p.name || p.email} (${p.kind || "person"})`] as [string, string])]} />}</Labelled>
      <iframe title="Signature preview" sandbox="" src={src} className="sg-frame" />
      <p className="u-fine">As saved. Save to see changes here.</p>
    </div>
  );
}

function Templates({ d }: { d: any }) {
  const [busy, save] = useSave();
  const confirm = useConfirm();
  const [list, setList] = useState<any[]>(() => JSON.parse(JSON.stringify(d.config.templates)));
  const [cur, setCur] = useState<string>(list[0]?.id || "");
  const [font, setFont] = useState(d.config.font);
  const [color, setColor] = useState(d.config.color);
  const [stamp, setStamp] = useState(Date.now());
  const t = list.find((x) => x.id === cur);
  const set = (patch: any) => setList(list.map((x) => (x.id === cur ? { ...x, ...patch } : x)));
  const setBlock = (i: number, patch: any) => set({ blocks: t.blocks.map((b: any, j: number) => (j === i ? { ...b, ...patch } : b)) });
  const move = (i: number, by: number) => { const b = [...t.blocks]; const [x] = b.splice(i, 1); b.splice(i + by, 0, x); set({ blocks: b }); };
  const add = () => {
    const n = { id: uid(), name: list.length ? "New template" : "Staff", audience: { kinds: ["staff"], units: [], departments: [] },
      blocks: [{ type: "text", text: "{name}", style: "name" }, { type: "text", text: "{title}, {school}", style: "title" }, { type: "text", text: "{phone}", style: "normal" }] };
    setList([...list, n]); setCur(n.id);
  };
  const doSave = async () => { if (await save({ templates: list, font, color })) setStamp(Date.now()); };
  const assets = [["", "Choose an image"], ...d.assets.map((a: any) => [a.id, a.name])] as [string, string][];
  return (
    <div className="sg-split">
      <Sheet title="Templates" hint="A person gets the first template that fits them, from the top.">
        <ol className="sg-list">{list.map((x, i) => <li key={x.id}><button type="button" className={x.id === cur ? "is-on" : ""} onClick={() => setCur(x.id)}>
          {i + 1}. {x.name}<span className="u-fine"> {(x.audience.kinds || []).join(", ") || "everyone"}{x.audience.units?.length ? ` · ${x.audience.units.join(", ")}` : ""}</span></button></li>)}</ol>
        <p><Button size="small" onClick={add}>Add a template</Button></p>
        <FieldGroup title="Every template">
          <Labelled label="Font">{(id) => <Select id={id} value={font} onChange={setFont} options={d.fonts.map((f: string) => [f, FONT_NAMES[f] || f] as [string, string])} />}</Labelled>
          <Labelled label="Text colour">{(id) => <span className="sg-color"><input id={id} type="color" value={/^#[0-9a-f]{6}$/i.test(color) ? color : "#24272b"} onChange={(e) => setColor(e.target.value)} /> <code>{color}</code></span>}</Labelled>
        </FieldGroup>
      </Sheet>
      {t ? <Sheet title={t.name} hint="Fields in braces are filled in for each person. A line whose fields are all empty is left out.">
        <FieldGroup title="Template">
          <Labelled label="Name">{(id) => <TextInput id={id} value={t.name} onChange={(v) => set({ name: v })} />}</Labelled>
          <Full className="sg-checks"><span className="u-small">For</span>
            {(["staff", "student"] as const).map((k) => <Check key={k} checked={(t.audience.kinds || []).includes(k)}
              onChange={(v) => set({ audience: { ...t.audience, kinds: v ? [...t.audience.kinds, k] : t.audience.kinds.filter((x: string) => x !== k) } })}>{k === "staff" ? "Staff" : "Students"}</Check>)}</Full>
          <Labelled label="Only these Google units (optional)" hint="Prefixes, like /Staff/Faculty.">{(id) => <TextInput id={id} value={(t.audience.units || []).join(", ")} onChange={(v) => set({ audience: { ...t.audience, units: split(v) } })} />}</Labelled>
          <Labelled label="Only these departments (optional)" hint="As Google's directory has them.">{(id) => <TextInput id={id} value={(t.audience.departments || []).join(", ")} onChange={(v) => set({ audience: { ...t.audience, departments: split(v) } })} />}</Labelled>
        </FieldGroup>
        <FieldGroup title="Layout">
          <Labelled label="Blocks">{(id) => <Select id={id} value={t.layout || "stacked"} onChange={(v) => set({ layout: v })}
            options={[["stacked", "One under another"], ["columns", "Side by side: a left and a right column"]]} />}</Labelled>
          {t.layout === "columns" ? <ColorPick label="Line between the columns" value={t.divider || ""} fallback="#d0d0d0" none="No line" onChange={(v) => set({ divider: v })} /> : null}
          <ColorPick label="Link colour" value={t.link_color || ""} fallback="#1155cc" onChange={(v) => set({ link_color: v })} />
        </FieldGroup>
        <Preview d={d} template={t.id} stamp={stamp} />
        <p className="u-small u-muted">Fields: {[...d.directory_fields, ...d.config.fields.map((f: any) => f.key)].map((k: string) => `{${k}}`).join(" ")}; in pasted HTML, the person's photo too: {"{photo}"} (round) or {"{photo_square}"}.</p>
        <ol className="sg-blocks">{t.blocks.map((b: any, i: number) => <li key={i} className="sg-block">
          <div className="sg-block-head"><strong>{BLOCK_NAMES[b.type]}{t.layout === "columns" ? <span className="u-fine u-muted"> · {b.column === "left" ? "left column" : "right column"}</span> : null}</strong>
            <span className="sg-block-tools">
              {t.layout === "columns" ? <Button size="small" onClick={() => setBlock(i, { column: b.column === "left" ? "right" : "left" })}
                aria-label={`Move ${BLOCK_NAMES[b.type]} to the ${b.column === "left" ? "right" : "left"} column`}>{b.column === "left" ? "To the right" : "To the left"}</Button> : null}
              <Button size="small" disabled={i === 0} onClick={() => move(i, -1)} aria-label={`Move ${BLOCK_NAMES[b.type]} up`}>Up</Button>
              <Button size="small" disabled={i === t.blocks.length - 1} onClick={() => move(i, 1)} aria-label={`Move ${BLOCK_NAMES[b.type]} down`}>Down</Button>
              <Button size="small" onClick={() => set({ blocks: t.blocks.filter((_: any, j: number) => j !== i) })} aria-label={`Take out ${BLOCK_NAMES[b.type]}`}>Take out</Button>
            </span></div>
          {b.type === "text" ? <div className="sg-row">
            <Labelled label="Label before it (optional)" hint="In bold, like Email:">{(id) => <TextInput id={id} value={b.label || ""} onChange={(v) => setBlock(i, { label: v })} />}</Labelled>
            <Labelled label="Text">{(id) => <TextInput id={id} value={b.text} onChange={(v) => setBlock(i, { text: v })} spellCheck={false} />}</Labelled>
            <Labelled label="Link (optional)" hint="mailto:{email}, tel:{phone} or https://">{(id) => <TextInput id={id} value={b.link || ""} onChange={(v) => setBlock(i, { link: v })} spellCheck={false} />}</Labelled>
            <Labelled label="Style">{(id) => <Select id={id} value={b.style} onChange={(v) => setBlock(i, { style: v })} options={d.styles.map((s: string) => [s, STYLE_NAMES[s] || s] as [string, string])} />}</Labelled>
            <ColorPick label="Colour" value={b.color || ""} fallback={color} onChange={(v) => setBlock(i, { color: v })} />
          </div> : null}
          {b.type === "photo" ? <><div className="sg-row">
            <Labelled label="Size (pixels)">{(id) => <NumberInput id={id} min={40} max={300} value={b.width || 120} onChange={(v) => setBlock(i, { width: v })} />}</Labelled>
            <Labelled label="Shape">{(id) => <Select id={id} value={b.shape || "round"} onChange={(v) => setBlock(i, { shape: v })} options={[["round", "Round"], ["square", "Square"]]} />}</Labelled>
          </div>
          <p className="u-small u-muted">Each person's own, from Your settings → Your email signature (or set for them under People's fields). Left out for people without one.</p></> : null}
          {b.type === "space" ? <div className="sg-row">
            <Labelled label="Height (pixels)">{(id) => <NumberInput id={id} min={2} max={60} value={b.height || 12} onChange={(v) => setBlock(i, { height: v })} />}</Labelled>
          </div> : null}
          {b.type === "image" ? <div className="sg-row">
            <Labelled label="Image">{(id) => <Select id={id} value={b.asset || ""} onChange={(v) => setBlock(i, { asset: v })} options={assets} />}</Labelled>
            <Labelled label="Width (pixels)">{(id) => <NumberInput id={id} min={16} max={600} value={b.width || 120} onChange={(v) => setBlock(i, { width: v })} />}</Labelled>
            <Labelled label="Link (optional)">{(id) => <TextInput id={id} value={b.link || ""} onChange={(v) => setBlock(i, { link: v })} placeholder="https://" />}</Labelled>
            <Labelled label="Words for people who can't see it">{(id) => <TextInput id={id} value={b.alt || ""} onChange={(v) => setBlock(i, { alt: v })} />}</Labelled>
          </div> : null}
          {b.type === "links" ? <div>
            {(b.items || []).map((it: any, k: number) => <div key={k} className="sg-row">
              <Labelled label="Label">{(id) => <TextInput id={id} value={it.label} onChange={(v) => setBlock(i, { items: b.items.map((x: any, m: number) => (m === k ? { ...x, label: v } : x)) })} />}</Labelled>
              <Labelled label="Link">{(id) => <TextInput id={id} value={it.url} onChange={(v) => setBlock(i, { items: b.items.map((x: any, m: number) => (m === k ? { ...x, url: v } : x)) })} placeholder="https://, mailto: or tel:" />}</Labelled>
              <Labelled label="Icon (optional)">{(id) => <Select id={id} value={it.asset || ""} onChange={(v) => setBlock(i, { items: b.items.map((x: any, m: number) => (m === k ? { ...x, asset: v } : x)) })} options={[["", "No icon: the label"], ...assets.slice(1)]} />}</Labelled>
            </div>)}
            <div className="sg-actions">
              <Button size="small" onClick={() => setBlock(i, { items: [...(b.items || []), { label: "", url: "" }] })}>Add a link</Button>
              <Labelled label="Icon size (pixels)">{(id) => <NumberInput id={id} min={12} max={48} value={b.size || 20} onChange={(v) => setBlock(i, { size: v })} />}</Labelled>
            </div>
          </div> : null}
          {b.type === "campaign" ? <p className="u-small u-muted">The banner of whichever campaign is on today, if any (Campaigns).</p> : null}
          {b.type === "html" ? <Labelled label="HTML" hint="Paste a signature designed elsewhere (Signature Satori's, say). It's cleaned when you save: tables, text, links and images stay; scripts and anything else go. Fields in braces still work, in links and images too: src=&quot;{photo}&quot;, href=&quot;mailto:{email}&quot;.">{(id) =>
            <TextArea id={id} rows={6} value={b.html || ""} onChange={(v) => setBlock(i, { html: v })} spellCheck={false} />}</Labelled> : null}
        </li>)}</ol>
        <div className="sg-actions">
          <Select aria-label="Add a block" value="" onChange={(v: string) => v && set({ blocks: [...t.blocks, { type: v, column: "right", ...(NEW_BLOCK[v] || {}) }] })}
            options={[["", "Add a block…"], ...Object.entries(BLOCK_NAMES)] as [string, string][]} />
          <Button onClick={async () => { if (await confirm({ title: `Take out ${t.name}?`, yes: "Take it out", no: "Keep it", danger: true })) { setList(list.filter((x) => x.id !== cur)); setCur(list[0]?.id || ""); } }}>Take out this template</Button>
          <Button variant="primary" busy={busy} onClick={doSave}>Save templates</Button>
        </div>
      </Sheet> : <Sheet><p>No templates yet. <Button size="small" onClick={add}>Add a template</Button></p></Sheet>}
    </div>
  );
}

function Campaigns({ d }: { d: any }) {
  const [busy, save] = useSave();
  const [list, setList] = useState<any[]>(() => JSON.parse(JSON.stringify(d.config.campaigns)));
  const set = (i: number, patch: any) => setList(list.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  const assets = [["", "Choose an image"], ...d.assets.map((a: any) => [a.id, a.name])] as [string, string][];
  return (
    <Sheet title="Campaigns" hint="A banner (an image and a link) in templates' campaign block, between two dates. The first one on today is shown.">
      {list.map((c, i) => <FieldGroup key={c.id || i} title={c.name || "Campaign"}>
        <Labelled label="Name">{(id) => <TextInput id={id} value={c.name} onChange={(v) => set(i, { name: v })} />}</Labelled>
        <Labelled label="Banner">{(id) => <Select id={id} value={c.asset || ""} onChange={(v) => set(i, { asset: v })} options={assets} />}</Labelled>
        <Labelled label="Link">{(id) => <TextInput id={id} value={c.link || ""} onChange={(v) => set(i, { link: v })} placeholder="https://" />}</Labelled>
        <Labelled label="From">{(id) => <TextInput id={id} type="date" value={c.start || ""} onChange={(v) => set(i, { start: v })} />}</Labelled>
        <Labelled label="Until">{(id) => <TextInput id={id} type="date" value={c.end || ""} onChange={(v) => set(i, { end: v })} />}</Labelled>
        <Labelled label="Words for people who can't see it">{(id) => <TextInput id={id} value={c.alt || ""} onChange={(v) => set(i, { alt: v })} />}</Labelled>
        <Full className="sg-checks"><span className="u-small">In</span>
          {d.config.templates.map((t: any) => <Check key={t.id} checked={!c.templates?.length || c.templates.includes(t.id)}
            onChange={(v) => { const all = c.templates?.length ? c.templates : d.config.templates.map((x: any) => x.id); set(i, { templates: v ? [...all, t.id] : all.filter((x: string) => x !== t.id) }); }}>{t.name}</Check>)}
          <Button size="small" onClick={() => setList(list.filter((_, j) => j !== i))}>Take out this campaign</Button></Full>
      </FieldGroup>)}
      <div className="sg-actions">
        <Button onClick={() => setList([...list, { id: uid(), name: "New campaign", asset: "", link: "", start: "", end: "", templates: [] }])}>Add a campaign</Button>
        <Button variant="primary" busy={busy} onClick={() => save({ campaigns: list })}>Save campaigns</Button>
      </div>
    </Sheet>
  );
}

function SomeonesPhoto({ d }: { d: any }) {
  const [email, setEmail] = useState<string>(d.people[0]?.email || "");
  const q = useQuery<any>({ queryKey: [`/api/signatures/photo?email=${encodeURIComponent(email)}`], enabled: !!email });
  const qc = useQueryClient();
  return (
    <FieldGroup title="Someone's photo">
      <Full><p className="u-small u-muted">For people who haven't added their own, or to bring over the photos from your old signatures.</p></Full>
      <Labelled label="Person">{(id) => <Select id={id} value={email} onChange={setEmail}
        options={d.people.map((p: any) => [p.email, `${p.name || p.email} (${p.kind || "person"})`] as [string, string])} />}</Labelled>
      {email ? <Full><PhotoPicker key={email} email={email} photo={q.data?.photo || ""} label={`Photo for ${d.people.find((p: any) => p.email === email)?.name || email}`}
        onDone={(v) => qc.setQueryData([`/api/signatures/photo?email=${encodeURIComponent(email)}`], v)} /></Full> : null}
    </FieldGroup>
  );
}

function Fields({ d }: { d: any }) {
  const [busy, save] = useSave();
  const [list, setList] = useState<any[]>(() => JSON.parse(JSON.stringify(d.config.fields)));
  const set = (i: number, patch: any) => setList(list.map((f, j) => (j === i ? { ...f, ...patch } : f)));
  return (
    <Sheet title="People's fields" hint="What each person fills in themselves, on Your settings → Your email signature, along with their photo. Use them in templates in braces.">
      <p className="u-small u-muted">From Google's directory and the school, already: {d.directory_fields.map((k: string) => `{${k}}`).join(" ")}.</p>
      {list.map((f, i) => <div key={i} className="sg-row">
        <Labelled label="Label">{(id) => <TextInput id={id} value={f.label} onChange={(v) => set(i, { label: v })} />}</Labelled>
        <Labelled label="In templates" hint="Made from the label when you save.">{(id) => <TextInput id={id} value={f.key ? `{${f.key}}` : ""} onChange={() => undefined} readOnly />}</Labelled>
        <Labelled label="Hint for people">{(id) => <TextInput id={id} value={f.hint || ""} onChange={(v) => set(i, { hint: v })} />}</Labelled>
        <Button size="small" onClick={() => setList(list.filter((_, j) => j !== i))}>Take out</Button>
      </div>)}
      <div className="sg-actions">
        <Button onClick={() => setList([...list, { key: "", label: "", hint: "" }])}>Add a field</Button>
        <Button variant="primary" busy={busy} onClick={() => save({ fields: list })}>Save fields</Button>
      </div>
      {d.people.length ? <SomeonesPhoto d={d} /> : null}
    </Sheet>
  );
}

function Images({ d }: { d: any }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [busy, setBusy] = useState(false);
  const upload = (file: File | undefined) => {
    if (!file) return;
    const r = new FileReader();
    r.onload = async () => {
      setBusy(true);
      try { qc.setQueryData(KEY, await api<any>("/api/signatures/assets", { name: file.name.replace(/\.[^.]+$/, ""), data: String(r.result) })); toast("Uploaded."); }
      catch (e) { err(e); } finally { setBusy(false); }
    };
    r.readAsDataURL(file);
  };
  const remove = async (id: string, name: string) => {
    if (!(await confirm({ title: `Take out ${name}?`, body: "Signatures that use it show a broken image until they're updated.", yes: "Take it out", no: "Keep it", danger: true }))) return;
    try { qc.setQueryData(KEY, await api<any>("/api/signatures/assets", { remove: id })); } catch (e) { err(e); }
  };
  return (
    <Sheet title="Images" hint="Logos, banners and social icons, served from a public address so email clients can show them. PNG, JPEG or GIF, under 300 KB.">
      <Labelled label="Upload an image">{(id) => <input id={id} type="file" accept="image/png,image/jpeg,image/gif" disabled={busy} onChange={(e) => upload(e.target.files?.[0])} />}</Labelled>
      {d.assets.length ? <ul className="sg-assets">{d.assets.map((a: any) => <li key={a.id}>
        <img src={`/signature-assets/${a.path}`} alt="" />
        <span>{a.name}<span className="u-fine u-line">{a.url}</span></span>
        <Button size="small" onClick={() => remove(a.id, a.name)}>Take out</Button>
      </li>)}</ul> : <p className="u-muted u-small">No images yet.</p>}
      <p className="u-fine">{plural(d.assets.length, "image")}. Taking one out breaks signatures that use it until they're updated.</p>
    </Sheet>
  );
}
