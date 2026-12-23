import { Alert } from "@/components/ui";

/** Under the title of a draft the assistant made (ADR-069): it heard a name and quantities, a
 * person reads them before anything leaves. */
export function AssistantNote({ what }: { what: "devis" | "facture" }) {
  return (
    <Alert tone="info">
      <strong>Brouillon créé par l&apos;assistant.</strong> Relisez le client,
      les quantités et les prix avant{" "}
      {what === "devis" ? "de l'envoyer" : "de l'émettre"}.
    </Alert>
  );
}
