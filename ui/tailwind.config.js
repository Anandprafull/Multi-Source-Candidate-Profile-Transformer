/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./app/**/*.{js,jsx,ts,tsx}",
    "./components/**/*.{js,jsx,ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#070a13",
          900: "#0b0f1a",
          850: "#0f1524",
          800: "#141b2d",
          700: "#1d2740",
          600: "#2a3656",
        },
        brand: {
          400: "#7c93ff",
          500: "#5b73f0",
          600: "#4658d6",
        },
        accent: {
          400: "#34d3b5",
          500: "#16b89a",
        },
      },
      fontFamily: {
        sans: ["ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "Roboto", "Helvetica", "Arial", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
      boxShadow: {
        card: "0 1px 0 0 rgba(255,255,255,0.04) inset, 0 12px 40px -12px rgba(0,0,0,0.6)",
        glow: "0 0 0 1px rgba(124,147,255,0.25), 0 8px 30px -8px rgba(91,115,240,0.45)",
      },
    },
  },
  plugins: [],
};
