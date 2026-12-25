import { describe, it, expect } from 'vitest';
import { GROUP_SEPARATOR, evaluateAmount, formatCompact, formatPlain, formatTiny, formatMinor, formatMoney, groupAmount, hasArithmetic,
  parseToMinor, exponent, monthWindow, toDateString } from '../utils/money';

describe('formatting minor units', () => {
  it('renders a real figure the way the ledger reads it', () => {
    expect(formatMinor(987654321, 'UZS')).toBe('9 876 543,21');
  });

  it('keeps the minor part even when it is zeros', () => {
    expect(formatMinor(600000, 'UZS')).toBe('6 000,00');
  });

  it('never loses a leading zero in the minor part', () => {
    // 1234 minor = 12.34, but 1204 minor is 12.04 and not 12.4
    expect(formatMinor(1204, 'USD')).toBe('12,04');
  });

  it('drops the minor part entirely for a currency that has none', () => {
    expect(formatMinor(5000, 'JPY')).toBe('5 000');
  });

  it('puts the sign in front, never inside the digits', () => {
    expect(formatMinor(-55500000, 'UZS')).toBe('-555 000,00');
  });

  it('marks a positive only when asked', () => {
    expect(formatMinor(100, 'USD')).toBe('1,00');
    expect(formatMinor(100, 'USD', { sign: true })).toBe('+1,00');
    // A negative is never given a plus by the sign option.
    expect(formatMinor(-100, 'USD', { sign: true })).toBe('-1,00');
  });

  it('prefixes the currency when there is one', () => {
    expect(formatMoney(987654321, 'UZS')).toBe('UZS 9 876 543,21');
    expect(formatMoney(100, null)).toBe('1,00');
  });
});

describe('currency exponents', () => {
  it('assumes two minor digits', () => {
    expect(exponent('UZS')).toBe(2);
    expect(exponent('USD')).toBe(2);
  });

  it('knows the currencies that are not two', () => {
    expect(exponent('JPY')).toBe(0);
    expect(exponent('KWD')).toBe(3);
  });

  it('does not care about case', () => {
    expect(exponent('jpy')).toBe(0);
  });
});

describe('parsing what someone typed', () => {
  it('reads a plain amount as major units', () => {
    expect(parseToMinor('45000', 'UZS')).toBe(4500000);
  });

  it('accepts a comma or a full stop as the decimal separator', () => {
    // The keyboard and the locale disagree about which is which, and guessing
    // wrong is a factor-of-a-hundred error nobody notices until it compounds.
    expect(parseToMinor('45,50', 'USD')).toBe(4550);
    expect(parseToMinor('45.50', 'USD')).toBe(4550);
  });

  it('pads a short minor part rather than misreading it', () => {
    // "45.5" is 45.50, which is 4550 minor — not 455.
    expect(parseToMinor('45.5', 'USD')).toBe(4550);
  });

  it('truncates beyond the currency precision instead of inventing digits', () => {
    expect(parseToMinor('1.239', 'USD')).toBe(123);
  });

  it('ignores the spaces a grouped number is typed with', () => {
    expect(parseToMinor('9 876 543', 'UZS')).toBe(987654300);
    expect(parseToMinor('9 876 543', 'UZS')).toBe(987654300);
  });

  it('rounds for a currency with no minor unit rather than dropping it', () => {
    expect(parseToMinor('45.7', 'JPY')).toBe(46);
  });

  it('returns null for anything that is not a number, never zero', () => {
    // Zero would book a real transaction for nothing; null lets the caller refuse.
    expect(parseToMinor('', 'UZS')).toBeNull();
    expect(parseToMinor('abc', 'UZS')).toBeNull();
    expect(parseToMinor('.', 'UZS')).toBeNull();
    expect(parseToMinor(null, 'UZS')).toBeNull();
  });
});

describe('the budget month', () => {
  it('is the calendar month when it starts on the 1st', () => {
    expect(monthWindow(2026, 10, 1)).toEqual({ start: '2026-11-01', end: '2026-11-30' });
  });

  it('runs from payday to the day before the next one', () => {
    // November, for someone paid on the 25th, is 25 Oct to 24 Nov.
    expect(monthWindow(2026, 10, 25)).toEqual({ start: '2026-10-25', end: '2026-11-24' });
  });

  it('crosses a year boundary correctly', () => {
    expect(monthWindow(2026, 0, 25)).toEqual({ start: '2025-12-25', end: '2026-01-24' });
  });
});

