import { exampleLesson, fallbackLesson, movesAndExitsLesson, scene } from "./__fixtures__/builders";
import { diffScenes } from "./scene-diff";
import { describeScene, describeStatusChanges, kindName } from "./scene-description";

const stepScene = (i: number) => exampleLesson.steps[i]?.scene ?? scene();

describe("diagram description", () => {
  it("names every component with its kind, status and badges, then the connections", () => {
    const text = describeScene(stepScene(0));
    expect(text).toMatch(/^5 components\. User, client\. App, service, FastAPI, active\./);
    expect(text).toContain('json.loads, validator, error, badge "12% fail".');
    expect(text).toContain("Connections: User to App, both directions.");
    expect(text).toContain('App to json.loads, "parse".');
    expect(text).toContain("App to search_flights, unused.");
    expect(text).toMatch(/Groups: none\.$/);
  });

  it("describes groups, dashed and broken connections", () => {
    expect(describeScene(stepScene(7))).toContain("Groups: Correctness layers (6 tool schemas, Pydantic).");
    const fb = describeScene(fallbackLesson().steps[1]?.scene ?? scene());
    expect(fb).toContain("gateway to primary, broken.");
    expect(fb).toContain("gateway to traces, dashed.");
    expect(describeScene(scene())).toBe("0 components. Connections: none. Groups: none.");
  });

  it("uses readable kind names", () => {
    expect(kindName("llm")).toBe("LLM");
    expect(kindName("vector_db")).toBe("vector database");
    expect(kindName("search_index")).toBe("search index");
  });
});

describe("live region change summary", () => {
  it("announces added components and status changes", () => {
    const text = describeStatusChanges(diffScenes(stepScene(5), stepScene(6)));
    expect(text).toContain("Added Tool shortlist.");
    expect(text).toContain("LLM now active.");
  });

  it("announces removals and moves; first render is silent", () => {
    const l = movesAndExitsLesson();
    const text = describeStatusChanges(diffScenes(l.steps[0]?.scene ?? null, l.steps[1]?.scene ?? scene()));
    expect(text).toContain("Removed c.");
    expect(text).toContain("b moved.");
    expect(describeStatusChanges(diffScenes(null, stepScene(0)))).toBe("");
  });
});
