import { useEffect, useRef } from 'react';
import {
  Activity,
  Calculator,
  Ruler,
  ScanFace,
  SlidersHorizontal,
  X,
} from 'lucide-react';

interface HowItWorksDrawerProps {
  open: boolean;
  onClose: () => void;
}

const steps = [
  { icon: ScanFace, title: 'Detect the face', detail: 'MediaPipe locates visible faces on each selected frame.' },
  { icon: Ruler, title: 'Measure face width in pixels', detail: 'The selected bounding box provides an apparent face width.' },
  { icon: Calculator, title: 'Apply calibrated pinhole geometry', detail: 'Focal length and assumed face width produce an estimated distance.' },
  { icon: SlidersHorizontal, title: 'Correct for head orientation', detail: 'Validated pose can apply a limited cosine yaw correction.' },
  { icon: Activity, title: 'Filter unstable measurements', detail: 'Bounded filters reject outliers while following genuine movement.' },
  { icon: Ruler, title: 'Report distance, direction and uncertainty', detail: 'The interface shows estimates, measurement quality, and a likely range.' },
];

export function HowItWorksDrawer({ open, onClose }: HowItWorksDrawerProps) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
      if (event.key !== 'Tab') return;
      const focusable = drawerRef.current?.querySelectorAll<HTMLElement>(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
      );
      if (!focusable?.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      previous?.focus();
    };
  }, [onClose, open]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-[100]" role="presentation">
      <button
        type="button"
        className="absolute inset-0 h-full w-full bg-black/70 backdrop-blur-sm"
        aria-label="Close How it works drawer"
        onClick={onClose}
      />
      <aside
        ref={drawerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="how-it-works-title"
        className="absolute right-0 top-0 flex h-full w-full max-w-md flex-col border-l border-white/10 bg-[#080808] shadow-2xl animate-drawer-in"
      >
        <div className="flex items-start justify-between border-b border-white/10 px-6 py-5">
          <div>
            <p className="font-mono text-[9px] uppercase tracking-[0.25em] text-[#C5A059]">Local vision pipeline</p>
            <h2 id="how-it-works-title" className="mt-1 font-serif text-xl italic text-white">How it works</h2>
          </div>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            className="rounded p-2 text-white/55 transition-colors hover:bg-white/5 hover:text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#C5A059]"
            aria-label="Close How it works"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <ol className="flex-1 overflow-y-auto px-6 py-5">
          {steps.map((step, index) => {
            const Icon = step.icon;
            return (
              <li key={step.title} className="flex gap-4 border-b border-white/5 py-4 first:pt-0 last:border-0">
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded border border-[#C5A059]/30 bg-[#C5A059]/10 text-[#C5A059]">
                  <Icon className="h-4 w-4" />
                </div>
                <div>
                  <p className="font-mono text-[9px] text-white/35">0{index + 1}</p>
                  <h3 className="mt-0.5 text-sm font-medium text-white/90">{step.title}</h3>
                  <p className="mt-1 text-xs leading-relaxed text-white/45">{step.detail}</p>
                </div>
              </li>
            );
          })}
        </ol>

        <div className="border-t border-white/10 bg-[#050505] px-6 py-4 text-[10px] leading-relaxed text-white/45">
          Estimates depend on calibration, camera quality, face visibility, and head orientation. Calibration recommended before benchmarking.
        </div>
      </aside>
    </div>
  );
}
