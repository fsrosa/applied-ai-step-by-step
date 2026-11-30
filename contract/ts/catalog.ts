/* Generated from contract/schema/catalog.schema.json by json-schema-to-typescript. Do not edit: run make contract-gen. */

export type Id = string;
export type LessonStatus = "ready" | "coming_soon";

export interface Catalog {
  schema_version: 1;
  /**
   * @minItems 1
   */
  tracks: Track[];
}
export interface Track {
  id: Id;
  /**
   * @minItems 1
   */
  lessons: CatalogEntry[];
  summary: string | null;
  title: string;
}
export interface CatalogEntry {
  id: Id;
  status: LessonStatus;
  /**
   * One plain sentence for catalog cards; independent of the lesson file.
   */
  summary: string | null;
  title: string;
}
