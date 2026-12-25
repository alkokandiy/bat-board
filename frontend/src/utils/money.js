/**
 * Minor units in, text out. The only place in the browser that turns a stored
 * integer into something a person reads.
 *
 * Amounts are integers of minor units everywhere else — 9 876 543,21 UZS is
 * 987654321 — so no arithmetic in this app ever happens in floating point,
 * where 0.10 cannot be represented and a ledger quietly drifts.
 */

// Minor digits per currency. Two almost everywhere; these are the exceptions,
// and getting one wrong puts every amount out by a factor of a hundred.
// The thousands separator, in one place: the field you type into and the
// ledger you read back must not look like two numbering systems.
// Narrow NO-BREAK space: a figure must never wrap in the middle.
export const GROUP_SEPARATOR = '\u202f';

const EXPONENTS = {
  JPY: 0, KRW: 0, VND: 0, CLP: 0, ISK: 0, BIF: 0, DJF: 0, GNF: 0,
  KMF: 0, PYG: 0, RWF: 0, UGX: 0, VUV: 0, XAF: 0, XOF: 0, XPF: 0,
  BHD: 3, IQD: 3, JOD: 3, KWD: 3, LYD: 3, OMR: 3, TND: 3,
};

export function exponent(currency) {
  return EXPONENTS[String(currency || '').toUpperCase()] ?? 2;
}

/**
 * "9 876 543,21" — thin spaces between thousands, comma before the minor part,
 * which is how the numbers are already read in the app this replaces.
 */
export function formatMinor(minor, currency, { sign = false } = {}) {
  const exp = exponent(currency);
  const n = Number(minor || 0);
  const negative = n < 0;
  const abs = Math.abs(n);

  const divisor = 10 ** exp;
  const major = Math.floor(abs / divisor);
  const rest = abs % divisor;

  const grouped = String(major).replace(/\B(?=(\d{3})+(?!\d))/g, GROUP_SEPARATOR);
  const text = exp > 0 ? `${grouped},${String(rest).padStart(exp, '0')}` : grouped;

  const prefix = negative ? '-' : (sign ? '+' : '');
  return `${prefix}${text}`;
}

/**
 * For reading, not for typing: "45 000" rather than "45 000,00".
 *
 * The two zeros were on every figure of a currency nobody spends the hundredth
 * of, and a column of them is what the eye had to get past. Cents that exist
 * are still shown.
 */
export function formatPlain(minor, currency, options) {
  return formatMinor(minor, currency, options).replace(/,0+$/, '');
}

/** The same with its currency in front: "UZS 9 876 543,21". */
export function formatMoney(minor, currency, options) {
  const amount = formatMinor(minor, currency, options);
  return currency ? `${currency} ${amount}` : amount;
}

/**
 * One number a person typed, as minor units. No arithmetic — see
 * `evaluateAmount`, which is what callers should reach for.
 *
 * Accepts "45000", "45 000", "45,5", "45.5" — a comma and a full stop both
 * mean the decimal separator here, since the keyboard and the locale disagree
 * about which one is which and guessing wrong by 100x is not recoverable.
 * Returns null when there is no number in it, so a caller can refuse rather
 * than silently book zero.
 */
export function parseNumberToMinor(input, currency) {
  const raw = String(input ?? '').trim().replace(/[\s  ]/g, '');
  if (!raw) return null;

  const normalised = raw.replace(',', '.');
  if (!/^\d*\.?\d*$/.test(normalised) || normalised === '.') return null;

  const [major = '0', minorPart = ''] = normalised.split('.');
  const exp = exponent(currency);
  if (exp === 0) {
    // Rounding, not truncation: "45.7" in a currency with no minor unit is 46,
    // and silently dropping it loses money on every entry.
    return Math.round(Number(normalised));
  }
  const padded = (minorPart + '0'.repeat(exp)).slice(0, exp);
  const value = Number(major || '0') * 10 ** exp + Number(padded || '0');
  return Number.isFinite(value) ? value : null;
}

