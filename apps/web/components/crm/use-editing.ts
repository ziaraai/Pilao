"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";

/** Is the page's form open? Kept in its address (`?modifier=1`): « Modifier » in a list opens
 * the page on it, « Précédent » closes it. */
export function useEditing(): [boolean, (open: boolean) => void] {
  const router = useRouter();
  const path = usePathname();
  const params = useSearchParams();
  const set = (open: boolean) => {
    const next = new URLSearchParams(params.toString());
    if (open) next.set("modifier", "1");
    else next.delete("modifier");
    const query = next.toString();
    router.replace(query ? `${path}?${query}` : path, { scroll: false });
  };
  return [params.get("modifier") === "1", set];
}
