"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/** Gap kept between the tile and the edges of the panel it floats in. */
const MARGIN = 12;

interface DraggablePipProps {
  children: React.ReactNode;
  /**
   * Hidden with `visibility`, never unmounted.
   *
   * Two reasons, and both have bitten this component's contents before. A <video> here is
   * handed its stream imperatively, exactly once, when the camera is acquired — unmount it
   * and the ref goes null, the stream attaches to nothing, and the tile is black for the
   * rest of the call with no path back. And `visibility` rather than `display:none`
   * because a display:none element has no box, so the drag maths below would measure it as
   * 0x0 and the position it comes back to would be meaningless.
   */
  hidden?: boolean;
  /** Announced to screen readers; also the tooltip. */
  label?: string;
}

/**
 * A picture-in-picture tile that floats inside its nearest positioned ancestor and can be
 * dragged anywhere within it.
 *
 * Deliberately its own component rather than state inside WebRTCRoom: that file returns
 * early before its hooks run, so every hook added to it is another
 * react-hooks/rules-of-hooks error against a known baseline. Keeping the drag state here
 * costs WebRTCRoom nothing, and makes this reusable on the candidate side.
 *
 * Until the tile is first dragged it carries no coordinates at all — it sits on CSS
 * `bottom`/`right`, so the browser keeps it in the corner through every resize, fullscreen
 * toggle and screen-share layout change for free. Coordinates only come into existence at
 * the moment the interviewer takes hold of it, which is also the first moment they could
 * possibly be wrong. That is why there is no measure-on-mount effect here.
 *
 * The parent must be positioned (`relative`), since everything below is measured against
 * `offsetParent`.
 */
export default function DraggablePip({ children, hidden = false, label }: DraggablePipProps) {
  const pipRef = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);
  const dragRef = useRef<{ offsetX: number; offsetY: number } | null>(null);

  const clampInto = useCallback((left: number, top: number) => {
    const pip = pipRef.current;
    const parent = pip?.offsetParent as HTMLElement | null;
    if (!pip || !parent || pip.offsetWidth === 0) return { left, top };
    const maxLeft = Math.max(MARGIN, parent.clientWidth - pip.offsetWidth - MARGIN);
    const maxTop = Math.max(MARGIN, parent.clientHeight - pip.offsetHeight - MARGIN);
    return {
      left: Math.min(Math.max(MARGIN, left), maxLeft),
      top: Math.min(Math.max(MARGIN, top), maxTop),
    };
  }, []);

  // Only matters once the tile has been moved: the panel it floats in changes size for real
  // reasons — the candidate starts sharing and the camera panel narrows to a column, the
  // window resizes, the call goes fullscreen — and a tile parked near the right edge would
  // otherwise end up outside its own panel, clipped and unreachable. While `pos` is null
  // there is nothing to correct, because CSS is holding it in the corner.
  useEffect(() => {
    const parent = pipRef.current?.offsetParent as HTMLElement | null;
    if (!parent || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      setPos((prev) => (prev ? clampInto(prev.left, prev.top) : prev));
    });
    observer.observe(parent);
    return () => observer.disconnect();
  }, [clampInto]);

  function onPointerDown(e: React.PointerEvent<HTMLDivElement>) {
    const pip = pipRef.current;
    const parent = pip?.offsetParent as HTMLElement | null;
    if (!pip || !parent) return;
    // Capture so the drag survives the pointer leaving the tile — without it, moving the
    // mouse faster than React re-renders drops the drag as soon as the cursor outruns it.
    pip.setPointerCapture(e.pointerId);
    const rect = pip.getBoundingClientRect();
    const prect = parent.getBoundingClientRect();
    // First drag: convert wherever CSS has put it into explicit coordinates, so the tile
    // carries on from exactly where it is rather than jumping.
    if (!pos) setPos({ left: rect.left - prect.left, top: rect.top - prect.top });
    dragRef.current = { offsetX: e.clientX - rect.left, offsetY: e.clientY - rect.top };
  }

  function onPointerMove(e: React.PointerEvent<HTMLDivElement>) {
    const drag = dragRef.current;
    const parent = pipRef.current?.offsetParent as HTMLElement | null;
    if (!drag || !parent) return;
    const prect = parent.getBoundingClientRect();
    setPos(
      clampInto(e.clientX - prect.left - drag.offsetX, e.clientY - prect.top - drag.offsetY)
    );
  }

  function endDrag(e: React.PointerEvent<HTMLDivElement>) {
    dragRef.current = null;
    if (pipRef.current?.hasPointerCapture(e.pointerId)) {
      pipRef.current.releasePointerCapture(e.pointerId);
    }
  }

  return (
    <div
      ref={pipRef}
      role="group"
      aria-label={label}
      title={label}
      draggable={false}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      style={pos ? { left: pos.left, top: pos.top } : { right: MARGIN, bottom: MARGIN }}
      className={`absolute z-20 w-28 h-20 md:w-36 md:h-24 rounded-lg overflow-hidden border border-white/50 shadow-lg bg-black cursor-grab active:cursor-grabbing select-none touch-none ${
        hidden ? "invisible pointer-events-none" : ""
      }`}
    >
      {children}
    </div>
  );
}
