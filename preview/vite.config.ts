import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const uiNodeModules = path.resolve(here, '../ui/node_modules')

// Standalone build of the real ui/src tree. The two Kiro Crew SDK imports are
// replaced by preview/shim; React and React Query come from ui/node_modules so
// preview/ itself needs no npm install. @vitejs/plugin-react is only needed
// for hot reloading, not for this production build.
export default {
  root: here,
  base: './',
  esbuild: { jsx: 'automatic' },
  resolve: {
    alias: [
      { find: /^@kirocrew\/app-sdk\/ui$/, replacement: path.join(here, 'shim/ui.tsx') },
      { find: /^@kirocrew\/app-sdk$/, replacement: path.join(here, 'shim/sdk.tsx') },
      { find: /^react\/jsx-runtime$/, replacement: path.join(uiNodeModules, 'react/jsx-runtime') },
      { find: /^react$/, replacement: path.join(uiNodeModules, 'react') },
      { find: /^react-dom\/client$/, replacement: path.join(uiNodeModules, 'react-dom/client') },
      { find: /^react-dom$/, replacement: path.join(uiNodeModules, 'react-dom') },
      { find: /^@tanstack\/react-query$/, replacement: path.join(uiNodeModules, '@tanstack/react-query') },
    ],
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    rollupOptions: { input: path.join(here, 'index.html') },
  },
}
