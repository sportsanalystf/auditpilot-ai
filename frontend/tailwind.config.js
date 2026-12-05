/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ["Inter", "system-ui", "-apple-system", "Segoe UI", "sans-serif"], mono: ["JetBrains Mono", "ui-monospace", "Menlo", "monospace"] },
      colors: {
        ink: { DEFAULT: "#0F1B33", 2: "#33415C", 3: "#5B6782" },
        line: "#E3E7EE", canvas: "#F6F7F9",
        brand: { DEFAULT: "#1D4ED8", 50: "#EEF3FF", 100: "#DCE6FE", 600: "#1D4ED8", 700: "#1E40AF", 900: "#172554" },
        ok: { DEFAULT: "#15803D", bg: "#ECFDF3" }, warn: { DEFAULT: "#B45309", bg: "#FFF7E6" }, bad: { DEFAULT: "#B91C1C", bg: "#FEF2F2" },
        ai: { DEFAULT: "#6D28D9", bg: "#F5F3FF" },
      },
      boxShadow: { card: "0 1px 2px rgba(15,27,51,.05), 0 0 0 1px rgba(15,27,51,.06)" },
    },
  },
  plugins: [],
};
