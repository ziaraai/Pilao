import { PricesGate } from "@/components/prices-only";

export default function QuotesLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <PricesGate>{children}</PricesGate>;
}
