import { PricesGate } from "@/components/prices-only";

export default function RequestsLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <PricesGate>{children}</PricesGate>;
}
