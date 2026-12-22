import { PricesGate } from "@/components/prices-only";

export default function StatisticsLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <PricesGate>{children}</PricesGate>;
}
