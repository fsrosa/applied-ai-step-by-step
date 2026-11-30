import type { Lesson } from "@contract/lesson";
import { gatewayFallbackFixture } from "./gateway-fallback";

/** Preview-only lessons authored in the site; they land in the "Fixtures" track. */
export const siteFixtures: readonly Lesson[] = [gatewayFallbackFixture];
