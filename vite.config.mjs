import { defineConfig } from 'vite'

export default defineConfig({
  root: 'web',
  build: { outDir: '../openbench/static', emptyOutDir: true },
})