/** Local YYYY-MM-DD. Never toISOString, which shifts the day in half the world. */
export function toDateString(date) {
  const d = date instanceof Date ? date : new Date(date);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

/**
 * The window of a budget month that starts on `startDay`.
 *
 * With startDay 25, "November" runs 25 Oct → 24 Nov: the month a salary
 * actually governs, rather than the one the calendar prints.
 */
export function monthWindow(year, monthIndex, startDay = 1) {
  if (startDay <= 1) {
    return {
      start: toDateString(new Date(year, monthIndex, 1)),
      end: toDateString(new Date(year, monthIndex + 1, 0)),
    };
  }
  return {
    start: toDateString(new Date(year, monthIndex - 1, startDay)),
    end: toDateString(new Date(year, monthIndex, startDay - 1)),
  };
}

/**
 * What someone is typing, grouped as they type: "47000" shows as "47 000".
 *
 * An amount field is where a factor-of-ten mistake actually happens — 470000
 * and 47000 are the same shape at a glance, and in a currency where a coffee
 * costs five figures you read that shape dozens of times a day. Grouping is
 * the cheapest possible guard against it.
 *
 * Returns the text to put back in the field, so it must be safe to run on
 * every keystroke: it keeps a half-typed decimal separator ("47," stays
 * "47,"), never groups the minor part, and drops anything that is not a digit
 * rather than refusing the keystroke. `parseToMinor` already strips the
 * spaces this adds, so what is typed and what is sent cannot drift.
 */
export function groupAmount(text) {
  // Operators survive and everything between them is grouped on its own, so
  // a sum stays readable while it is being typed: "3 000 + 5 000". Spaces
  // around the operator are display only — `evaluateAmount` strips them, and
  // the separator this inserts, before it reads a single digit.
  return String(text ?? '')
    .split(/([+\-*×xX−–])/)
    .map((part, i) => (i % 2 ? ` ${DISPLAY_OPERATOR[part] || part} ` : groupNumber(part)))
    .join('')
    // NOT a whitespace-collapsing pass: `\s` in JavaScript includes the
    // narrow no-break space this very function groups with, and a tidy-up
    // here would eat every separator it had just inserted.
    .replace(/^ /, '');
}

// A keyboard has no multiplication sign and half of them have no minus
// either, so several characters mean the same operator. The field shows one
// of each, whichever was typed.
const DISPLAY_OPERATOR = { '*': '×', 'x': '×', 'X': '×', '−': '-', '–': '-' };

/** One number of a typed amount, grouped. */
function groupNumber(text) {
  // The first separator divides; later ones are a slip and are dropped, since
  // "1.2.3" has no reading and guessing one would book the wrong amount.
  // Everything that is not a digit is dropped by `groupDigits` either side of
  // it, so a letter never needs removing here.
  const at = text.search(/[.,]/);
  if (at === -1) return groupDigits(text);

  const sep = text[at];
  const rest = text.slice(at + 1).replace(/\D/g, '');
  return `${groupDigits(text.slice(0, at))}${sep}${rest}`;
}

function groupDigits(digits) {
  return digits.replace(/\D/g, '').replace(/\B(?=(\d{3})+(?!\d))/g, GROUP_SEPARATOR);
}

/**
 * The operators an amount field understands, and what they look like.
 *
 * Only plus, minus and times. Division is left out on purpose: a third of
 * 10 000 is not a number of minor units, so the field would have to round,
 * and silently rounding money is the one thing this whole module exists to
 * avoid.
 */
export const OPERATORS = ['+', '-', '×'];

const CANONICAL = { '×': '*', 'x': '*', 'X': '*', '−': '-', '–': '-' };

/**
 * A typed expression as minor units: "3000 + 5000" is 800000 in a two-digit
 * currency.
 *
 * The reason this exists is a till receipt. Somebody buys two things at once
 * and the app asks for one amount, so they either add it up in their head —
 * where the mistake happens — or make two records of a single purchase. In a
 * currency where a bus fare is four figures, mental arithmetic on six-figure
 * sums several times a day is a real source of wrong ledgers.
 *
 * All of it happens in integer minor units, so 0.1 + 0.2 is 0.3 here and not
 * 0.30000000000000004. Multiplication scales back down and REFUSES a result
 * that is not a whole number of minor units, exactly as `to_minor` refuses on
 * the server: "12000 × 0.333" has no honest answer and a rounded one would
 * be a loss nobody finds.
 *
 * Returns null for anything it cannot read, including a half-typed
 * expression — "3000 +" is not an amount yet, and a caller showing a running
 * total should simply show nothing until it is.
 */
export function evaluateAmount(input, currency) {
  const text = String(input ?? '')
    .replace(/[\s  ]/g, '')
    .replace(/[×xX−–]/g, (ch) => CANONICAL[ch]);
  if (!text) return null;

  const exp = exponent(currency);

  // Split into +/- terms, keeping each term's sign. A leading sign is fine;
  // two operators in a row is not, and falls out as an empty piece below.
  const pieces = text.split(/(?=[+-])/);
  let total = 0;
  for (const piece of pieces) {
    const sign = piece[0] === '-' ? -1 : 1;
    const body = piece.replace(/^[+-]/, '');
    if (!body) return null;

    // Within a term, multiplication binds tighter — "3 × 12000 + 500".
    const factors = body.split('*');
    let product;
    if (factors.length === 1) {
      product = parseNumberToMinor(body, currency);
    } else {
      // A factor in "3 × 12 000" is a COUNT, not an amount, so it is read as
      // an exact decimal rather than rounded into this currency's minor
      // units first. Reading it as an amount turned "× 0.333" into × 0.33
      // and quietly knocked 1% off the answer.
      let mantissa = 1;
      let scale = 0;
      for (const factor of factors) {
        const part = parseDecimal(factor);
        if (part === null) return null;
        mantissa *= part.mantissa;
        scale += part.scale;
      }
      if (scale <= exp) {
        product = mantissa * 10 ** (exp - scale);
      } else {
        // More decimal places than the currency has. Refusing beats
        // rounding: nobody finds a unit lost on every row.
        const shrink = 10 ** (scale - exp);
        // Refused here, where the reason is legible. The safe-integer
        // guard at the end would catch the same case, so deleting this line
        // leaves the tests green — but it would turn a clear "this currency
        // cannot hold that" into a result that fails for an unrelated-
        // looking reason three lines later.
        if (mantissa % shrink !== 0) return null;
        product = mantissa / shrink;
      }
    }
    if (product === null) return null;
    total += sign * product;
  }
  return Number.isSafeInteger(total) ? total : null;
}

/** Is there a sum in here, or just a number? A leading sign is not a sum. */
export function hasArithmetic(input) {
  return /[+\-*×xX−–]/.test(String(input ?? '').trim().slice(1));
}

/**
 * What a person typed back into minor units — a plain number or a sum.
 *
 * Kept as the name every caller already uses, so that adding arithmetic to
 * the field did not mean remembering to switch over at each call site. A
 * caller that forgot would accept "3000+5000" in the box and book 3000.
 */
export function parseToMinor(input, currency) {
  return evaluateAmount(input, currency);
}


/**
 * A typed number as exact digits and a scale — "0.333" is 333 at scale 3.
 *
 * Only used by multiplication, where the operand is a count rather than a
 * sum of money and so must not be squeezed into the currency's minor units
 * before the arithmetic happens.
 */
function parseDecimal(text) {
  const raw = String(text ?? '').replace(/[\s\u202f\u00a0]/g, '').replace(',', '.');
  if (!/^\d*\.?\d*$/.test(raw) || !/\d/.test(raw)) return null;
  const [major = '', minor = ''] = raw.split('.');
  return { mantissa: Number(`${major || '0'}${minor}`), scale: minor.length };
}

/**
 * "2,87M" — the same amount, short enough to be read at a glance.
 *
 * The three figures at the top of the Money screen are the headline, and a
 * headline has to be bigger than the detail under it. In som, a month's
 * spending runs to eleven characters, which at a third of a 375px screen
 * forced them down to 11px — SMALLER than the row amounts beneath, so the
 * summary read as a footnote to the ledger.
 *
 * Only ever used where the exact figure is also on the screen: this rounds,
 * and a rounded number must never be the only answer a ledger gives. Below
 * the threshold nothing is abbreviated, because "9 400" is already short
 * and "9,4K" is a worse way to say it.
 */
export function formatCompact(minor, currency) {
  const exp = exponent(currency);
  const n = Number(minor || 0);
  const major = Math.abs(n) / 10 ** exp;
  if (major < 1e6) {
    // Cut, not rounded: 999 999,99 must not turn into a million here.
    const whole = major >= 1e4 ? Math.trunc(n / 10 ** exp) * 10 ** exp : minor;
    return formatPlain(whole, currency);
  }

  const prefix = n < 0 ? '-' : '';
  const [value, suffix] = major >= 1e9 ? [major / 1e9, 'B'] : [major / 1e6, 'M'];
  // One decimal up to 100, none above it: "847M" is no less useful than
  // "847,3M" and is four characters shorter.
  const text = value >= 100 ? String(Math.round(value))
    : String(Math.round(value * 10) / 10).replace('.', ',');
  return `${prefix}${text}${suffix}`;
}

/** For a square of the calendar on a phone, which holds about five characters: "288k". */
export function formatTiny(minor, currency) {
  const major = Math.abs(Number(minor || 0)) / 10 ** exponent(currency);
  if (major < 1e4 || major >= 999500) return formatCompact(minor, currency);
  return `${Number(minor) < 0 ? '-' : ''}${Math.round(major / 1000)}k`;
}
