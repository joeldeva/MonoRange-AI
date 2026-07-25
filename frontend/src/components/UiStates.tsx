import React from 'react';
import { CircleAlert, CircleCheck, CircleOff, Info, LoaderCircle } from 'lucide-react';

export type SystemTone = 'ready' | 'working' | 'warning' | 'offline';

const toneStyles: Record<SystemTone, string> = {
  ready: 'border-emerald-400/30 text-emerald-200 bg-emerald-400/5',
  working: 'border-sky-400/30 text-sky-200 bg-sky-400/5',
  warning: 'border-amber-300/30 text-amber-100 bg-amber-300/5',
  offline: 'border-white/15 text-white/55 bg-white/[0.03]',
};

export function StatusIndicator({ tone, label }: { tone: SystemTone; label: string }) {
  const Icon =
    tone === 'ready'
      ? CircleCheck
      : tone === 'working'
        ? LoaderCircle
        : tone === 'warning'
          ? CircleAlert
          : CircleOff;

  return (
    <div
      className={`flex min-h-8 items-center gap-2 rounded border px-2.5 py-1 font-mono text-[9px] uppercase tracking-wider ${toneStyles[tone]}`}
      role="status"
      aria-live="polite"
    >
      <Icon className={`h-3.5 w-3.5 shrink-0 ${tone === 'working' ? 'animate-spin' : ''}`} />
      <span className="whitespace-nowrap">{label}</span>
    </div>
  );
}

export function MetricTooltip({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <span className="group/tooltip relative inline-flex items-center gap-1">
      {children}
      <button
        type="button"
        aria-label={`About ${label}`}
        className="rounded-sm text-white/35 transition-colors hover:text-[#C5A059] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#C5A059]"
      >
        <Info className="h-3 w-3" />
      </button>
      <span
        role="tooltip"
        className="pointer-events-none absolute left-0 top-full z-50 mt-2 w-56 rounded border border-white/10 bg-[#0A0A0A] px-3 py-2 text-left font-sans text-[10px] normal-case leading-relaxed tracking-normal text-white/75 opacity-0 shadow-xl transition-opacity group-hover/tooltip:opacity-100 group-focus-within/tooltip:opacity-100"
      >
        {label}
      </span>
    </span>
  );
}

export function InlineState({
  tone = 'offline',
  title,
  detail,
}: {
  tone?: SystemTone;
  title: string;
  detail?: string;
}) {
  const Icon = tone === 'working' ? LoaderCircle : tone === 'warning' ? CircleAlert : CircleOff;
  return (
    <div className="flex min-h-24 items-center justify-center rounded border border-dashed border-white/15 bg-[#050505] px-5 py-6 text-center">
      <div className="flex max-w-sm flex-col items-center gap-2">
        <Icon className={`h-5 w-5 text-white/45 ${tone === 'working' ? 'animate-spin' : ''}`} />
        <p className="text-xs font-medium text-white/75">{title}</p>
        {detail ? <p className="text-[10px] leading-relaxed text-white/40">{detail}</p> : null}
      </div>
    </div>
  );
}
