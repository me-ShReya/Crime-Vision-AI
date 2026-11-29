/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#080d15",
          900: "#0d1521",
          800: "#131e2d",
          700: "#1b2a3d",
          600: "#24384f",
        },
        accent: {
          DEFAULT: "#3b82f6",
          soft: "#60a5fa",
        },
        warn: "#f59e0b",
        danger: "#ef4444",
        ok: "#22c55e",
      },
      fontFamily: {
        sans: ["Inter", "Segoe UI", "system-ui", "sans-serif"],
        mono: ["Cascadia Code", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};
