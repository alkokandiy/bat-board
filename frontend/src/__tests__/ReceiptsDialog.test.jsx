import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import ReceiptsDialog from '../components/ReceiptsDialog';
import { api } from '../utils/api';

vi.mock('../utils/api', () => ({
  api: {
    getAttachments: vi.fn(),
    attachmentsAvailable: vi.fn(),
    uploadAttachment: vi.fn(),
    deleteAttachment: vi.fn(),
    fetchAttachmentBlob: vi.fn(),
  },
}));

const TXN = {
  id: 7, note: 'Orbit', amount_minor: 4700000, category_name: 'Food',
};

const att = (over = {}) => ({
  id: 1, content_type: 'image/jpeg', size_bytes: 1234, original_name: 'a.jpg',
  caption: null, transaction_id: 7, created_at: '2026-12-04T10:00:00Z',
  url: '/api/attachments/1/file', ...over,
});

let revoked;

beforeEach(() => {
  vi.clearAllMocks();
  revoked = [];
  // jsdom has neither; the component's whole memory story rests on them.
  global.URL.createObjectURL = vi.fn(() => 'blob:fake-1');
  global.URL.revokeObjectURL = vi.fn((u) => revoked.push(u));
  api.getAttachments.mockResolvedValue([]);
  api.attachmentsAvailable.mockResolvedValue({ available: true });
  api.uploadAttachment.mockResolvedValue(att());
  api.deleteAttachment.mockResolvedValue({});
  api.fetchAttachmentBlob.mockResolvedValue('blob:fake-1');
});

afterEach(() => { vi.restoreAllMocks(); });

const open = (props = {}) => {
  const onChanged = vi.fn();
  render(<ReceiptsDialog transaction={TXN} currency="UZS"
                         onChanged={onChanged} onClose={vi.fn()} {...props} />);
  return { onChanged };
};

describe('when there is nothing kept yet', () => {
  it('says so and offers the camera', async () => {
    open();
    expect(await screen.findByText(/No receipt kept for this one yet/i)).toBeTruthy();
    expect(screen.getByTestId('add-receipt')).toBeTruthy();
  });

  it('names the record it belongs to', async () => {
    open();
    expect(await screen.findByText(/Orbit/)).toBeTruthy();
    expect(screen.getByText(/47 000,00/)).toBeTruthy();
  });
});

describe('when the server has no store', () => {
  it('explains instead of offering a button that cannot work', async () => {
    // An upload control that always fails is worse than no upload control.
    api.attachmentsAvailable.mockResolvedValue({ available: false });
    open();
    expect(await screen.findByText(/not set up on this server/i)).toBeTruthy();
    expect(screen.queryByTestId('add-receipt')).toBeNull();
  });
});

describe('showing what is kept', () => {
  it('fetches each image with the session token, never as a plain src', async () => {
    // The bucket is private: an <img src> would 401, and making it public
    // would put somebody's spending behind a guessable URL.
    api.getAttachments.mockResolvedValue([att()]);
    open();
    await waitFor(() => expect(api.fetchAttachmentBlob).toHaveBeenCalledWith(1));
    const img = await screen.findByRole('img', { name: 'Receipt' });
    expect(img.getAttribute('src')).toBe('blob:fake-1');
  });

  it('shows a PDF as a PDF rather than a broken image', async () => {
    api.getAttachments.mockResolvedValue([att({ content_type: 'application/pdf' })]);
    open();
    expect(await within(await screen.findByTestId('receipt-1')).findByText('PDF')).toBeTruthy();
  });

  it('says so when one cannot be fetched', async () => {
    api.getAttachments.mockResolvedValue([att()]);
    api.fetchAttachmentBlob.mockRejectedValue(new Error('gone'));
    open();
    expect(await screen.findByText('gone')).toBeTruthy();
  });

  it('releases the image when it closes', async () => {
    // Without this every receipt looked at stays in memory until the tab is.
    api.getAttachments.mockResolvedValue([att()]);
    const { unmount } = render(
      <ReceiptsDialog transaction={TXN} currency="UZS" onClose={vi.fn()} />);
    await waitFor(() => expect(api.fetchAttachmentBlob).toHaveBeenCalled());
    await screen.findByRole('img', { name: 'Receipt' });
    unmount();
    await waitFor(() => expect(revoked).toContain('blob:fake-1'));
  });
});

describe('adding one', () => {
  it('uploads against this record and reloads', async () => {
    const { onChanged } = open();
    await screen.findByTestId('add-receipt');
    const file = new File([new Uint8Array([1, 2, 3])], 'receipt.jpg',
                          { type: 'image/jpeg' });
    fireEvent.change(screen.getByLabelText('Receipt photo'), {
      target: { files: [file] },
    });
    await waitFor(() => expect(api.uploadAttachment).toHaveBeenCalledWith(
      file, { transactionId: 7 }));
    expect(onChanged).toHaveBeenCalled();
  });

  it('opens the camera rather than the photo library on a phone', async () => {
    open();
    const input = await screen.findByLabelText('Receipt photo');
    expect(input.getAttribute('capture')).toBe('environment');
    expect(input.getAttribute('accept')).toContain('image/*');
  });

  it('shows the refusal rather than pretending it saved', async () => {
    api.uploadAttachment.mockRejectedValue(new Error('That file is too large'));
    open();
    await screen.findByTestId('add-receipt');
    fireEvent.change(screen.getByLabelText('Receipt photo'), {
      target: { files: [new File(['x'], 'big.jpg', { type: 'image/jpeg' })] },
    });
    expect(await screen.findByRole('alert')).toBeTruthy();
    expect(screen.getByText('That file is too large')).toBeTruthy();
  });

  it('does nothing when the picker is dismissed', async () => {
    open();
    await screen.findByTestId('add-receipt');
    fireEvent.change(screen.getByLabelText('Receipt photo'), { target: { files: [] } });
    expect(api.uploadAttachment).not.toHaveBeenCalled();
  });
});

describe('removing one', () => {
  it('deletes it and refreshes the record', async () => {
    api.getAttachments.mockResolvedValue([att()]);
    const { onChanged } = open();
    fireEvent.click(await screen.findByLabelText('Remove receipt 1'));
    await waitFor(() => expect(api.deleteAttachment).toHaveBeenCalledWith(1));
    expect(onChanged).toHaveBeenCalled();
  });
});

describe('when the list will not load', () => {
  it('says so rather than showing an empty dialog', async () => {
    api.getAttachments.mockRejectedValue(new Error('No such record'));
    open();
    expect(await screen.findByRole('alert')).toBeTruthy();
  });
});
