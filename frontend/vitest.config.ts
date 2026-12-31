import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// ponytail: 2026-12 — small, focused unit config (jsdom + React). Tests live
// next to the code as *.test.ts(x). No global setup yet: each test imports
// what it needs, so a broken test cannot poison others.
export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
    globals: false,
    css: false,
  },
})
