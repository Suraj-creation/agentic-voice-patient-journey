/** @type {import('tailwindcss').Config} */
// Colours reference the CSS variables in src/index.css so Tailwind and Astryx share one palette.
const v = (name) => `var(--${name})`;

export default {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        border: "hsl(var(--border) / <alpha-value>)",
        input: "hsl(var(--input) / <alpha-value>)",
        ring: "hsl(var(--ring) / <alpha-value>)",
        background: "hsl(var(--background) / <alpha-value>)",
        foreground: "hsl(var(--foreground) / <alpha-value>)",
        primary: {
          DEFAULT: "hsl(var(--primary) / <alpha-value>)",
          foreground: "hsl(var(--primary-foreground) / <alpha-value>)",
        },
        secondary: {
          DEFAULT: "hsl(var(--secondary) / <alpha-value>)",
          foreground: "hsl(var(--secondary-foreground) / <alpha-value>)",
        },
        destructive: {
          DEFAULT: "hsl(var(--destructive) / <alpha-value>)",
          foreground: "hsl(var(--destructive-foreground) / <alpha-value>)",
        },
        muted: {
          DEFAULT: "hsl(var(--muted) / <alpha-value>)",
          foreground: "hsl(var(--muted-foreground) / <alpha-value>)",
        },
        accent: {
          DEFAULT: "hsl(var(--accent) / <alpha-value>)",
          foreground: "hsl(var(--accent-foreground) / <alpha-value>)",
        },
        card: {
          DEFAULT: "hsl(var(--card) / <alpha-value>)",
          foreground: "hsl(var(--card-foreground) / <alpha-value>)",
        },
        brand: Object.fromEntries(
          [50, 100, 200, 300, 400, 500, 600, 700, 800, 900].map((n) => [n, v(`brand-${n}`)])
        ),
        warm: Object.fromEntries(
          [50, 100, 200, 400, 500, 700].map((n) => [n, v(`warm-${n}`)])
        ),
        ink: { DEFAULT: v("ink"), 2: v("ink-2"), 3: v("ink-3") },
        canvas: v("canvas"),
        surface: { DEFAULT: v("surface"), 2: v("surface-2") },
        line: { DEFAULT: v("line"), strong: v("line-strong") },
        success: { DEFAULT: v("success"), soft: v("success-soft"), line: v("success-line"), ink: v("success-ink") },
        warning: { DEFAULT: v("warning"), soft: v("warning-soft"), line: v("warning-line"), ink: v("warning-ink") },
        danger: { DEFAULT: v("danger"), soft: v("danger-soft"), line: v("danger-line"), ink: v("danger-ink") },
        info: { DEFAULT: v("info"), soft: v("info-soft"), line: v("info-line"), ink: v("info-ink") },
        // Legacy utilities (text-slate-900, bg-slate-50, ...) follow the same neutrals.
        slate: {
          50: "#f8fafa",
          100: "#eef3f3",
          200: "#dfe7e7",
          300: "#c5d2d2",
          400: "#8fa3a3",
          500: "#566a6b",
          600: "#3d4f50",
          700: "#2d3d3e",
          800: "#1d2b2c",
          900: "#10201f",
        },
      },
      borderColor: { DEFAULT: "var(--line)" },
      borderRadius: {
        lg: "var(--radius)",
        md: "var(--radius-control)",
        sm: "calc(var(--radius-control) - 2px)",
        xl: "var(--radius-card)",
        "2xl": "var(--radius-hero)",
      },
      boxShadow: {
        e1: "var(--elev-1)",
        e2: "var(--elev-2)",
        e3: "var(--elev-3)",
      },
      fontSize: {
        // Type scale: display / title / heading / body / caption
        display: ["2.5rem", { lineHeight: "1.08", letterSpacing: "-0.02em", fontWeight: "700" }],
        title: ["1.5rem", { lineHeight: "1.25", letterSpacing: "-0.01em", fontWeight: "650" }],
        heading: ["1.0625rem", { lineHeight: "1.4", fontWeight: "600" }],
        body: ["0.9375rem", { lineHeight: "1.55" }],
        caption: ["0.8125rem", { lineHeight: "1.4" }],
        stat: ["1.75rem", { lineHeight: "1.1", letterSpacing: "-0.01em", fontWeight: "600" }],
      },
    },
  },
  plugins: [],
};