describe('date strings', () => {
  it('uses the local day, not UTC', () => {
    // toISOString() would hand back the previous day for anyone east of UTC
    // late in the evening, filing a transaction under the wrong date.
    const lateEvening = new Date(2026, 10, 20, 23, 30);
    expect(toDateString(lateEvening)).toBe('2026-11-20');
  });
});

describe('grouping an amount as it is typed', () => {
  const SPACE = '\u202f';   // the same separator formatMinor prints

  it('breaks the digits into thousands', () => {
    expect(groupAmount('47000')).toBe(`47${SPACE}000`);
    expect(groupAmount('1234567')).toBe(`1${SPACE}234${SPACE}567`);
  });

  it('leaves a short number alone', () => {
    expect(groupAmount('470')).toBe('470');
    expect(groupAmount('')).toBe('');
  });

  it('never groups the part after the separator', () => {
    // Grouping the minor digits would read as a different number entirely.
    expect(groupAmount('47000.50')).toBe(`47${SPACE}000.50`);
    expect(groupAmount('47000,50')).toBe(`47${SPACE}000,50`);
  });

  it('keeps a separator that has just been typed', () => {
    // Swallowing it means the next keystroke lands in the wrong place.
    expect(groupAmount('47.')).toBe('47.');
    expect(groupAmount('47,')).toBe('47,');
  });

  it('regroups when a digit is inserted, not only when one is appended', () => {
    expect(groupAmount(`4${SPACE}7000`)).toBe(`47${SPACE}000`);
  });

  it('drops a second separator rather than guessing which one divides', () => {
    expect(groupAmount('1.2.3')).toBe('1.23');
  });

  it('ignores letters instead of refusing the keystroke', () => {
    expect(groupAmount('47a000')).toBe(`47${SPACE}000`);
  });

  it('round-trips through the parser, so what is shown is what is sent', () => {
    // The whole safety of typing into a formatted field rests on this.
    expect(parseToMinor(groupAmount('47000'), 'UZS')).toBe(4700000);
    expect(parseToMinor(groupAmount('1234567,89'), 'UZS')).toBe(123456789);
  });
});

describe('arithmetic in the amount field', () => {
  /**
   * The reason: somebody buys two things at one till and the form asks for
   * one amount. They either add it up in their head — which is where the
   * mistake happens — or they make two records of a single purchase. In a
   * currency where a bus fare is four figures, doing six-figure sums in your
   * head several times a day is a real source of wrong ledgers.
   */
  it('adds up a sum', () => {
    expect(evaluateAmount('3000+5000', 'UZS')).toBe(800000);
    expect(evaluateAmount('3 000 + 5 000', 'UZS')).toBe(800000);
    expect(evaluateAmount('10000-2500+500', 'UZS')).toBe(800000);
  });

  it('multiplies, for the three-of-the-same case', () => {
    expect(evaluateAmount('3x12000', 'UZS')).toBe(3600000);
    expect(evaluateAmount('3 × 400', 'JPY')).toBe(1200);
  });

  it('is exact, because it never leaves the integers', () => {
    // 0.1 + 0.2 in floating point is 0.30000000000000004, and a ledger that
    // loses a unit per row cannot be reconciled against a bank.
    expect(evaluateAmount('0.1+0.2', 'USD')).toBe(30);
  });

  it('reads a multiplier as a count, not as an amount', () => {
    // Rounding "0.333" into two-digit minor units first makes it 0.33 and
    // knocks a percent off the answer without saying so.
    expect(evaluateAmount('12000*0.333', 'UZS')).toBe(399600);
  });

  it('refuses a result that is not a whole number of minor units', () => {
    // No minor unit exists to hold it, and quietly rounding money is the one
    // thing this module exists to prevent.
    expect(evaluateAmount('10*0.0001', 'UZS')).toBeNull();
  });

  it('returns nothing for a sum that is not finished', () => {
    expect(evaluateAmount('3000+', 'UZS')).toBeNull();
    expect(evaluateAmount('3000++500', 'UZS')).toBeNull();
  });

  it('is what every existing caller already reaches for', () => {
    // The feature lives behind the name the form, the fee field and
    // everything else already call. A caller still on the plain-number path
    // would take "3000+5000" in the box and quietly book 3000.
    expect(parseToMinor('3000+5000', 'UZS')).toBe(800000);
  });

  it('still reads a plain number exactly as before', () => {
    expect(evaluateAmount('47 000', 'UZS')).toBe(4700000);
    expect(parseToMinor('45,5', 'UZS')).toBe(4550);
    expect(parseToMinor('', 'UZS')).toBeNull();
  });

  it('keeps a sum readable while it is being typed', () => {
    expect(groupAmount('3000+5000')).toBe(`3${GROUP_SEPARATOR}000 + 5${GROUP_SEPARATOR}000`);
    // One multiplication sign, whichever key was available.
    expect(groupAmount('3x12000')).toBe(`3 × 12${GROUP_SEPARATOR}000`);
    expect(groupAmount('3*12000')).toBe(`3 × 12${GROUP_SEPARATOR}000`);
  });

  it('does not eat its own separators while tidying', () => {
    // The grouping separator is a narrow no-break space, and `\s` in
    // JavaScript matches it: a whitespace-collapsing pass here removed every
    // separator the same function had just inserted.
    expect(groupAmount('1000000')).toBe(`1${GROUP_SEPARATOR}000${GROUP_SEPARATOR}000`);
  });

  it('does not call a leading minus a sum', () => {
    expect(hasArithmetic('-5')).toBe(false);
    expect(hasArithmetic('5-5')).toBe(true);
    expect(hasArithmetic('47000')).toBe(false);
  });
});

