/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"] ,
  theme: {
    extend: {
      colors: {
        council: {
          bg: "#1a1a1a",
          panel: "#2d2d2d",
          border: "rgba(255,255,255,0.08)",
          text: "#e0e0e0",
          muted: "#a0a0a0",
          blue: "#3b82f6",
          amber: "#f59e0b",
          green: "#22c55e",
          red: "#ef4444"
        }
      },
      fontFamily: {
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Monaco", "Consolas", "Liberation Mono", "Courier New", "monospace"],
        sans: ["Space Grotesk", "system-ui", "-apple-system", "Segoe UI", "Roboto", "Helvetica", "Arial", "sans-serif"]
      }
    }
  },
  plugins: []
};
