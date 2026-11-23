import Link from "next/link";

import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

const STEPS = [
  { href: "/profile", title: "1. Profile", text: "Your experience, skills and communication style." },
  { href: "/project", title: "2. Project", text: "The project you'll be interviewed about, plus its docs." },
  { href: "/meeting", title: "3. Live meeting", text: "Capture audio and get grounded answer suggestions." },
] as const;

export default function HomePage() {
  return (
    <div className="grid gap-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Get ready for your interview</h1>
        <p className="text-muted-foreground mt-1">
          Set up your profile and project once, then start a live meeting.
        </p>
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {STEPS.map((step) => (
          <Link key={step.href} href={step.href} className="rounded-xl focus-visible:outline-2">
            <Card className="hover:border-foreground/30 h-full transition-colors">
              <CardHeader>
                <CardTitle>{step.title}</CardTitle>
                <CardDescription>{step.text}</CardDescription>
              </CardHeader>
            </Card>
          </Link>
        ))}
      </div>
    </div>
  );
}
