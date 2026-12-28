"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { FeedbackButton } from "@/components/feedback";
import { Icon } from "@/components/icon";
import { Logo } from "@/components/logo";
import {
  activeHref,
  commonNav,
  menuGroups,
  openWorkspace,
  rememberWorkspace,
  rememberedWorkspace,
  visibleNav,
  type NavItem,
  type WorkspaceKey,
} from "@/lib/modules";

const ENTRY =
  "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium";

function Entries({
  items,
  active,
  onClick,
}: {
  items: NavItem[];
  active: string | null;
  onClick: () => void;
}) {
  return (
    <>
      {items.map((item) => {
        const current = item.href === active;
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={onClick}
            aria-current={current ? "page" : undefined}
            className={`${ENTRY} ${current ? "bg-brand-green font-bold text-brand-navy" : "text-slate-800 hover:bg-white"}`}
          >
            <Icon name={item.icon} />
            {item.label}
          </Link>
        );
      })}
    </>
  );
}

/** The entries of the menu: flat with one workspace; with two, a header per workspace where
 * only the open one shows its entries (ADR-058), then the common entries after a line. */
function MenuEntries({
  modules,
  seesPrices,
  pathname,
  onNavigate,
}: {
  modules: string[];
  seesPrices: boolean;
  pathname: string;
  onNavigate: () => void;
}) {
  const router = useRouter();
  const remembered = rememberedWorkspace(); // kept by AppShell for each page shown
  const groups = menuGroups(modules, seesPrices);
  if (groups.length < 2) {
    const items = visibleNav(modules, seesPrices);
    return (
      <Entries
        items={items}
        active={activeHref(pathname, items)}
        onClick={onNavigate}
      />
    );
  }
  const open = openWorkspace(pathname, modules, remembered);
  const common = commonNav(modules);
  const openItems = groups.find((g) => g.key === open)?.items ?? [];
  const active = activeHref(pathname, [...openItems, ...common]);
  const go = (key: WorkspaceKey, home: string) => {
    rememberWorkspace(key);
    onNavigate();
    router.push(home);
  };
  return (
    <>
      {groups.map((group) => {
        const expanded = group.key === open;
        return (
          <div key={group.key} className="space-y-1">
            <button
              type="button"
              aria-expanded={expanded}
              onClick={() => (expanded ? undefined : go(group.key, group.home))}
              className={`flex w-full items-center gap-3 rounded-md px-3 py-2 text-left text-xs font-bold uppercase tracking-wide ${expanded ? "text-brand-navy" : "text-slate-600 hover:bg-white hover:text-brand-navy"}`}
            >
              <Icon name={group.icon} />
              <span className="flex-1">{group.label}</span>
              <Icon
                name="chevron"
                className={`h-4 w-4 transition-transform ${expanded ? "rotate-90" : ""}`}
              />
            </button>
            {expanded && (
              <div className="space-y-1 pb-2 pl-2">
                <Entries
                  items={group.items}
                  active={active}
                  onClick={onNavigate}
                />
              </div>
            )}
          </div>
        );
      })}
      <div className="my-2 border-t border-sidebar-line" />
      <Entries items={common} active={active} onClick={onNavigate} />
    </>
  );
}

/** The main menu: a column on the left of the screen; on a phone, a top bar that opens it. */
export function Sidebar({
  orgName,
  modules,
  seesPrices,
  onLogout,
  assistantPlace,
}: {
  orgName: string;
  modules: string[];
  seesPrices: boolean;
  onLogout: () => void;
  /** Where the assistant puts its button in the top bar of a phone. */
  assistantPlace?: React.Ref<HTMLDivElement>;
}) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);

  return (
    <>
      <div className="sticky top-0 z-20 flex h-14 items-center gap-1 border-b border-slate-200 bg-white px-4 lg:hidden print:hidden">
        <Link href="/accueil" aria-label="Accueil Pilao" className="mr-auto">
          <Logo className="h-7 w-auto" />
        </Link>
        <div ref={assistantPlace} className="contents" />
        <button
          type="button"
          className="inline-flex items-center gap-2 rounded-md px-2.5 py-1.5 text-sm font-semibold text-brand-navy hover:bg-slate-100"
          aria-expanded={open}
          aria-controls="sidebar"
          onClick={() => setOpen((o) => !o)}
        >
          <Icon name={open ? "close" : "menu"} />
          Menu
        </button>
      </div>
      {open && (
        <div
          className="fixed inset-0 z-30 bg-slate-900/30 lg:hidden"
          aria-hidden="true"
          onClick={close}
        />
      )}
      <aside
        id="sidebar"
        className={`${open ? "flex" : "hidden"} fixed inset-y-0 left-0 z-40 w-64 flex-col border-r border-sidebar-line bg-sidebar lg:sticky lg:top-0 lg:z-auto lg:flex lg:h-screen lg:w-60 lg:shrink-0 print:hidden!`}
      >
        <div className="px-5 pb-4 pt-6">
          <Link href="/accueil" aria-label="Accueil Pilao" onClick={close}>
            <Logo className="h-8 w-auto" />
          </Link>
        </div>
        <nav
          aria-label="Navigation principale"
          className="flex-1 space-y-1 overflow-y-auto px-3 py-2"
        >
          <MenuEntries
            modules={modules}
            seesPrices={seesPrices}
            pathname={pathname}
            onNavigate={close}
          />
        </nav>
        <div className="space-y-3 border-t border-sidebar-line p-4">
          <FeedbackButton className="w-full" />
          <p
            className="truncate px-1 text-sm font-medium text-slate-800"
            title={orgName}
          >
            {orgName}
          </p>
          <button
            type="button"
            onClick={onLogout}
            className="flex w-full items-center gap-3 rounded-md px-3 py-2 text-sm font-semibold text-brand-navy hover:bg-white"
          >
            <Icon name="logout" />
            Déconnexion
          </button>
        </div>
      </aside>
    </>
  );
}
