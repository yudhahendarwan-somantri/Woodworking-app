import type { NextConfig } from "next";

const dev = process.env.NODE_ENV === "development";

const config: NextConfig = {
  // Hasil build adalah berkas statis yang disajikan FastAPI, jadi laptop tidak perlu menjalankan Node.
  ...(dev ? { rewrites: async () => [{ source: "/api/:path*", destination: "http://127.0.0.1:8321/api/:path*" }] }
          : { output: "export" as const }),
};
export default config;
