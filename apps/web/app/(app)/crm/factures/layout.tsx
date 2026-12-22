import { PricesGate } from "@/components/prices-only";

export default function InvoicesLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <PricesGate>{children}</PricesGate>;
}
