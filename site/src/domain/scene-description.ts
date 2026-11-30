/** Text alternatives for the diagram (accessible description and live-region updates). */
import type { Entity, EntityKind, Link, Scene } from "@contract/lesson";
import type { SceneDiff } from "./scene-diff";

const KIND_NAME: Partial<Record<EntityKind, string>> = {
  llm: "LLM",
  mcp_server: "MCP server",
  search_index: "search index",
  vector_db: "vector database",
  ocr: "OCR",
};

export function kindName(kind: EntityKind): string {
  return KIND_NAME[kind] ?? kind.replace(/_/g, " ");
}

function describeEntity(e: Entity): string {
  const parts = [e.label, kindName(e.kind)];
  if (e.sublabel) parts.push(e.sublabel);
  if (e.status !== "idle") parts.push(e.status);
  if (e.badges.length > 0) {
    parts.push(`${e.badges.length === 1 ? "badge" : "badges"} ${e.badges.map((b) => `"${b.text}"`).join(", ")}`);
  }
  return parts.join(", ") + ".";
}

function describeLink(l: Link, labels: Map<string, string>): string {
  const a = labels.get(l.source) ?? l.source;
  const b = labels.get(l.target) ?? l.target;
  const parts = [l.arrow === "none" ? `${a} and ${b}` : `${a} to ${b}`];
  if (l.arrow === "both") parts.push("both directions");
  if (l.style === "dashed") parts.push("dashed");
  if (l.style === "muted") parts.push("unused");
  if (l.style === "broken") parts.push("broken");
  if (l.label) parts.push(`"${l.label}"`);
  return parts.join(", ") + ".";
}

export function describeScene(scene: Scene): string {
  const labels = new Map(scene.entities.map((e) => [e.id, e.label]));
  const n = scene.entities.length;
  const out = [`${n} ${n === 1 ? "component" : "components"}.`, ...scene.entities.map(describeEntity)];
  out.push(
    scene.links.length > 0
      ? `Connections: ${scene.links.map((l) => describeLink(l, labels)).join(" ")}`
      : "Connections: none.",
  );
  out.push(
    scene.groups.length > 0
      ? `Groups: ${scene.groups.map((g) => `${g.label} (${g.members.map((m) => labels.get(m) ?? m).join(", ")}).`).join(" ")}`
      : "Groups: none.",
  );
  return out.join(" ");
}

/** Short summary of what changed, for the polite live region. */
export function describeStatusChanges(diff: SceneDiff): string {
  if (diff.prev === null) return "";
  const out: string[] = [];
  for (const e of diff.entities.entered) out.push(`Added ${e.label}.`);
  for (const e of diff.entities.exited) out.push(`Removed ${e.label}.`);
  for (const u of diff.entities.updated) {
    if (u.changes.includes("status")) out.push(`${u.next.label} now ${u.next.status}.`);
    if (u.changes.includes("position")) out.push(`${u.next.label} moved.`);
  }
  return out.join(" ");
}
