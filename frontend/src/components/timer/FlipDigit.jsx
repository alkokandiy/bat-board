import React, { useEffect, useRef, useState } from 'react';

// A split-flap digit in real CSS 3D.
//
// Anatomy (as in a mechanical flip clock): two static half-cards, and one
// two-faced flap hinged on the centre seam. The flap's front face carries the
// old digit's top half; as it rotates down 180° its back face carries the new
// digit's bottom half. Lighting is faked by darkening faces as they turn away
// from the light and by shadows cast on the cards beneath.
//
// The cards are MACHINED METAL, not flat panels. The first version used a
// two-stop navy gradient, which reads as a coloured rectangle rather than as
// a thing with a surface. Metal is three cues, and all three are cheap:
//
//   1. a specular band that moves across a curved face, not a linear fade;
//   2. brushed striations, fine and anisotropic, so the light catches a grain;
//   3. a bevel — one bright rim lit from above, one dark rim below it.
//
// Greys are cool and desaturated. A metal with a hue in it reads as plastic.

export const FLIP_MS = 560;
const W = 84;
const H = 116;
const HALF = H / 2;

// The grain. Sub-pixel lines at this scale, so it reads as a sheen rather
// than as stripes, and it costs one gradient instead of a texture.
const BRUSH =
  'repeating-linear-gradient(0deg,' +
  ' rgba(255,255,255,0.045) 0px, rgba(255,255,255,0.045) 1px,' +
  ' rgba(0,0,0,0.05) 1px, rgba(0,0,0,0.05) 2px)';

// Lit from above and in front. The upper card catches the light across its
// top third and falls away; the lower card is in its own shadow near the
// seam and picks the light back up at the bottom edge, which is what a
// curved steel plate actually does.
const FACE_TOP =
  'linear-gradient(176deg,' +
  ' #6c7689 0%, #59637a 14%, #434c61 38%, #333b4d 68%, #272e3d 100%)';
const FACE_BOTTOM =
  'linear-gradient(176deg,' +
  ' #1d2432 0%, #28303f 26%, #39414f 62%, #4b5466 88%, #3b4354 100%)';

const digitStyle = {
  position: 'absolute',
  left: 0,
  width: W,
  height: H,
  lineHeight: `${H}px`,
  textAlign: 'center',
  // Bebas Neue is actually loaded; the old stack named a font this app
  // stopped downloading in phase 41, so every digit silently fell back to
  // whatever monospace the device had — which on iOS is Courier.
  fontFamily: "'Bebas Neue', 'Oswald', 'Impact', sans-serif",
  fontSize: 96,
  letterSpacing: '0.02em',
  color: 'var(--yellow-core)',
  // Stamped rather than printed: a dark cut under the glyph and a hairline
  // of light above it, so the number sits IN the plate.
  textShadow: [
    '0 1px 0 rgba(255,255,255,0.22)',
    '0 -1px 1px rgba(0,0,0,0.75)',
    '0 0 22px rgba(255,215,0,0.22)',
  ].join(', '),
  userSelect: 'none',
};

// One half of a card: `top` shows the upper half of the digit, else the lower.
function Half({ digit, top, style, children }) {
  return (
    <div
      style={{
        position: 'absolute',
        left: 0,
        width: W,
        height: HALF,
        top: top ? 0 : HALF,
        overflow: 'hidden',
        borderRadius: top ? '8px 8px 1px 1px' : '1px 1px 8px 8px',
        backgroundImage: `${BRUSH}, ${top ? FACE_TOP : FACE_BOTTOM}`,
        // The bevel. A lit edge away from the seam, a dark one against it:
        // reversed between the halves, because they are two plates meeting,
        // not one rectangle with a line drawn across it.
        boxShadow: top
          ? ('inset 0 1px 0 rgba(255,255,255,0.30),'
             + ' inset 1px 0 0 rgba(255,255,255,0.07),'
             + ' inset -1px 0 0 rgba(0,0,0,0.45),'
             + ' inset 0 -2px 3px rgba(0,0,0,0.55)')
          : ('inset 0 -1px 0 rgba(255,255,255,0.14),'
             + ' inset 1px 0 0 rgba(255,255,255,0.05),'
             + ' inset -1px 0 0 rgba(0,0,0,0.45),'
             + ' inset 0 2px 4px rgba(0,0,0,0.65)'),
        ...style,
      }}
    >
      <div style={{ ...digitStyle, top: top ? 0 : -HALF }}>{digit}</div>
      {children}
    </div>
  );
}

const shade = (animation) => ({
  position: 'absolute',
  inset: 0,
  background: '#000',
  opacity: 0,
  pointerEvents: 'none',
  animation,
});

function prefersReducedMotion() {
  try {
    return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
  } catch {
    return false;
  }
}

