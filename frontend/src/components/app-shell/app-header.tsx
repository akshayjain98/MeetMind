"use client";

import { LogOutIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

import { Button } from "@/components/ui/button";
import { LiveIndicator } from "@/features/meeting/components/live-indicator";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/stores/auth-store-provider";

import { NAV_ITEMS } from "./nav-items";

export function AppHeader() {
  const profile = useAuthStore((s) => s.profile);
  const logout = useAuthStore((s) => s.logout);

  return (
    <header className="border-b">
      {/* Small screens: logo + sign-out on one row, full-width nav below. */}
      <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center gap-x-6 gap-y-1 px-4 py-2 sm:h-14 sm:flex-nowrap sm:py-0">
        <Link href="/" className="font-semibold tracking-tight">
          MeetMind
        </Link>
        <nav
          aria-label="Main"
          className="order-last -mx-2 flex w-full items-center gap-1 overflow-x-auto sm:order-none sm:mx-0 sm:w-auto"
        >
          {/* usePathname() is request-time data on dynamic routes; keep it behind Suspense so the
              rest of the shell still prerenders. The fallback is the same links without the
              active state. */}
          <Suspense fallback={<NavLinks pathname={null} />}>
            <ActiveNavLinks />
          </Suspense>
        </nav>
        <div className="ml-auto flex items-center gap-3">
          <LiveIndicator />
          <span className="text-muted-foreground hidden text-sm sm:inline">{profile?.full_name}</span>
          <Button variant="ghost" size="sm" onClick={() => void logout()}>
            <LogOutIcon aria-hidden />
            Sign out
          </Button>
        </div>
      </div>
    </header>
  );
}

function ActiveNavLinks() {
  return <NavLinks pathname={usePathname()} />;
}

export function NavLinks({ pathname }: { pathname: string | null }) {
  return NAV_ITEMS.map((item) => {
    const active = !!pathname && (pathname === item.href || pathname.startsWith(`${item.href}/`));
    return (
      <Link
        key={item.href}
        href={item.href}
        aria-current={active ? "page" : undefined}
        className={cn(
          "rounded-md px-3 py-1.5 text-sm whitespace-nowrap transition-colors",
          active ? "bg-accent text-accent-foreground font-medium" : "text-muted-foreground hover:text-foreground",
        )}
      >
        {item.label}
      </Link>
    );
  });
}
