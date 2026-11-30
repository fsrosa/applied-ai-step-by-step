/** jsdom gaps for component tests: matchMedia, IntersectionObserver, dialog. */
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

export function installDom({ reducedMotion = false } = {}) {
  window.matchMedia = vi.fn((query: string) => ({
    matches: query.includes("reduce") ? reducedMotion : false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
  if (!("IntersectionObserver" in window)) {
    class IO {
      observe() {}
      disconnect() {}
      unobserve() {}
      takeRecords() {
        return [];
      }
    }
    Object.assign(window, { IntersectionObserver: IO });
  }
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
    this.removeAttribute("open");
  };
}

afterEach(() => cleanup());
