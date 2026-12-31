// A headshot for an email signature: chosen here, cropped to a centred square in the browser, and sent as a square
// JPEG and a round PNG with clear corners (round in every email client, Outlook included). Used on Your settings
// for your own, and on Email signatures for anyone's.

import { useState } from "react";
import { api } from "../../lib/api";
import { Button, Labelled } from "../../ui/basics";
import { toast } from "../../ui/toast";
import "./photo.css";

const SIZE = 240;   // twice the usual 120 pixels, for sharp screens

function load(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onerror = () => reject(new Error("That file couldn't be read."));
    r.onload = () => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error("Choose a photo (JPEG or PNG)."));
      img.src = String(r.result);
    };
    r.readAsDataURL(file);
  });
}

export async function crop(file: File): Promise<{ square: string; round: string }> {
  const img = await load(file);
  const side = Math.min(img.naturalWidth, img.naturalHeight);
  // Centred, a little above the middle on a tall photo, where faces usually are.
  const sx = (img.naturalWidth - side) / 2;
  const sy = img.naturalHeight > img.naturalWidth ? Math.max(0, (img.naturalHeight - side) * 0.3) : 0;
  const draw = (round: boolean) => {
    const c = document.createElement("canvas");
    c.width = c.height = SIZE;
    const g = c.getContext("2d");
    if (!g) throw new Error("This browser can't crop photos.");
    if (round) { g.beginPath(); g.arc(SIZE / 2, SIZE / 2, SIZE / 2, 0, Math.PI * 2); g.closePath(); g.clip(); }
    else { g.fillStyle = "#fff"; g.fillRect(0, 0, SIZE, SIZE); }
    g.imageSmoothingQuality = "high";
    g.drawImage(img, sx, sy, side, side, 0, 0, SIZE, SIZE);
    return round ? c.toDataURL("image/png") : c.toDataURL("image/jpeg", 0.88);
  };
  return { square: draw(false), round: draw(true) };
}

export default function PhotoPicker({ email, photo, label, onDone }: {
  email?: string; photo: string; label: string; onDone: (view: any) => void;
}) {
  const [busy, setBusy] = useState(false);
  const send = async (body: any, done: string) => {
    setBusy(true);
    try { onDone(await api<any>("/api/signatures/photo", { ...body, ...(email ? { email } : {}) })); toast(done); }
    catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
  };
  return (
    <div className="sg-photo">
      {photo ? <img src={photo} alt="" width={72} height={72} /> : <span className="sg-photo-empty" aria-hidden="true" />}
      <div>
        <Labelled label={label} hint="A photo of a face, square or close to it: it's cropped to the middle.">{(id) =>
          <input id={id} type="file" accept="image/jpeg,image/png" disabled={busy} onChange={async (e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            try { await send(await crop(f), "Photo saved."); } catch (err) { toast((err as Error).message, { kind: "error" }); }
          }} />}</Labelled>
        {photo ? <Button size="small" busy={busy} onClick={() => send({ remove: true }, "Photo taken out.")}>Take out the photo</Button> : null}
      </div>
    </div>
  );
}
