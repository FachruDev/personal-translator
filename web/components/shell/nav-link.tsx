"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

/** Link navigasi yang tahu dirinya aktif (aria-current) — dipakai header, tab bar, dan sidebar kelola. */
export function isActivePath(pathname: string, href: string, exact = false): boolean {
  if (exact || href === "/" || href === "/admin") return pathname === href;
  return pathname === href || pathname.startsWith(`${href}/`);
}

type Props = {
  href: string;
  exact?: boolean;
  className: string;
  activeClassName: string;
  children: React.ReactNode;
  onClick?: () => void;
};

function ActiveLink({ href, exact, className, activeClassName, children, onClick }: Props) {
  const active = isActivePath(usePathname(), href, exact);
  return (
    <Link href={href} onClick={onClick} aria-current={active ? "page" : undefined} className={`${className} ${active ? activeClassName : ""}`}>
      {children}
    </Link>
  );
}

/**
 * Status aktif bergantung URL (data saat request), jadi dibungkus Suspense: kerangka halaman tetap bisa
 * di-prerender dengan link biasa, lalu penanda aktif menyusul.
 */
export function NavLink(props: Props) {
  return (
    <Suspense
      fallback={
        <Link href={props.href} onClick={props.onClick} className={props.className}>
          {props.children}
        </Link>
      }
    >
      <ActiveLink {...props} />
    </Suspense>
  );
}
