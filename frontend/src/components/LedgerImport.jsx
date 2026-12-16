import React, { useRef, useState } from 'react';
import { Download, Upload, X } from 'lucide-react';
import { api } from '../utils/api';
import { Button } from './ui';

/**
 * Bringing a Money Manager export in, and getting the ledger back out.
 *
 * The preview is not a nicety. An importer that writes first and reports
 * afterwards gives nobody the chance to say no, and the thing it is writing
 * into is somebody's financial record — the one place in this app where
 * "undo it afterwards" is the worst available plan.
 *
 * Running it twice is safe: every imported row carries a key, so a second
 * run reports what it skipped rather than doubling the ledger.
 */

export default function LedgerImport({ onImported, onClose }) {
  const [file, setFile] = useState(null);
  const [plan, setPlan] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const inputRef = useRef(null);

  const choose = async (chosen) => {
    setFile(chosen);
    setPlan(null);
    setResult(null);
    setError(null);
    if (!chosen) return;
    setBusy(true);
    try {
      setPlan(await api.previewImport(chosen));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const commit = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await api.runImport(file);
      setResult(out);
      onImported?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 bg-black/70 backdrop-blur-md"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Import and export"
        data-testid="ledger-import"
        className="w-full max-w-lg max-h-[88dvh] overflow-y-auto pb-safe rounded-t-2xl sm:rounded-card
          bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line-strong
          shadow-lift animate-rise-in"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 px-5 py-3.5 border-b border-white/[0.04]">
          <h2 className="text-[11px] font-mono uppercase tracking-[0.14em] text-ink-muted">
            Import & export
          </h2>
          <button type="button" onClick={onClose} aria-label="Close import"
                  className="text-ink-faint hover:text-ink transition-colors">
            <X size={14} />
          </button>
        </div>

        <div className="p-4 space-y-4">
          <p className="text-xs text-ink-muted">
            The Excel file from Money Manager — <em>Summary</em> → <em>Export data
            to Excel</em>. Nothing is written until you say so, and importing the
            same file twice adds nothing.
          </p>

          <input
            ref={inputRef}
            type="file"
            accept=".xlsx"
            aria-label="Money Manager export"
            onChange={(e) => choose(e.target.files?.[0] || null)}
            className="block w-full text-xs text-ink-muted file:mr-3 file:rounded-chip
              file:border-0 file:bg-bat-raised file:px-3 file:py-2 file:text-[11px]
              file:font-mono file:uppercase file:tracking-widest file:text-ink"
          />

          {busy && !result && (
            <div className="py-6 text-center font-mono text-xs text-ink-faint">READING...</div>
          )}

          {error && (
            <div role="alert" className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30
              px-3 py-2 text-[11px] text-signal-late">{error}</div>
          )}

          {plan && !result && (
            <div data-testid="import-plan" className="space-y-3">
              <div className="grid grid-cols-2 gap-2 text-xs">
                <Fact label="Rows in the file" value={plan.rows} />
                <Fact label="New to import" value={plan.to_import} />
                <Fact label="Income" value={plan.income} />
                <Fact label="Expenses" value={plan.expense} />
                <Fact label="Transfers" value={plan.transfers} />
                <Fact label="Already here" value={plan.already_imported} />
              </div>

              {plan.first_date && (
                <p className="text-[11px] text-ink-faint">
                  Covering {plan.first_date} to {plan.last_date}.
                </p>
              )}

              {plan.accounts_to_create?.length > 0 && (
                <p className="text-[11px] text-ink-muted">
                  Accounts it will create: {plan.accounts_to_create.join(', ')}.
                  {' '}Their opening balances start at zero, so set those afterwards
                  if you had money before this file begins.
                </p>
              )}
              {plan.categories_to_create?.length > 0 && (
                <p className="text-[11px] text-ink-muted">
                  {plan.categories_to_create.length} categories and{' '}
                  {plan.subcategories} subcategories will be created.
                </p>
              )}

              {plan.problem_count > 0 && (
                <div className="rounded-chip bg-signal-warn/10 ring-1 ring-signal-warn/30 px-3 py-2">
                  <p className="text-[11px] text-signal-warn mb-1">
                    {plan.problem_count} row{plan.problem_count === 1 ? '' : 's'} cannot
                    be read and will be skipped:
                  </p>
                  <ul className="text-[10px] text-ink-faint space-y-0.5">
                    {plan.problems.slice(0, 5).map((p) => <li key={p}>{p}</li>)}
                  </ul>
                </div>
              )}

              <Button tone="primary" size="md" onClick={commit}
                      disabled={busy || plan.to_import === 0}>
                <Upload size={14} />
                {plan.to_import === 0 ? 'Nothing new to import' : `Import ${plan.to_import}`}
              </Button>
            </div>
          )}

          {result && (
            <div data-testid="import-result" className="space-y-2">
              <p className="text-sm text-ink">
                Imported {result.created}.
                {result.skipped_existing > 0 &&
                  ` ${result.skipped_existing} were already here.`}
                {result.failed > 0 && ` ${result.failed} could not be read.`}
              </p>
              {result.accounts_created > 0 && (
                <p className="text-[11px] text-ink-faint">
                  Created {result.accounts_created} accounts and{' '}
                  {result.categories_created} categories.
                </p>
              )}
            </div>
          )}

          <div className="pt-3 border-t border-white/[0.04]">
            <a
              href={api.exportLedgerUrl()}
              className="inline-flex items-center gap-1.5 text-[11px] font-mono uppercase
                tracking-widest text-ink-muted hover:text-ink transition-colors"
            >
              <Download size={13} /> Export everything as CSV
            </a>
            <p className="mt-1 text-[10px] text-ink-faint">
              It is your ledger. Leaving with it should never be difficult.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

function Fact({ label, value }) {
  return (
    <div className="rounded-chip bg-bat-surface ring-1 ring-bat-line px-3 py-2">
      <div className="text-[9px] font-mono uppercase tracking-widest text-ink-faint">{label}</div>
      <div className="font-mono text-sm tabular-nums text-ink">{value}</div>
    </div>
  );
}
