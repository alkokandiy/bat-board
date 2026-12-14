import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import CategoryManager from '../components/CategoryManager';
import { api } from '../utils/api';

vi.mock('../utils/api', () => ({
  api: {
    createFinanceCategory: vi.fn(),
    updateFinanceCategory: vi.fn(),
    deleteFinanceCategory: vi.fn(),
    mergeCategory: vi.fn(),
    plantDefaultCategories: vi.fn(),
  },
}));

const CATS = [
  { id: 1, name: 'Food', icon: '🍜', kind: 'expense', parent_id: null },
  { id: 2, name: 'Lunch', icon: '🍛', kind: 'expense', parent_id: 1 },
  { id: 4, name: 'Transport', icon: '🚕', kind: 'expense', parent_id: null },
  { id: 9, name: 'Salary', icon: '💼', kind: 'income', parent_id: null },
];

const open = (props = {}) => {
  const onChanged = vi.fn();
  render(<CategoryManager categories={CATS} onChanged={onChanged}
                          onClose={vi.fn()} {...props} />);
  return { onChanged };
};

beforeEach(() => {
  vi.clearAllMocks();
  api.createFinanceCategory.mockResolvedValue({});
  api.updateFinanceCategory.mockResolvedValue({});
  api.deleteFinanceCategory.mockResolvedValue({});
  api.mergeCategory.mockResolvedValue({});
  api.plantDefaultCategories.mockResolvedValue([]);
});

describe('what it lists', () => {
  it('shows the spending tree first, top level only', async () => {
    open();
    const list = screen.getByTestId('category-list');
    expect(within(list).getByTestId('category-row-1')).toBeTruthy();
    expect(within(list).getByTestId('category-row-4')).toBeTruthy();
    expect(within(list).queryByTestId('category-row-2')).toBeNull();
  });

  it('keeps earning categories out of the spending tree', async () => {
    open();
    expect(screen.queryByTestId('category-row-9')).toBeNull();
    fireEvent.click(screen.getByTestId('category-kind-income'));
    expect(screen.getByTestId('category-row-9')).toBeTruthy();
    expect(screen.queryByTestId('category-row-1')).toBeNull();
  });

  it('opens a category to work on its subcategories', async () => {
    open();
    fireEvent.click(screen.getByLabelText('Open Food'));
    const kids = screen.getByTestId('category-children');
    expect(within(kids).getByTestId('category-row-2')).toBeTruthy();
  });
});

describe('renaming', () => {
  it('saves a new name when the field is left', async () => {
    const { onChanged } = open();
    const field = screen.getByLabelText('Name of Food');
    fireEvent.change(field, { target: { value: 'Meals' } });
    fireEvent.blur(field);
    await waitFor(() => expect(api.updateFinanceCategory).toHaveBeenCalledWith(1, { name: 'Meals' }));
    expect(onChanged).toHaveBeenCalled();
  });

  it('does not save when nothing was changed', async () => {
    open();
    fireEvent.blur(screen.getByLabelText('Name of Food'));
    expect(api.updateFinanceCategory).not.toHaveBeenCalled();
  });

  it('does not save a blank name', async () => {
    open();
    const field = screen.getByLabelText('Name of Food');
    fireEvent.change(field, { target: { value: '   ' } });
    fireEvent.blur(field);
    expect(api.updateFinanceCategory).not.toHaveBeenCalled();
  });

  it('shows the server refusal rather than pretending it saved', async () => {
    api.updateFinanceCategory.mockRejectedValue(new Error('A category needs a name'));
    open();
    const field = screen.getByLabelText('Name of Food');
    fireEvent.change(field, { target: { value: 'x' } });
    fireEvent.blur(field);
    expect(await screen.findByRole('alert')).toBeTruthy();
  });
});

describe('the emoji', () => {
  it('is only offered when asked for, then saves the one picked', async () => {
    open();
    expect(screen.queryByTestId('emoji-picker-1')).toBeNull();
    fireEvent.click(screen.getByLabelText('Emoji for Food'));
    fireEvent.click(within(screen.getByTestId('emoji-picker-1')).getByLabelText('Use 🍲'));
    await waitFor(() => expect(api.updateFinanceCategory).toHaveBeenCalledWith(1, { icon: '🍲' }));
  });

  it('closes once one is picked', async () => {
    open();
    fireEvent.click(screen.getByLabelText('Emoji for Food'));
    fireEvent.click(within(screen.getByTestId('emoji-picker-1')).getByLabelText('Use 🍲'));
    await waitFor(() => expect(screen.queryByTestId('emoji-picker-1')).toBeNull());
  });
});

