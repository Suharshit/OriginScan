import type { NextConfig } from "next";

const config: NextConfig = {
  // research page reads data/pilot_table.csv at request time
  outputFileTracingIncludes: { "/*": ["./data/**"] },
};

export default config;
