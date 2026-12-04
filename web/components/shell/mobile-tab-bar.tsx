import { HeartIcon, HistoryIcon, HomeIcon, LibraryIcon } from "@/components/ui/icons";

import { NavLink } from "./nav-link";

const TABS = [
  { href: "/", label: "Beranda", Icon: HomeIcon },
  { href: "/pustaka", label: "Pustaka", Icon: LibraryIcon },
  { href: "/favorit", label: "Favorit", Icon: HeartIcon },
  { href: "/riwayat", label: "Riwayat", Icon: HistoryIcon },
];

/** Navigasi bawah khusus layar kecil (jempol mudah menjangkau). */
export function MobileTabBar() {
  return (
    <nav
      aria-label="Navigasi utama"
      className="fixed inset-x-0 bottom-0 z-30 border-t border-border/70 bg-background/90 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl md:hidden"
    >
      <ul className="mx-auto grid max-w-md grid-cols-4">
        {TABS.map(({ href, label, Icon }) => (
          <li key={href}>
            <NavLink
              href={href}
              className="flex flex-col items-center gap-1 py-2.5 text-[11px] font-medium text-subtle transition"
              activeClassName="!text-foreground [&_svg]:text-accent-text"
            >
              <Icon size={21} />
              {label}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}
