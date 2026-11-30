/** Lesson-level derived content: headline numbers, SEO model, provenance links. */
import type { Lesson, MetricDef, Provenance } from "@contract/lesson";
import type { LessonPosition } from "./catalog-nav";
import { formatMetricValue } from "./metrics";

export const SITE_NAME = "Applied AI, Step by Step";

export interface HeadlineDelta {
  readonly metric: MetricDef;
  readonly label: string;
  readonly from: string;
  readonly to: string;
}

/** First declared metrics with a value on their first measured step and on the last step. */
export function headlineDeltas(lesson: Lesson, max = 2): HeadlineDelta[] {
  const last = lesson.steps[lesson.steps.length - 1];
  if (!last) return [];
  const out: HeadlineDelta[] = [];
  for (const metric of lesson.metrics) {
    if (out.length >= max) break;
    const firstIndex = lesson.steps.findIndex((s) => (s.metrics[metric.id] ?? null) !== null);
    const end = last.metrics[metric.id] ?? null;
    if (firstIndex === -1 || firstIndex === lesson.steps.length - 1 || end === null) continue;
    const start = lesson.steps[firstIndex]?.metrics[metric.id] ?? null;
    out.push({
      metric,
      label: metric.label,
      from: formatMetricValue(metric, start),
      to: formatMetricValue(metric, end),
    });
  }
  return out;
}

export function labCommitUrl(provenance: Provenance, repoUrl: string): string | null {
  if (provenance.placeholder || /^0+$/.test(provenance.lab_commit)) return null;
  return `${repoUrl}/commit/${provenance.lab_commit}`;
}

export interface SeoModel {
  readonly title: string;
  readonly description: string;
  readonly canonical: string;
  readonly ogImage: string;
  readonly ogImageAlt: string;
  readonly ogType: "article" | "website";
  readonly jsonLd: Record<string, unknown>;
}

export function absoluteUrl(siteUrl: string, path: string): string {
  return new URL(path, siteUrl.endsWith("/") ? siteUrl : `${siteUrl}/`).toString();
}

export function lessonSeo(lesson: Lesson, position: LessonPosition | null, siteUrl: string): SeoModel {
  const canonical = absoluteUrl(siteUrl, `lessons/${lesson.id}`);
  const ogImage = absoluteUrl(siteUrl, `og/${lesson.id}.png`);
  const track = position ? `${position.trackNumber} · ${position.trackTitle}` : null;
  return {
    title: `${lesson.title} · ${SITE_NAME}`,
    description: lesson.summary,
    canonical,
    ogImage,
    ogImageAlt: `${lesson.title}${track ? ` (${track})` : ""}: diagram and headline metrics.`,
    ogType: "article",
    jsonLd: {
      "@context": "https://schema.org",
      "@type": "LearningResource",
      name: lesson.title,
      description: lesson.summary,
      url: canonical,
      image: ogImage,
      inLanguage: "en",
      educationalLevel: lesson.level,
      timeRequired: `PT${lesson.minutes}M`,
      dateModified: lesson.provenance.run_date,
      learningResourceType: "Interactive walkthrough",
      isPartOf: { "@type": "WebSite", name: SITE_NAME, url: absoluteUrl(siteUrl, "") },
    },
  };
}
