"use client";

import { ProfileList } from "@/components/profile/profile-list";
import { REFERENCE_COLUMNS } from "@/lib/profile-columns";

/** The works already done (US-1.3): what a buyer asks about each, and whether its client may
 * be cited (ADR-099). */
export function References({ onChange }: { onChange: () => void }) {
  return (
    <ProfileList
      title="Références de chantiers"
      path="/profile/references"
      columns={REFERENCE_COLUMNS}
      add="Ajouter une référence"
      emptyText="Aucune référence : importez votre liste ou ajoutez-en une."
      excel={{ what: "référence(s)", id: "ref-import" }}
      onChange={onChange}
      nameOf={(r) => `${String(r.client_name)} — ${String(r.title)}`}
      badgeOf={(r) =>
        r.citation === "yes"
          ? { label: "Peut être cité", tone: "ok" }
          : r.citation === "no"
            ? { label: "Ne pas citer", tone: "warning" }
            : null
      }
    />
  );
}
