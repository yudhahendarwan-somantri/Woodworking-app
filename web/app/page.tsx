"use client";
import { useEffect, useState } from "react";
import Materials from "@/components/Materials";
import Projects from "@/components/Projects";
import Workspace from "@/components/Workspace";

/** Rute memakai hash karena hasil build statis dan id proyek baru diketahui saat aplikasi berjalan. */
export default function Page() {
  const [hash, setHash] = useState<string | null>(null);
  useEffect(() => {
    const read = () => setHash(location.hash.slice(1) || "/");
    read();
    addEventListener("hashchange", read);
    return () => removeEventListener("hashchange", read);
  }, []);
  if (hash === null) return null;
  const project = hash.match(/^\/proyek\/([\w-]+)$/)?.[1];
  const nav = (href: string, label: string, on: boolean) => (
    <a href={`#${href}`} aria-current={on ? "page" : undefined}
      className={`border-b-2 px-1 py-3 ${on ? "border-ink font-semibold" : "border-transparent text-mute hover:text-ink"}`}>
      {label}
    </a>
  );
  return (
    <>
      <header className="flex items-center gap-6 border-b border-line bg-white px-4 lg:px-6">
        <span className="mr-2 font-semibold tracking-tight max-sm:hidden">Woodcraft Studio</span>
        {nav("/", "Proyek", hash === "/" || !!project)}
        {nav("/material", "Material dan harga", hash === "/material")}
      </header>
      {project ? <Workspace key={project} id={project} /> : hash === "/material" ? <Materials /> : <Projects />}
    </>
  );
}
