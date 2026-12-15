import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        display: ["Orbitron", "sans-serif"],
        body: ["Inter", "system-ui", "sans-serif"],
      },
      colors: {
        panel: {
          bg: "#0a0e1a",
          border: "#1e293b",
          accent: "#00e5ff",
          warn: "#ffb020",
          danger: "#ff3d3d",
          ok: "#00ff9d",
        },
      },
      boxShadow: {
        "neon-cyan": "0 0 20px rgba(0, 229, 255, 0.4)",
        "neon-red": "0 0 30px rgba(255, 61, 61, 0.6)",
        "neon-green": "0 0 20px rgba(0, 255, 157, 0.4)",
      },
      keyframes: {
        "pulse-red": {
          "0%, 100%": { boxShadow: "0 0 20px rgba(255, 61, 61, 0.5)" },
          "50%": { boxShadow: "0 0 50px rgba(255, 61, 61, 0.9)" },
        },
        narrativeFadeIn: {
          "0%": { opacity: "0" },
          "100%": { opacity: "1" },
        },
      },
      animation: {
        "pulse-red": "pulse-red 1.2s ease-in-out infinite",
        narrativeFadeIn: "narrativeFadeIn 300ms ease-out",
      },
    },
  },
  plugins: [],
};

export default config;
