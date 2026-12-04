import React, { useState } from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, within } from '@testing-library/react';
import CategoryPicker from '../components/CategoryPicker';

/**
 * The grid is here because a dropdown of sixty categories is the slowest step
 * in recording anything, and this is a screen used several times a day. These
 * tests hold the two things that make a grid faster than a list: a fixed
 * position per option, and a parent that is still a complete answer.
 */

const CATS = [
  { id: 1, name: 'Food', icon: '🍜', kind: 'expense', parent_id: null },
  { id: 2, name: 'Lunch', icon: '🍛', kind: 'expense', parent_id: 1 },
  { id: 3, name: 'Dinner', icon: '🍲', kind: 'expense', parent_id: 1 },
  { id: 4, name: 'Transport', icon: '🚕', kind: 'expense', parent_id: null },
  { id: 5, name: 'Other', icon: '❓', kind: 'expense', parent_id: null },
];

function Harness({ initial = '', cats = CATS, onChange }) {
  const [value, setValue] = useState(initial);
  return (
    <CategoryPicker
      categories={cats}
      value={value}
      onChange={(v) => { setValue(v); onChange?.(v); }}
    />
  );
}

const tiles = () => Array.from(
  screen.getByRole('group').querySelectorAll('[data-testid^="category-tile-"]'),
).map((t) => t.getAttribute('data-testid'));

describe('the top grid', () => {
  it('shows every top-level category and no subcategories', async () => {
    render(<Harness />);
    expect(tiles()).toEqual(['category-tile-1', 'category-tile-4', 'category-tile-5']);
    expect(screen.queryByText('Lunch')).toBeNull();
  });

  it('shows each category with its emoji', async () => {
    render(<Harness />);
    expect(within(screen.getByTestId('category-tile-1')).getByText('🍜')).toBeTruthy();
    expect(within(screen.getByTestId('category-tile-4')).getByText('🚕')).toBeTruthy();
  });

  it('marks which ones have more behind them', async () => {
    render(<Harness />);
    expect(screen.getByTestId('category-tile-1').getAttribute('data-haskids')).toBe('true');
    expect(screen.getByTestId('category-tile-4').getAttribute('data-haskids')).toBeNull();
  });

  it('chooses a category that has no subcategories outright', async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    fireEvent.click(screen.getByTestId('category-tile-4'));
    expect(onChange).toHaveBeenCalledWith('4');
    expect(screen.getByTestId('category-tile-4').getAttribute('aria-pressed')).toBe('true');
  });

  it('says so plainly when there is nothing to pick from', async () => {
    render(<Harness cats={[]} />);
    expect(screen.getByText(/No categories yet/i)).toBeTruthy();
  });
});

describe('opening a category', () => {
  it('replaces the grid with its subcategories', async () => {
    render(<Harness />);
    fireEvent.click(screen.getByTestId('category-tile-1'));
    expect(tiles()).toEqual(['category-tile-1', 'category-tile-2', 'category-tile-3']);
    expect(screen.queryByTestId('category-tile-4')).toBeNull();
  });

  it('chooses the parent on the way in, so it is a complete answer', async () => {
    // "Food" is the right answer when you have not decided whether it was
    // lunch or a snack. Forcing a subcategory means inventing one.
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    fireEvent.click(screen.getByTestId('category-tile-1'));
    expect(onChange).toHaveBeenCalledWith('1');
    expect(screen.getByTestId('category-tile-1').getAttribute('aria-pressed')).toBe('true');
  });

  it('chooses a subcategory when one is tapped', async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    fireEvent.click(screen.getByTestId('category-tile-1'));
    fireEvent.click(screen.getByTestId('category-tile-2'));
    expect(onChange).toHaveBeenLastCalledWith('2');
    expect(screen.getByTestId('category-tile-2').getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('category-tile-1').getAttribute('aria-pressed')).toBe('false');
  });

  it('goes back to the top grid', async () => {
    render(<Harness />);
    fireEvent.click(screen.getByTestId('category-tile-1'));
    fireEvent.click(screen.getByLabelText('Back to all categories'));
    expect(tiles()).toEqual(['category-tile-1', 'category-tile-4', 'category-tile-5']);
  });

  it('opens on the chosen row’s own parent rather than at the top', async () => {
    // Reopening a form that says "Lunch" and being shown the top grid means
    // finding it again just to change it.
    render(<Harness initial="2" />);
    expect(tiles()).toEqual(['category-tile-1', 'category-tile-2', 'category-tile-3']);
    expect(screen.getByTestId('category-tile-2').getAttribute('aria-pressed')).toBe('true');
  });
});

describe('taking one off', () => {
  it('clears the choice when the chosen tile is tapped again', async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    fireEvent.click(screen.getByTestId('category-tile-4'));
    fireEvent.click(screen.getByTestId('category-tile-4'));
    expect(onChange).toHaveBeenLastCalledWith('');
    expect(screen.getByTestId('category-tile-4').getAttribute('aria-pressed')).toBe('false');
  });
});

describe('what is chosen is always visible', () => {
  it('names the chosen category above the grid', async () => {
    render(<Harness initial="2" />);
    expect(screen.getByTestId('category-picker-chosen').textContent).toContain('Lunch');
  });

  it('says nothing when none is chosen', async () => {
    render(<Harness />);
    expect(screen.queryByTestId('category-picker-chosen')).toBeNull();
  });
});
