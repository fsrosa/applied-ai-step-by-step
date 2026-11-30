import { UI_ICONS, type UiIconName } from "../lib/ui-icons";

export function UiIcon({ name, size = 16 }: { name: UiIconName; size?: number }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d={UI_ICONS[name]} />
    </svg>
  );
}
