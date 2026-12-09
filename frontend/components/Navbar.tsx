import Link from "next/link";

export default function NavigationBar() {
  return (
    <header className="border-b border-foreground/10 bg-background">
      <nav
        aria-label="Main navigation"
        className="mx-auto flex min-h-16 w-full max-w-6xl items-center px-4 py-3 sm:px-6 lg:px-8"
      >
        <Link
          href="/agent"
          className="inline-flex min-h-11 shrink-0 items-center rounded-md text-lg font-semibold tracking-tight text-foreground transition-colors hover:text-foreground/70 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-foreground sm:text-xl"
        >
          Filing agent
        </Link>
      </nav>
    </header>
  );
}
