import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Camera, Trash2, X } from 'lucide-react';
import { api } from '../utils/api';
import { Button } from './ui';
import { formatMinor } from '../utils/money';

/**
 * The receipts kept beside one record.
 *
 * The bucket has no public access, so nothing here is a plain `<img src>`:
 * every image is fetched with the session's token and handed to the browser
 * as an object URL. That is the price of a receipt being unreachable by
 * anyone who is not signed in as its owner, and it is worth paying for a
 * photograph of somebody's spending.
 *
 * The camera is only offered when the server says a store is configured. An
 * upload button that always fails is worse than no upload button.
 */
export default function ReceiptsDialog({ transaction, currency, onClose, onChanged }) {
  const [rows, setRows] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [available, setAvailable] = useState(null);
  const [viewing, setViewing] = useState(null);
  const fileRef = useRef(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [list, avail] = await Promise.all([
        api.getAttachments(transaction.id),
        api.attachmentsAvailable(),
      ]);
      setRows(list);
      setAvailable(avail.available);
    } catch (err) {
      setError(err.message || 'The receipts would not load.');
      setRows([]);
    }
  }, [transaction.id]);

  useEffect(() => { load(); }, [load]);

  const add = async (file) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      await api.uploadAttachment(file, { transactionId: transaction.id });
      await load();
      onChanged?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  const remove = async (id) => {
    setBusy(true);
    try {
      await api.deleteAttachment(id);
      await load();
      onChanged?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[60] flex items-end sm:items-center justify-center p-0 sm:p-4 bg-black/70 backdrop-blur-md"
         onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Receipts"
        data-testid="receipts-dialog"
        className="w-full max-w-md max-h-[88dvh] overflow-y-auto pb-safe rounded-t-2xl sm:rounded-card
          bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line-strong
          shadow-lift animate-rise-in"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 px-5 py-3.5 border-b border-white/[0.04]">
          <div className="min-w-0">
            <h2 className="text-[11px] font-mono uppercase tracking-[0.14em] text-ink-muted">
              Receipts
            </h2>
            <p className="truncate text-xs text-ink-faint">
              {transaction.note || transaction.category_name || 'This record'}
              {' · '}
              {formatMinor(transaction.amount_minor, currency)}
            </p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close receipts"
                  className="text-ink-faint hover:text-ink transition-colors">
            <X size={14} />
          </button>
        </div>

        <div className="p-4 space-y-3">
          {error && (
            <div role="alert" className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30
              px-3 py-2 text-[11px] text-signal-late">{error}</div>
          )}

          {rows === null ? (
            <div className="py-8 text-center font-mono text-xs text-ink-faint">LOOKING...</div>
          ) : rows.length === 0 ? (
            <p className="py-4 text-center text-xs text-ink-faint">
              No receipt kept for this one yet.
            </p>
          ) : (
            <div className="grid grid-cols-3 gap-2" data-testid="receipt-grid">
              {rows.map((a) => (
                <Thumb key={a.id} attachment={a}
                       onOpen={() => setViewing(a)}
                       onRemove={() => remove(a.id)} busy={busy} />
              ))}
            </div>
          )}

          {available === false ? (
            <p className="text-[10px] text-ink-faint border-t border-white/[0.04] pt-3">
              Keeping files is not set up on this server, so there is nowhere
              to put a photo yet.
            </p>
          ) : (
            <>
              <input
                ref={fileRef}
                type="file"
                // `capture` makes a phone open the camera rather than the
                // photo library, which is what you want standing at a till.
                accept="image/*,application/pdf"
                capture="environment"
                aria-label="Receipt photo"
                onChange={(e) => add(e.target.files?.[0])}
                className="hidden"
              />
              <Button tone="primary" size="md" disabled={busy}
                      data-testid="add-receipt"
                      onClick={() => fileRef.current?.click()}>
                <Camera size={14} /> {busy ? 'Keeping it...' : 'Add a receipt'}
              </Button>
            </>
          )}
        </div>
      </div>

      {viewing && (
        <FullView attachment={viewing} onClose={() => setViewing(null)} />
      )}
    </div>
  );
}

/**
 * One receipt, fetched with the session's token.
 *
 * The object URL is revoked on unmount. Without that, every receipt looked at
 * stays in memory until the tab is closed.
 */
function useBlobUrl(id) {
  const [url, setUrl] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    let made = null;
    api.fetchAttachmentBlob(id)
      .then((u) => {
        if (!live) { URL.revokeObjectURL(u); return; }
        made = u;
        setUrl(u);
      })
      .catch(() => { if (live) setFailed(true); });
    return () => {
      live = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [id]);

  return { url, failed };
}

function Thumb({ attachment, onOpen, onRemove, busy }) {
  const { url, failed } = useBlobUrl(attachment.id);
  const isPdf = attachment.content_type === 'application/pdf';

  return (
    <div className="relative group" data-testid={`receipt-${attachment.id}`}>
      <button type="button" onClick={onOpen} disabled={!url && !isPdf}
              aria-label={`Open receipt ${attachment.id}`}
              className="block w-full aspect-square overflow-hidden rounded-tile
                bg-bat-surface ring-1 ring-bat-line hover:ring-bat-line-strong
                transition-all">
        {isPdf ? (
          <span className="flex h-full items-center justify-center font-mono
            text-[10px] uppercase tracking-widest text-ink-muted">PDF</span>
        ) : failed ? (
          <span className="flex h-full items-center justify-center text-[10px]
            text-signal-late">gone</span>
        ) : url ? (
          <img src={url} alt="Receipt" className="h-full w-full object-cover" />
        ) : (
          <span className="flex h-full items-center justify-center font-mono
            text-[9px] text-ink-faint">...</span>
        )}
      </button>
      <button type="button" onClick={onRemove} disabled={busy}
              aria-label={`Remove receipt ${attachment.id}`}
              className="absolute top-1 right-1 rounded-chip bg-black/70 p-1
                text-ink-faint can-hover:opacity-0 can-hover:group-hover:opacity-100 focus:opacity-100
                hover:text-signal-late transition-all">
        <Trash2 size={11} />
      </button>
    </div>
  );
}

function FullView({ attachment, onClose }) {
  const { url } = useBlobUrl(attachment.id);
  return (
    <div className="fixed inset-0 z-[70] flex items-end sm:items-center justify-center p-0 sm:p-4 bg-black/90"
         onClick={onClose} data-testid="receipt-full">
      {url && (attachment.content_type === 'application/pdf' ? (
        <iframe src={url} title="Receipt" className="h-full w-full rounded-card bg-white" />
      ) : (
        <img src={url} alt="Receipt" className="max-h-full max-w-full rounded-card" />
      ))}
    </div>
  );
}
