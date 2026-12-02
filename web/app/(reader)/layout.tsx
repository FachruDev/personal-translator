import { AppHeader } from "@/components/shell/app-header";

export default function ReaderAreaLayout({ children }: LayoutProps<"/">) {
  return (
    <>
      <AppHeader />
      <main className="mx-auto w-full max-w-5xl flex-1 space-y-8 px-4 py-6">{children}</main>
    </>
  );
}
