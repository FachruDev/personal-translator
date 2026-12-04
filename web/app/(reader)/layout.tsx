import { MobileTabBar } from "@/components/shell/mobile-tab-bar";
import { SiteFooter } from "@/components/shell/site-footer";
import { SiteHeader } from "@/components/shell/site-header";

export default function ReaderAreaLayout({ children }: LayoutProps<"/">) {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto w-full max-w-6xl flex-1 space-y-12 px-4 py-6 sm:px-6 sm:py-8">{children}</main>
      <SiteFooter />
      <MobileTabBar />
    </>
  );
}
