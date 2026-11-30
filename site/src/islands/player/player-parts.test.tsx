// @vitest-environment jsdom
import { fireEvent, render, screen, within } from "@testing-library/react";
import { exampleLesson } from "../../domain/__fixtures__/builders";
import { chipModels } from "../../domain/metrics";
import { installDom } from "../test-dom";
import { GuidePanel } from "./GuidePanel";
import { Inline } from "./Inline";
import { MetricChip } from "./MetricChip";
import { Stepper } from "./Stepper";

installDom();
const lesson = exampleLesson;

describe("MetricChip", () => {
  const chipAt = (step: number, id: string) => {
    const chip = chipModels(lesson, step).find((c) => c.id === id)!;
    render(
      <ul>
        <MetricChip chip={chip} shown={{ display: chip.display, changed: false }} runId={0} />
      </ul>,
    );
    return document.querySelector(`[data-metric="${id}"]`) as HTMLElement;
  };

  it("fewer parse failures read as improved, with a down glyph and spoken text", () => {
    const el = chipAt(1, "parse_failure_rate");
    expect(el.className).toContain("chip--improved");
    expect(el.querySelector(".chip__glyph")?.textContent).toBe("▼");
    expect(within(el).getByText(/Parse failures .*improved/)).toBeTruthy();
  });

  it("the first step shows no delta", () => {
    const el = chipAt(0, "success_rate");
    expect(el.className).toContain("chip--none");
    expect(el.querySelector(".chip__dnone")).not.toBeNull();
  });

  it("the info button reveals the definition and the measurement", () => {
    const el = chipAt(2, "success_rate");
    const button = within(el).getByRole("button", { name: /About Correct calls/ });
    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(within(el).getByRole("tooltip").textContent).toMatch(/n = 200/);
  });
});

describe("Stepper", () => {
  it("marks the current step and jumps on click", () => {
    const dispatch = vi.fn();
    render(<Stepper lesson={lesson} index={2} dispatch={dispatch} />);
    const current = screen.getByRole("button", { current: "step" });
    expect(current.textContent?.startsWith(`Step 3 of 8: ${lesson.steps[2]!.title}. `)).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: /^Step 6 of 8/ }));
    expect(dispatch).toHaveBeenCalledWith({ type: "go", index: 5, source: "user" });
  });

  it("disables previous on the first step", () => {
    render(<Stepper lesson={lesson} index={0} dispatch={vi.fn()} />);
    expect((screen.getByRole("button", { name: "Previous step" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("GuidePanel", () => {
  it("hides optional blocks that are null or empty", () => {
    render(<GuidePanel lesson={lesson} index={0} codeHtml={{}} nextLesson={null} />);
    expect(document.querySelector(".field-notes")).toBeNull();
    expect(screen.queryByText("View trace")).toBeNull();
  });

  it("links the trace only on the step that has one", () => {
    const at = lesson.steps.findIndex((s) => s.trace_url !== null);
    render(<GuidePanel lesson={lesson} index={at} codeHtml={{}} nextLesson={null} />);
    const link = screen.getByRole("link", { name: /View trace/ });
    expect(link.getAttribute("href")).toBe(lesson.steps[at]!.trace_url);
    expect(link.getAttribute("target")).toBe("_blank");
  });

  it("shows field notes when the step has production notes", () => {
    const at = lesson.steps.findIndex((s) => s.in_production.length > 0);
    render(<GuidePanel lesson={lesson} index={at} codeHtml={{}} nextLesson={null} />);
    expect(screen.getByRole("heading", { name: "In production" })).toBeTruthy();
  });
});

describe("Inline", () => {
  it("renders formatting as elements and never injects HTML", () => {
    const { container } = render(
      <p>
        <Inline text={'**12%** fail, `json.loads` and <img src=x onerror="alert(1)"> [docs](https://example.com)'} />
      </p>,
    );
    expect(container.querySelector("strong")?.textContent).toBe("12%");
    expect(container.querySelector("code")?.textContent).toBe("json.loads");
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain('<img src=x onerror="alert(1)">');
    expect(container.querySelector("a")?.getAttribute("rel")).toBe("noopener noreferrer");
  });
});
