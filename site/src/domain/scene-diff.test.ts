import { badge, entity, exampleLesson, group, link, movesAndExitsLesson, scene } from "./__fixtures__/builders";
import { diffScenes, isEmptyDiff } from "./scene-diff";

const stepScene = (i: number) => {
  const s = exampleLesson.steps[i];
  if (!s) throw new Error(`no step ${i}`);
  return s.scene;
};

describe("scene diff", () => {
  it("first render enters everything", () => {
    const d = diffScenes(null, stepScene(0));
    expect(d.entities.entered.map((e) => e.id)).toEqual(["user", "app", "llm", "validator", "tool"]);
    expect(d.links.entered).toHaveLength(4);
    expect(d.entities.exited).toEqual([]);
  });

  it("a status change is an update, not a new component", () => {
    const d = diffScenes(stepScene(5), stepScene(6));
    const llm = d.entities.updated.find((u) => u.next.id === "llm");
    expect(llm?.changes).toEqual(["status", "badges"]);
    expect(d.entities.entered.map((e) => e.id)).toEqual(["shortlist"]);
    expect(d.links.entered.map((l) => l.id)).toEqual(["app-shortlist"]);
  });

  it("a component that changes cell moves instead of re-entering", () => {
    const l = movesAndExitsLesson();
    const d = diffScenes(l.steps[0]?.scene ?? null, l.steps[1]?.scene ?? scene());
    const b = d.entities.updated.find((u) => u.next.id === "b");
    expect(b?.changes).toEqual(["position", "status"]);
    expect(d.entities.entered.map((e) => e.id)).toEqual(["d"]);
  });

  it("a component that disappears exits together with its connections", () => {
    const l = movesAndExitsLesson();
    const d = diffScenes(l.steps[0]?.scene ?? null, l.steps[1]?.scene ?? scene());
    expect(d.entities.exited.map((e) => e.id)).toEqual(["c"]);
    expect(d.links.exitedWithEntity.map((x) => x.id)).toEqual(["b-c"]);
    expect(d.links.exited).toEqual([]);
  });

  it("a removed connection between surviving components exits in the link phase", () => {
    const a = entity("a", "client", 0, 0);
    const b = entity("b", "service", 1, 0);
    const d = diffScenes(scene({ entities: [a, b], links: [link("a", "b")] }), scene({ entities: [a, b] }));
    expect(d.links.exited.map((x) => x.id)).toEqual(["a-b"]);
    expect(d.links.exitedWithEntity).toEqual([]);
  });

  it("badge order changes count as an update", () => {
    const a = entity("a", "client", 0, 0, { badges: [badge("x"), badge("y")] });
    const d = diffScenes(scene({ entities: [a] }), scene({ entities: [{ ...a, badges: [badge("y"), badge("x")] }] }));
    expect(d.entities.updated[0]?.changes).toEqual(["badges"]);
  });

  it("labels, sublabels and link attributes are compared field by field", () => {
    const a = entity("a", "client", 0, 0);
    const b = entity("b", "service", 1, 0);
    const prev = scene({ entities: [a, b], links: [link("a", "b")], groups: [group("g", "G", ["a"])] });
    const next = scene({
      entities: [{ ...a, label: "A2", sublabel: "sub" }, b],
      links: [{ ...link("a", "b"), style: "dashed", label: "x", arrow: "both", source: "b", target: "a" }],
      groups: [group("g", "G2", ["a", "b"])],
    });
    const d = diffScenes(prev, next);
    expect(d.entities.updated[0]?.changes).toEqual(["label", "sublabel"]);
    expect(d.links.updated[0]?.changes).toEqual(["style", "label", "arrow", "endpoints"]);
    expect(d.groups.updated[0]?.changes).toEqual(["label", "members"]);
    expect(isEmptyDiff(d)).toBe(false);
  });

  it("identical snapshots produce an empty diff", () => {
    expect(isEmptyDiff(diffScenes(stepScene(6), stepScene(6)))).toBe(true);
  });

  it("groups enter and exit by id", () => {
    const d = diffScenes(stepScene(6), stepScene(7));
    expect(d.groups.entered.map((g) => g.id)).toEqual(["guarantees"]);
    const back = diffScenes(stepScene(7), stepScene(6));
    expect(back.groups.exited.map((g) => g.id)).toEqual(["guarantees"]);
  });
});