describe('adding', () => {
  it('adds a top-level category of the kind on screen', async () => {
    open();
    fireEvent.change(screen.getByLabelText('Add a category'), { target: { value: 'Travel' } });
    fireEvent.click(screen.getByRole('button', { name: /Add/ }));
    await waitFor(() => expect(api.createFinanceCategory).toHaveBeenCalledWith(
      { name: 'Travel', kind: 'expense' }));
  });

  it('adds an earning category when that tree is open', async () => {
    open();
    fireEvent.click(screen.getByTestId('category-kind-income'));
    fireEvent.change(screen.getByLabelText('Add a category'), { target: { value: 'Bonus' } });
    fireEvent.click(screen.getByRole('button', { name: /Add/ }));
    await waitFor(() => expect(api.createFinanceCategory).toHaveBeenCalledWith(
      { name: 'Bonus', kind: 'income' }));
  });

  it('adds a subcategory under the category that is open', async () => {
    open();
    fireEvent.click(screen.getByLabelText('Open Food'));
    fireEvent.change(screen.getByLabelText('Add under Food'), { target: { value: 'Snacks' } });
    fireEvent.click(screen.getByRole('button', { name: /Add/ }));
    await waitFor(() => expect(api.createFinanceCategory).toHaveBeenCalledWith(
      { name: 'Snacks', kind: 'expense', parent_id: 1 }));
  });

  it('refuses to add a nameless one', async () => {
    open();
    expect(screen.getByRole('button', { name: /Add/ }).disabled).toBe(true);
  });
});

describe('removing', () => {
  it('archives rather than deleting, and says so on screen', async () => {
    // The promise is the whole reason the button is safe to press: a person
    // who believes they destroyed a year of history will not press it twice.
    const { onChanged } = open();
    fireEvent.click(screen.getByLabelText('Remove Transport'));
    await waitFor(() => expect(api.deleteFinanceCategory).toHaveBeenCalledWith(4));
    expect(onChanged).toHaveBeenCalled();
    expect(screen.getByText(/keeps its name, for ever/i)).toBeTruthy();
  });
});

describe('an empty tree', () => {
  it('offers the starter set when there is nothing at all', async () => {
    render(<CategoryManager categories={[]} onChanged={vi.fn()} onClose={vi.fn()} />);
    fireEvent.click(screen.getByTestId('plant-defaults'));
    await waitFor(() => expect(api.plantDefaultCategories).toHaveBeenCalled());
  });

  it('does not offer it to someone who already has categories', async () => {
    open();
    expect(screen.queryByTestId('plant-defaults')).toBeNull();
  });
});


describe('removing one says which of the two things it did', () => {
  /**
   * "Delete" used to be one button that quietly meant archive. That is right
   * for a category with records — the row has to survive so every past
   * record keeps reading its name — and wrong for a typo nobody ever used.
   * One word meaning two things is how somebody ends up believing a year of
   * history is gone.
   */
  it('says it was put away, and why, when records point at it', async () => {
    api.deleteFinanceCategory.mockResolvedValue(
      { outcome: 'archived', transactions: 416, name: 'Food' });
    open();
    fireEvent.click(screen.getByLabelText('Remove Food'));
    const said = await screen.findByTestId('category-outcome');
    expect(said.textContent).toMatch(/416 records/);
    expect(said.textContent).toMatch(/put away rather than deleted/);
    expect(said.textContent).toMatch(/keep reading its name/);
  });

  it('says it was deleted when nothing was filed under it', async () => {
    api.deleteFinanceCategory.mockResolvedValue(
      { outcome: 'deleted', transactions: 0, name: 'Transport' });
    open();
    fireEvent.click(screen.getByLabelText('Remove Transport'));
    const said = await screen.findByTestId('category-outcome');
    expect(said.textContent).toMatch(/was deleted/);
    expect(said.textContent).toMatch(/Nothing was filed under it/);
  });
});

describe('merging, which is how a used one is actually got rid of', () => {
  it('moves everything into the category that is picked', async () => {
    // The import arrived with Other in both trees and an Unknown besides.
    // Archiving only hides that; the records still read three words for the
    // same nothing.
    open();
    fireEvent.click(screen.getByTestId('category-merge-1'));
    fireEvent.click(await screen.findByTestId('merge-into-4'));
    await waitFor(() => expect(api.mergeCategory).toHaveBeenCalledWith(1, 4));
  });

  it('says what happened, in the names of the two categories', async () => {
    open();
    fireEvent.click(screen.getByTestId('category-merge-1'));
    fireEvent.click(await screen.findByTestId('merge-into-4'));
    const said = await screen.findByTestId('category-outcome');
    expect(said.textContent).toMatch(/under "Food" is now under "Transport"/);
  });

  it('never offers to merge a category into itself', async () => {
    open();
    fireEvent.click(screen.getByTestId('category-merge-1'));
    await screen.findByTestId('category-merge-picker');
    expect(screen.queryByTestId('merge-into-1')).toBeNull();
  });

  it('will not fold a parent with children under a subcategory', async () => {
    // One level deep: the children would land at a second level.
    open();
    fireEvent.click(screen.getByTestId('category-merge-1'));   // Food has Lunch
    await screen.findByTestId('category-merge-picker');
    expect(screen.queryByTestId('merge-into-2')).toBeNull();
    expect(screen.getByTestId('merge-into-4')).toBeTruthy();
  });

  it('keeps the two trees apart', async () => {
    open();
    fireEvent.click(screen.getByTestId('category-merge-4'));
    await screen.findByTestId('category-merge-picker');
    // Salary is income; this list is spending.
    expect(screen.queryByTestId('merge-into-9')).toBeNull();
  });

  it('can be backed out of without touching anything', async () => {
    open();
    fireEvent.click(screen.getByTestId('category-merge-1'));
    fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }));
    await waitFor(() =>
      expect(screen.queryByTestId('category-merge-picker')).toBeNull());
    expect(api.mergeCategory).not.toHaveBeenCalled();
  });
});
