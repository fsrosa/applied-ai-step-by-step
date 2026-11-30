// @vitest-environment jsdom
import { act, fireEvent, render, screen } from "@testing-library/react";
import { exampleLesson } from "../domain/__fixtures__/builders";
import { describeScene } from "../domain/scene-description";
import LessonPlayer from "./LessonPlayer";
import { installDom } from "./test-dom";

const lesson = exampleLesson;

function renderPlayer() {
  return render(<LessonPlayer lesson={lesson} codeHtml={{}} pager={{ prev: null, next: null }} />);
}

describe("LessonPlayer", () => {
  beforeEach(() => {
    installDom({ reducedMotion: true });
    window.history.replaceState(null, "", "/lessons/example");
  });

  it("arrow keys move between steps and the URL follows with replaceState", () => {
    const spy = vi.spyOn(window.history, "replaceState");
    renderPlayer();
    act(() => {
      fireEvent.keyDown(window, { key: "ArrowRight" });
    });
    expect(screen.getByRole("heading", { level: 2, name: lesson.steps[1]!.title })).toBeTruthy();
    expect(spy).toHaveBeenLastCalledWith(null, "", `/lessons/example?step=${lesson.steps[1]!.id}`);
    act(() => {
      fireEvent.keyDown(window, { key: "ArrowLeft" });
    });
    expect(window.location.search).toBe("");
  });

  it("a deep link opens the named step", () => {
    window.history.replaceState(null, "", "/lessons/example?step=tool-sprawl");
    renderPlayer();
    expect(screen.getByRole("heading", { level: 2, name: lesson.steps[5]!.title })).toBeTruthy();
  });

  it("shortcuts are ignored with modifiers", () => {
    renderPlayer();
    act(() => {
      fireEvent.keyDown(window, { key: "ArrowRight", metaKey: true });
    });
    expect(screen.getByRole("heading", { level: 2, name: lesson.steps[0]!.title })).toBeTruthy();
  });

  it("announces the new step politely", () => {
    renderPlayer();
    act(() => {
      fireEvent.click(screen.getByRole("button", { name: /^Step 3 of 8/ }));
    });
    expect(screen.getByRole("status").textContent).toMatch(/^Step 3 of 8: /);
  });
});

describe("DiagramStage with reduced motion", () => {
  beforeEach(() => {
    installDom({ reducedMotion: true });
    window.history.replaceState(null, "", "/lessons/example?step=validate-and-retry");
  });

  it("draws one group per component, styled links, order markers and a text description", () => {
    renderPlayer();
    const step = lesson.steps[3]!;
    const svg = document.querySelector("svg.dg") as SVGSVGElement;
    expect(svg.querySelectorAll("[data-entity]")).toHaveLength(step.scene.entities.length);
    for (const l of step.scene.links) expect(svg.querySelector(`.dg-link--${l.style}`)).not.toBeNull();
    expect(svg.querySelectorAll(".dg-token")).toHaveLength(0);
    const hops = step.scene.flows.reduce((n, f) => n + f.path.length - 1, 0);
    expect(svg.querySelectorAll(".dg-order")).toHaveLength(hops);
    expect(svg.querySelector("desc")?.textContent).toBe(describeScene(step.scene));
    expect(screen.getByRole("heading", { name: "Sequence" })).toBeTruthy();
  });
});