describe('formatTiny', () => {
  it('fits a square of the calendar, and never rounds up to a wrong unit', () => {
    expect(formatTiny(28800000, 'UZS')).toBe('288k');
    expect(formatTiny(-1850000, 'UZS')).toBe('-19k');
    expect(formatTiny(900000, 'UZS')).toBe('9\u202f000');
    expect(formatTiny(99999900, 'UZS')).toBe('999\u202f999');
    expect(formatTiny(120000000, 'UZS')).toBe('1,2M');
  });
});

describe('formatPlain', () => {
  it('drops cents that are not there and keeps the ones that are', () => {
    expect(formatPlain(4500000, 'UZS')).toBe('45\u202f000');
    expect(formatPlain(1250, 'USD')).toBe('12,50');
    expect(formatPlain(1200, 'JPY')).toBe('1\u202f200');
    expect(formatPlain(0, 'UZS')).toBe('0');
    expect(formatPlain(100, 'USD', { sign: true })).toBe('+1');
  });
});

describe('formatCompact', () => {
  it('leaves anything under a million alone', () => {
    // "9,4K" is a worse way to say a number that was already short.
    expect(formatCompact(94000000, 'UZS')).toBe('940\u202f000');
    expect(formatCompact(99999999, 'UZS')).toBe('999\u202f999');
  });

  it('shortens the big ones', () => {
    expect(formatCompact(287400000, 'UZS')).toBe('2,9M');
    // Past a thousand million it says B, rather than counting M forever.
    expect(formatCompact(500000000000, 'UZS')).toBe('5B');
  });

  it('drops the decimal above a hundred', () => {
    // "847M" is no less useful than "847,3M" and four characters shorter.
    expect(formatCompact(84730000000, 'UZS')).toBe('847M');
  });

  it('keeps the minus sign', () => {
    // A month that ended behind must not read as one that ended ahead.
    expect(formatCompact(-222590000, 'UZS')).toBe('-2,2M');
  });

  it('counts in minor units, not whole ones', () => {
    // 1 000 000 minor units of a two-decimal currency is ten thousand, which
    // is not a million of anything and must not be abbreviated.
    expect(formatCompact(1000000, 'USD')).toBe('10\u202f000');
    // The same integer in a zero-decimal currency IS a million.
    expect(formatCompact(1000000, 'JPY')).toBe('1M');
  });

  it('says nothing for nothing', () => {
    expect(formatCompact(0, 'UZS')).toBe('0');
  });
});
