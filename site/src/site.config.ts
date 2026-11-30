/** Site constants (not environment): name, author block, repository and licence. */
export const SITE = {
  name: "Applied AI, Step by Step",
  wordmark: { lead: "Applied AI", tail: ", step by step" },
  tagline: "Applied AI engineering patterns, measured step by step.",
  description:
    "Interactive walkthroughs of applied AI engineering: structured outputs, RAG, document ingestion, evals, observability, agents and production hardening. Every step is measured on real runs.",
  repoUrl: "https://github.com/fsrosa/applied-ai-step-by-step",
  licenseUrl: "https://github.com/fsrosa/applied-ai-step-by-step/blob/main/LICENSE",
  license: "MIT",
  author: {
    name: "Fabrício Rosa",
    initials: "FR",
    role: "Senior software engineer, AI engineering",
    github: "https://github.com/fsrosa",
    linkedin: "https://www.linkedin.com/in/f-rosa",
  },
} as const;
