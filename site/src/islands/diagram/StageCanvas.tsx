import type { Layout, Scene } from "@contract/lesson";
import { orderMarkers, type OrderMarker, type TokenFrame } from "../../domain/flow-schedule";
import { gridGeometry, trimForBadges, type GridGeometry } from "../../domain/geometry";
import { diffScenes } from "../../domain/scene-diff";
import {
  finalCentres,
  planTransition,
  sampleTransition,
  type LinkFrame,
  type SceneFrame,
} from "../../domain/transition-plan";
import { TIMING } from "../../domain/timing";
import { Defs, defIds, DotGrid } from "./Defs";
import { EntityNode } from "./EntityNode";
import { FlowLayer } from "./FlowLayer";
import { GroupBox } from "./GroupBox";
import { LinkDecor, LinkPath } from "./LinkPath";

export interface StageCanvasProps {
  readonly idPrefix: string;
  readonly geo: GridGeometry;
  readonly frame: SceneFrame;
  readonly tokens: readonly TokenFrame[];
  readonly markers: readonly OrderMarker[];
  readonly newIds: ReadonlySet<string>;
  readonly hitIds: ReadonlySet<string>;
  readonly title: string;
  readonly description: string;
  readonly className?: string;
}

/** Pure SVG for one frame of the stage; the island feeds it frames, the home page a static one. */
export function StageCanvas(props: StageCanvasProps) {
  const { geo, frame, idPrefix } = props;
  const ids = defIds(idPrefix);
  const titleId = `${idPrefix}-title`;
  const descId = `${idPrefix}-desc`;
  const badged = new Set(frame.entities.filter((e) => e.data.badges.length > 0).map((e) => e.id));
  const links = frame.links.map((l): LinkFrame => {
    const seg = trimForBadges(geo, l, badged.has(l.data.source), badged.has(l.data.target));
    return seg === l ? l : { ...l, from: seg.from, to: seg.to };
  });
  return (
    <svg
      className={`dg${props.className ? ` ${props.className}` : ""}`}
      viewBox={`0 0 ${geo.width} ${geo.height}`}
      role="img"
      aria-labelledby={`${titleId} ${descId}`}
      style={{ aspectRatio: `${geo.width} / ${geo.height}` }}
    >
      <title id={titleId}>{props.title}</title>
      <desc id={descId}>{props.description}</desc>
      <Defs ids={ids} />
      <DotGrid geo={geo} />
      <g className="dg-groups">
        {frame.groups.map((g) => (
          <GroupBox key={g.id} frame={g} />
        ))}
      </g>
      <g className="dg-links">
        {links.map((l) => (
          <LinkPath key={l.id} frame={l} ids={ids} />
        ))}
      </g>
      <g className="dg-link-decors">
        {links.map((l) => (
          <LinkDecor key={l.id} frame={l} />
        ))}
      </g>
      <g className="dg-nodes">
        {frame.entities.map((e) => (
          <EntityNode key={e.id} frame={e} isNew={props.newIds.has(e.id)} hit={props.hitIds.has(e.id)} />
        ))}
      </g>
      <FlowLayer tokens={props.tokens} markers={props.markers} />
    </svg>
  );
}

const EMPTY = new Set<string>();

/** Final frame of a scene with order markers: the server-rendered preview on the home page. */
export function StaticScene({
  scene,
  layout,
  title,
  description,
  idPrefix = "hero",
}: {
  scene: Scene;
  layout: Layout;
  title: string;
  description: string;
  idPrefix?: string;
}) {
  const geo = gridGeometry(layout);
  const plan = planTransition(diffScenes(null, scene), geo, TIMING, { instant: true });
  const frame = sampleTransition(plan, Infinity);
  const markers = orderMarkers(scene, finalCentres(plan), geo);
  return (
    <StageCanvas
      idPrefix={idPrefix}
      geo={geo}
      frame={frame}
      tokens={[]}
      markers={markers}
      newIds={EMPTY}
      hitIds={EMPTY}
      title={title}
      description={description}
    />
  );
}
