import type { TeamLine } from "@/lib/types";

const text = (lines: TeamLine[]) =>
  lines.map((l) => `« ${l.count} ${l.name} »`).join(" et ");

/** What « Ce sont les mêmes personnes » does, said before it is done (ADR-107). */
export function mergeText(group: TeamLine[]): string {
  const stays = group.filter((l) => l.kept);
  const goes = group.filter((l) => !l.kept);
  return `Pilao garde ${text(stays)} et enlève ${text(goes)}. Vous pourrez encore changer le nombre.`;
}

/** The number typed, or null when the field is emptied; undefined: not a number of people. */
export function typedHeadcount(value: string): number | null | undefined {
  const plain = value.replace(/\s/g, "");
  if (plain === "") return null;
  if (!/^\d{1,6}$/.test(plain)) return undefined;
  const count = Number(plain);
  return count <= 100000 ? count : undefined;
}
