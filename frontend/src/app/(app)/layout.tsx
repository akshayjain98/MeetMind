import { AppHeader } from "@/components/app-shell/app-header";
import { AuthGate } from "@/features/auth/components/auth-gate";

export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <AuthGate>
      <AppHeader />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8">{children}</main>
    </AuthGate>
  );
}
