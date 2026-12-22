import { AlertCircle, CheckCircle2, Loader2 } from 'lucide-react'
import type { ToolTraceItem } from '../types/api'

export function ToolTrace({ traces }: { traces: ToolTraceItem[] }) {
  if (!traces.length) return null

  return (
    <div className="flex flex-wrap gap-1.5 mb-2">
      {traces.map((t, idx) => (
        <span
          key={`${t.tool}-${idx}`}
          title={t.summary}
          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium border ${
            t.status === 'running'
              ? 'bg-orange-50 border-orange-200 text-orange-800'
              : t.status === 'succeeded'
                ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                : 'bg-red-50 border-red-200 text-red-700'
          }`}
        >
          {t.status === 'running' && <Loader2 className="w-3 h-3 animate-spin" />}
          {t.status === 'succeeded' && <CheckCircle2 className="w-3 h-3" />}
          {t.status === 'failed' && <AlertCircle className="w-3 h-3" />}
          <span>{t.summary || t.label}</span>
        </span>
      ))}
    </div>
  )
}
