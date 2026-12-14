import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        zendora: {
          navy: "#0B1733",
          teal: "#14B8A6",
          "teal-dark": "#0D9488",
          surface: "#F3F6FA",
          border: "#D8DEE8",
          muted: "#64748B",
        },
      },
    },
  },
  plugins: [],
};

export default config;
