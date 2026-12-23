"use client";
import { useEffect, useState } from "react";
import { api, type Execution } from "@/lib/api";
import { useAction } from "./ui";

/** Memuat keadaan pelaksanaan satu versi, dan memuat ulang setelah setiap perubahan. */
export function useExecution(version: string) {
  const [data, setData] = useState<Execution>();
  const { busy, error, run } = useAction();
  const load = async () => setData(await api.execution(version));
  useEffect(() => { run(load); }, [version]);
  return { data, busy, error, change: (fn: () => Promise<unknown>) => run(async () => { await fn(); await load(); }) };
}
