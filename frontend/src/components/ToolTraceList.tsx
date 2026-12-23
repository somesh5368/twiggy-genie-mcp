import { useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Loader2,
  Wrench,
  XCircle,
} from "lucide-react";
import type { ToolTrace } from "../types";

interface ToolTraceListProps {
  traces: ToolTrace[];
}

export function ToolTraceList({ traces }: ToolTraceListProps) {
  const [expandedAll, setExpandedAll] = useState(false);
  const [openIds, setOpenIds] = useState<Record<string, boolean>>({});

  if (traces.length === 0) return null;

  const errorCount = traces.filter((t) => t.ok === false).length;

  const toggleOne = (id: string) => {
    setOpenIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  return (
    <div className="mt-2.5 rounded-xl border border-slate-200/80 bg-slate-50/90 overflow-hidden">
      <button
        type="button"
        onClick={() => setExpandedAll((v) => !v)}
        className="w-full flex items-center justify-between px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100/80 transition-colors"
      >
        <span className="flex items-center gap-1.5">
          {expandedAll ? (
            <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
          ) : (
            <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
          )}
          <Wrench className="w-3 h-3 text-twiggy-600" />
          <span>
            {traces.length} tool call{traces.length === 1 ? "" : "s"}
          </span>
          {errorCount > 0 && (
            <span className="ml-1 rounded-full bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700">
              {errorCount} blocked
            </span>
          )}
        </span>
        <span className="text-[11px] text-slate-400">
          {expandedAll ? "Hide trace" : "Inspect"}
        </span>
      </button>

      {expandedAll && (
        <div className="divide-y divide-slate-200/70 border-t border-slate-200/70">
          {traces.map((trace) => {
            const isOpen = !!openIds[trace.id];
            return (
              <div key={trace.id} className="bg-white/70">
                <button
                  type="button"
                  onClick={() => toggleOne(trace.id)}
                  className="w-full flex items-start gap-2 px-3 py-2 text-left hover:bg-slate-50 transition-colors"
                >
                  <span className="mt-0.5 shrink-0">
                    {trace.ok === undefined ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin text-amber-500" />
                    ) : trace.ok ? (
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                    ) : (
                      <XCircle className="w-3.5 h-3.5 text-rose-600" />
                    )}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <code className="text-[11px] font-semibold text-slate-800 bg-slate-100 px-1.5 py-0.5 rounded">
                        {trace.name}
                      </code>
                      {trace.ok !== undefined && (
                        <span
                          className={`text-[10px] font-semibold uppercase tracking-wide px-1.5 py-0.5 rounded-full ${
                            trace.ok
                              ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                              : "bg-rose-50 text-rose-700 border border-rose-200"
                          }`}
                        >
                          {trace.ok ? "ok" : "blocked"}
                        </span>
                      )}
                    </div>
                    {trace.summary && (
                      <p className="mt-0.5 text-[11px] text-slate-600 leading-snug">
                        {trace.summary}
                      </p>
                    )}
                  </div>
                  <span className="text-[10px] text-slate-400 shrink-0 mt-0.5">
                    {isOpen ? "less" : "args"}
                  </span>
                </button>
                {isOpen && (
                  <pre className="mx-3 mb-2.5 rounded-lg bg-slate-900 p-2.5 text-[11px] text-amber-100 overflow-x-auto leading-relaxed">
                    {JSON.stringify(trace.args, null, 2)}
                  </pre>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
