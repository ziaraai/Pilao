import { PricesGate } from "@/components/prices-only";

export default function OrdersLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <PricesGate>{children}</PricesGate>;
}
