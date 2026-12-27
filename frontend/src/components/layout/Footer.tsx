import { APP_NAME, APP_TAGLINE } from "@/lib/config";

export function Footer() {
  return (
    <footer className="mt-auto border-t border-navy-800 bg-navy-950/80">
      <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-2 px-4 py-6 text-center text-xs text-slate-400 sm:flex-row sm:px-6 sm:text-left lg:px-8">
        <p className="font-semibold tracking-wide text-slate-300">{APP_NAME}</p>
        <p>{APP_TAGLINE}</p>
      </div>
    </footer>
  );
}
