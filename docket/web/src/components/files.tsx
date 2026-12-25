// How files and links look: an icon by kind, and a readable size.
import { FileIcon, FileSpreadsheetIcon, FileTextIcon, LinkIcon, PresentationIcon } from "lucide-react";

export function fileIcon(label: string, mime: string) {
  if (label === "SHEET" || mime.includes("sheet") || mime.includes("csv") || mime.includes("excel"))
    return <FileSpreadsheetIcon className="text-[oklch(0.55_0.14_150)]" />;
  if (label === "SLIDES" || mime.includes("presentation") || mime.includes("powerpoint"))
    return <PresentationIcon className="text-[oklch(0.65_0.15_70)]" />;
  if (mime.includes("pdf")) return <FileTextIcon className="text-[oklch(0.55_0.18_25)]" />;
  if (label === "DOC" || mime.includes("document") || mime.includes("word") || mime.includes("text"))
    return <FileTextIcon className="text-[oklch(0.55_0.17_255)]" />;
  if (label === "WEB") return <LinkIcon className="text-muted-foreground" />;
  return <FileIcon className="text-muted-foreground" />;
}

export function fileSize(n: number | null) {
  if (!n) return "";
  return n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** What kind of Google file this is, in words. */
export function fileKind(mime: string) {
  if (mime.endsWith("google-apps.document")) return "Google Doc";
  if (mime.endsWith("google-apps.spreadsheet")) return "Google Sheet";
  if (mime.endsWith("google-apps.presentation")) return "Google Slides";
  if (mime.endsWith("google-apps.form")) return "Google Form";
  if (mime.includes("pdf")) return "PDF";
  if (mime.startsWith("image/")) return "Image";
  return "File";
}
