import { createRoot } from 'react-dom/client'
import RedmineBoard from '../ui/src/App'
import './shim/preview.css'

createRoot(document.getElementById('root')!).render(<RedmineBoard />)
