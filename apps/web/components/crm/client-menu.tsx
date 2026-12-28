"use client";

import { type MenuProps, useMenu } from "@/components/crm/menu-tools";
import { useSeesPrices } from "@/components/prices-only";
import { type MenuItem, RowMenu } from "@/components/row-menu";

/** « ⋯ » of a client, the same in the list and on its page (ADR-103). Archiving asks nothing:
 * « Annuler » and the tab « Archivés » bring it back. */
export function ClientMenu({
  client: c,
  onEdit,
  ...props
}: {
  client: { id: string; name: string };
  onEdit: () => void;
} & MenuProps & { archived: boolean }) {
  const seesPrices = useSeesPrices();
  const { archive, restore, go } = useMenu(props);
  const path = `/crm/clients/${c.id}`;
  const create = (screen: string) => () => go(`${screen}?client=${c.id}`);

  const back: MenuItem = {
    label: "Remettre",
    icon: "restore",
    onSelect: () =>
      restore(path, `« ${c.name} » est de nouveau dans vos clients.`),
  };
  const items: MenuItem[] = [
    { label: "Modifier", icon: "compose", onSelect: onEdit },
    ...(seesPrices
      ? ([
          {
            label: "Nouveau devis",
            icon: "quotes",
            onSelect: create("/crm/devis/nouveau"),
          },
          {
            label: "Nouveau contrat",
            icon: "contracts",
            onSelect: create("/crm/contrats/nouveau"),
          },
        ] as const)
      : []),
    {
      label: "Nouveau chantier",
      icon: "projects",
      onSelect: create("/crm/chantiers/nouveau"),
    },
    ...(seesPrices
      ? ([
          {
            label: "Nouvelle facture",
            icon: "invoice",
            onSelect: create("/crm/factures/nouvelle"),
          },
        ] as const)
      : []),
    {
      label: "Archiver",
      icon: "archive",
      onSelect: () =>
        archive(
          path,
          `« ${c.name} » est archivé : ses devis, contrats et factures restent.`,
        ),
    },
  ];
  return (
    <RowMenu
      label={`Actions sur ${c.name}`}
      items={props.archived ? [back] : items}
    />
  );
}
