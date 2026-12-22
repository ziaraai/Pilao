import { PricesGate } from "@/components/prices-only";

export default function NewContractLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <PricesGate>{children}</PricesGate>;
}