export default function FlipDigit({ digit }) {
  const [shown, setShown] = useState(digit); // the digit the card has settled on
  const [flip, setFlip] = useState(null); // { from, to } while a flap is in the air
  const timer = useRef(null);

  // Start the next flip once the card is idle. If the value changed again
  // mid-flip, the card finishes the current flap and then flips to the latest
  // value, so it always settles on the final digit.
  useEffect(() => {
    if (flip || digit === shown) return;
    if (prefersReducedMotion()) {
      setShown(digit);
      return;
    }
    setFlip({ from: shown, to: digit });
    timer.current = setTimeout(() => {
      setShown(digit);
      setFlip(null);
    }, FLIP_MS + 20);
  }, [digit, shown, flip]);

  useEffect(() => () => clearTimeout(timer.current), []);

  const top = flip ? flip.to : shown;
  const bottom = flip ? flip.from : shown;
  const ms = `${FLIP_MS}ms`;

  return (
    <div
      data-testid="flip-digit"
      data-digit={shown}
      className="relative select-none"
      style={{
        width: W,
        height: H,
        borderRadius: 10,
        perspective: 560,
        // The housing the cards sit in: a dark machined frame with a lit
        // top edge, so the plates read as recessed into something.
        background: 'linear-gradient(180deg, #11151d 0%, #070a10 100%)',
        padding: 0,
        boxShadow: [
          'inset 0 1px 0 rgba(255,255,255,0.10)',
          'inset 0 -1px 0 rgba(0,0,0,0.9)',
          '0 0 0 1px rgba(148,163,184,0.16)',
          '0 0 0 2px rgba(0,0,0,0.6)',
          '0 26px 38px -12px rgba(0,0,0,0.85)',
          '0 6px 10px rgba(0,0,0,0.55)',
        ].join(', '),
      }}
    >
      {/* Static cards: the new digit on top, the old one underneath until the flap lands */}
      <Half digit={top} top>
        {flip && <div style={shade(`flipShadeTop ${ms} ease-in-out forwards`)} />}
      </Half>
      <Half digit={bottom}>
        {flip && <div style={shade(`flipShadeBottom ${ms} ease-in-out forwards`)} />}
      </Half>

      {/* The flap */}
      {flip && (
        <div
          style={{
            position: 'absolute',
            top: 0,
            left: 0,
            width: W,
            height: HALF,
            transformOrigin: '50% 100%',
            transformStyle: 'preserve-3d',
            animation: `flipFlap ${ms} cubic-bezier(0.45, 0, 0.7, 1) forwards`,
            zIndex: 5,
          }}
        >
          {/* Front: old digit, top half */}
          <Half digit={flip.from} top style={{ backfaceVisibility: 'hidden' }}>
            <div style={shade(`flipShadeFront ${ms} ease-in forwards`)} />
          </Half>
          {/* Back: new digit, bottom half, pre-rotated so it reads right-way-up when landed */}
          <div
            style={{
              position: 'absolute',
              inset: 0,
              transform: 'rotateX(180deg)',
              backfaceVisibility: 'hidden',
            }}
          >
            <Half digit={flip.to} style={{ top: 0 }}>
              <div style={shade(`flipShadeBack ${ms} ease-out forwards`)} />
            </Half>
          </div>
        </div>
      )}

      {/* Centre seam: a machined gap, dark with a lit lower lip */}
      <div
        aria-hidden
        style={{
          position: 'absolute',
          top: HALF - 2,
          left: 0,
          right: 0,
          height: 4,
          background:
            'linear-gradient(180deg, rgba(0,0,0,0.85) 0%, #020306 50%,'
            + ' rgba(255,255,255,0.10) 100%)',
          zIndex: 8,
          pointerEvents: 'none',
        }}
      />
      {/* Hinge pins: steel, lit from the same direction as everything else */}
      {[-5, W - 5].map((x) => (
        <div
          key={x}
          aria-hidden
          style={{
            position: 'absolute',
            top: HALF - 5,
            left: x,
            width: 10,
            height: 10,
            borderRadius: '50%',
            background:
              'radial-gradient(circle at 34% 26%, #c3ccdb 0%, #8c97ab 28%,'
              + ' #525c70 60%, #1b2130 100%)',
            boxShadow: '0 1px 2px rgba(0,0,0,0.8), inset 0 0 2px rgba(0,0,0,0.5)',
            zIndex: 9,
            pointerEvents: 'none',
          }}
        />
      ))}

      {/* Glass over the whole unit: one specular streak, angled */}
      <div
        aria-hidden
        style={{
          position: 'absolute',
          inset: 0,
          borderRadius: 10,
          background:
            'linear-gradient(152deg, rgba(255,255,255,0.11) 0%,'
            + ' rgba(255,255,255,0.03) 22%, rgba(255,255,255,0) 44%,'
            + ' rgba(0,0,0,0.18) 100%)',
          zIndex: 10,
          pointerEvents: 'none',
        }}
      />
    </div>
  );
}
