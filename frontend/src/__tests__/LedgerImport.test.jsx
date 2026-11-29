import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import LedgerImport from '../components/LedgerImport';
import { api } from '../utils/api';

vi.mock('../utils/api', () => ({
  api: {
    previewImport: vi.fn(),
    runImport: vi.fn(),
    exportLedgerUrl: () => '/api/finance/export.csv',
  },
}));

const PLAN = {
  rows: 411, income: 58, expense: 337, transfers: 8,
  already_imported: 0, to_import: 403,
  first_date: '2026-06-20', last_date: '2026-11-29',
  accounts_to_create: ['Card', 'Cash'],
  accounts_existing: [],
  categories_to_create: ['expense: Food', 'income: Salary'],
  subcategories: 19, problems: [], problem_count: 0,
};

const file = () => new File(['x'], 'export.xlsx', {
  type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
});

const pick = async () => {
  const input = screen.getByLabelText('Money Manager export');
  fireEvent.change(input, { target: { files: [file()] } });
  await waitFor(() => expect(api.previewImport).toHaveBeenCalled());
};

beforeEach(() => {
  vi.clearAllMocks();
  api.previewImport.mockResolvedValue(PLAN);
  api.runImport.mockResolvedValue({
    created: 403, skipped_existing: 0, failed: 0,
    accounts_created: 2, categories_created: 38, problems: [],
  });
});

describe('before anything is written', () => {
  it('previews the file and writes nothing until told', async () => {
    render(<LedgerImport onClose={vi.fn()} />);
    await pick();

    expect(await screen.findByTestId('import-plan')).toBeTruthy();
    expect(api.runImport).not.toHaveBeenCalled();
  });

  it('shows what the file contains, counting a transfer pair once', async () => {
    render(<LedgerImport onClose={vi.fn()} />);
    await pick();

    const plan = await screen.findByTestId('import-plan');
    expect(plan.textContent).toContain('411');
    expect(plan.textContent).toContain('403');
    expect(plan.textContent).toContain('8');
  });

  it('says which accounts it will create, and that balances start at zero', async () => {
    render(<LedgerImport onClose={vi.fn()} />);
    await pick();

    const plan = await screen.findByTestId('import-plan');
    expect(plan.textContent).toContain('Card, Cash');
    // The export carries transactions, not opening balances — saying so here
    // is the difference between a correct ledger and a puzzling one.
    expect(plan.textContent).toMatch(/opening balances start at zero/i);
  });

  it('warns about rows it cannot read rather than hiding them', async () => {
    api.previewImport.mockResolvedValue({
      ...PLAN, problem_count: 2,
      problems: ['row 14: the amount could not be read', 'row 99: no account'],
    });
    render(<LedgerImport onClose={vi.fn()} />);
    await pick();

    const plan = await screen.findByTestId('import-plan');
    expect(plan.textContent).toContain('row 14');
    expect(plan.textContent).toMatch(/cannot be read and will be skipped/i);
  });
});

describe('importing', () => {
  it('only writes when the button is pressed, and reports what happened', async () => {
    const onImported = vi.fn();
    render(<LedgerImport onImported={onImported} onClose={vi.fn()} />);
    await pick();

    fireEvent.click(await screen.findByRole('button', { name: /import 403/i }));
    await waitFor(() => expect(api.runImport).toHaveBeenCalled());

    const result = await screen.findByTestId('import-result');
    expect(result.textContent).toContain('403');
    expect(onImported).toHaveBeenCalled();
    // The preview is gone: leaving an Import button beside the result invites
    // pressing it again on a file that has already been imported.
    expect(screen.queryByTestId('import-plan')).toBeNull();
  });

  it('refuses to run when the file holds nothing new', async () => {
    api.previewImport.mockResolvedValue({
      ...PLAN, to_import: 0, already_imported: 403,
    });
    render(<LedgerImport onClose={vi.fn()} />);
    await pick();

    const button = await screen.findByRole('button', { name: /nothing new to import/i });
    expect(button).toBeDisabled();
  });

  it('says how many were skipped as already present', async () => {
    api.runImport.mockResolvedValue({
      created: 1, skipped_existing: 402, failed: 0,
      accounts_created: 0, categories_created: 0, problems: [],
    });
    render(<LedgerImport onClose={vi.fn()} />);
    await pick();
    fireEvent.click(await screen.findByRole('button', { name: /import 403/i }));

    const result = await screen.findByTestId('import-result');
    expect(result.textContent).toMatch(/402 were already here/i);
  });

  it('shows the server refusal rather than failing silently', async () => {
    api.previewImport.mockRejectedValue(new Error('That is not an Excel file.'));
    render(<LedgerImport onClose={vi.fn()} />);

    const input = screen.getByLabelText('Money Manager export');
    fireEvent.change(input, { target: { files: [file()] } });

    expect(await screen.findByRole('alert')).toHaveTextContent('That is not an Excel file.');
  });
});

describe('getting the ledger back out', () => {
  it('offers an export, because it is the user’s own record', async () => {
    render(<LedgerImport onClose={vi.fn()} />);
    const link = screen.getByRole('link', { name: /export everything as csv/i });
    expect(link.getAttribute('href')).toBe('/api/finance/export.csv');
  });
});

describe('closing', () => {
  it('closes on the button', () => {
    const onClose = vi.fn();
    render(<LedgerImport onClose={onClose} />);
    fireEvent.click(screen.getByRole('button', { name: 'Close import' }));
    expect(onClose).toHaveBeenCalled();
  });
});
