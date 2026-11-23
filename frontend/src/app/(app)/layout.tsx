import { AppHeader } from "@/components/app-shell/app-header";
import { AuthGate } from "@/features/auth/components/auth-gate";
import { LiveMeetingProvider } from "@/features/meeting/store";

export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <AuthGate>
      {/* Above the routes: a live meeting survives navigation between screens. */}
      <LiveMeetingProvider>
        <AppHeader />
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8">{children}</main>
      </LiveMeetingProvider>
    </AuthGate>
  );
}
