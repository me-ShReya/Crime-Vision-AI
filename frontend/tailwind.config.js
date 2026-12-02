/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#090D16",
          900: "#0F172A",
          800: "#1E293B",
          700: "#243247",
          600: "#334155",
        },
        accent: {
          DEFAULT: "#06B6D4",
          soft: "#22D3EE",
        },
        warn: "#F59E0B",
        danger: "#EF4444",
        ok: "#10B981",
      },
      fontFamily: {
        sans: ["Inter", "Segoe UI", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "Fira Code", "Cascadia Code", "Consolas", "monospace"],
      },
      boxShadow: {
        "cyan-glow": "0 0 28px rgba(6, 182, 212, 0.16)",
        "emerald-glow": "0 0 28px rgba(16, 185, 129, 0.16)",
        "crimson-glow": "0 0 28px rgba(239, 68, 68, 0.22)",
      },
    },
  },
  plugins: [],
};
