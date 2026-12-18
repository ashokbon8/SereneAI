import { Sparkles } from 'lucide-react'
import { cn } from '@/lib/utils'

function App() {
  return (
    <main
      className={cn(
        'flex min-h-screen flex-col items-center justify-center bg-background p-6 text-foreground',
      )}
    >
      <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-4 py-3 text-card-foreground shadow-sm">
        <Sparkles className="h-5 w-5 text-primary" />
        <h1 className="text-lg font-semibold tracking-tight">SereneAI</h1>
      </div>
    </main>
  )
}

export default App
