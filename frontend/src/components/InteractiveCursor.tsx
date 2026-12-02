import { useEffect, useRef } from 'react';

const interactiveSelector = 'a[data-cursor], button[data-cursor]';
const magneticSelector = '[data-magnetic="true"]';

export default function InteractiveCursor() {
  const cursorRef = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const finePointer = window.matchMedia('(hover: hover) and (pointer: fine)');
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    if (!finePointer.matches || reducedMotion.matches) return;

    if (!cursorRef.current) return;

    const pointer = { x: 0, y: 0 };
    const position = { x: 0, y: 0 };
    const magnet = { x: 0, y: 0 };
    const magnetTarget = { x: 0, y: 0 };
    let activeTarget: HTMLElement | null = null;
    let magneticTarget: HTMLElement | null = null;
    let frame = 0;

    function releaseMagnet() {
      if (!magneticTarget) return;
      const released = magneticTarget;
      magneticTarget = null;
      magnetTarget.x = magnetTarget.y = 0;
      released.style.setProperty('--magnet-x', '0px');
      released.style.setProperty('--magnet-y', '0px');
      released.classList.add('magnetic-releasing');
      released.addEventListener('transitionend', () => {
        released.classList.remove('magnetic-releasing');
        released.style.removeProperty('--magnet-x');
        released.style.removeProperty('--magnet-y');
      }, { once: true });
    }

    function schedule() {
      if (!frame) frame = window.requestAnimationFrame(update);
    }

    function update() {
      const cursor = cursorRef.current;
      if (!cursor) return;
      frame = 0;
      position.x += (pointer.x - position.x) * 0.36;
      position.y += (pointer.y - position.y) * 0.36;
      magnet.x += (magnetTarget.x - magnet.x) * 0.2;
      magnet.y += (magnetTarget.y - magnet.y) * 0.2;

      cursor.style.transform = `translate3d(${position.x}px, ${position.y}px, 0)`;
      if (magneticTarget) {
        magneticTarget.style.setProperty('--magnet-x', `${magnet.x}px`);
        magneticTarget.style.setProperty('--magnet-y', `${magnet.y}px`);
      }

      const pointerCaughtUp = Math.abs(pointer.x - position.x) < 0.25
        && Math.abs(pointer.y - position.y) < 0.25;
      const magnetCaughtUp = Math.abs(magnetTarget.x - magnet.x) < 0.25
        && Math.abs(magnetTarget.y - magnet.y) < 0.25;
      if (pointerCaughtUp && magnetCaughtUp) {
        position.x = pointer.x;
        position.y = pointer.y;
        magnet.x = magnetTarget.x;
        magnet.y = magnetTarget.y;
        cursor.style.transform = `translate3d(${position.x}px, ${position.y}px, 0)`;
        if (magneticTarget) {
          magneticTarget.style.setProperty('--magnet-x', `${magnet.x}px`);
          magneticTarget.style.setProperty('--magnet-y', `${magnet.y}px`);
        }
        return;
      }
      schedule();
    }

    function onPointerMove(event: PointerEvent) {
      pointer.x = event.clientX;
      pointer.y = event.clientY;
      if (magneticTarget) {
        const bounds = magneticTarget.getBoundingClientRect();
        magnetTarget.x = (pointer.x - (bounds.left + bounds.width / 2)) * 0.25;
        magnetTarget.y = (pointer.y - (bounds.top + bounds.height / 2)) * 0.25;
      }
      schedule();
    }

    function onPointerOver(event: PointerEvent) {
      const target = event.target instanceof Element
        ? event.target.closest<HTMLElement>(interactiveSelector)
        : null;
      if (!target || target === activeTarget) return;
      const cursor = cursorRef.current;
      if (!cursor) return;
      pointer.x = event.clientX;
      pointer.y = event.clientY;
      if (magneticTarget && magneticTarget !== target) releaseMagnet();
      activeTarget = target;
      cursor.dataset.state = target.dataset.cursor || 'view';
      document.body.classList.add('has-interactive-cursor');

      magneticTarget = target.matches(magneticSelector) ? target : null;
      magnetTarget.x = magnetTarget.y = 0;
      if (magneticTarget) {
        const bounds = magneticTarget.getBoundingClientRect();
        magnetTarget.x = (pointer.x - (bounds.left + bounds.width / 2)) * 0.25;
        magnetTarget.y = (pointer.y - (bounds.top + bounds.height / 2)) * 0.25;
      }
      schedule();
    }

    function onPointerOut(event: PointerEvent) {
      if (!activeTarget) return;
      const cursor = cursorRef.current;
      if (!cursor) return;
      const next = event.relatedTarget instanceof Element
        ? event.relatedTarget.closest<HTMLElement>(interactiveSelector)
        : null;
      if (next === activeTarget) return;
      activeTarget = null;
      cursor.dataset.state = 'idle';
      document.body.classList.remove('has-interactive-cursor');
      releaseMagnet();
      schedule();
    }

    document.addEventListener('pointermove', onPointerMove);
    document.addEventListener('pointerover', onPointerOver);
    document.addEventListener('pointerout', onPointerOut);
    return () => {
      document.removeEventListener('pointermove', onPointerMove);
      document.removeEventListener('pointerover', onPointerOver);
      document.removeEventListener('pointerout', onPointerOut);
      document.body.classList.remove('has-interactive-cursor');
      if (frame) window.cancelAnimationFrame(frame);
      document.querySelectorAll<HTMLElement>('.magnetic-releasing').forEach((element) => {
        element.classList.remove('magnetic-releasing');
        element.style.removeProperty('--magnet-x');
        element.style.removeProperty('--magnet-y');
      });
      if (magneticTarget) {
        magneticTarget.style.removeProperty('--magnet-x');
        magneticTarget.style.removeProperty('--magnet-y');
      }
    };
  }, []);

  return (
    <span className="interactive-cursor" aria-hidden="true">
      <span ref={cursorRef} className="interactive-cursor-dot" data-state="idle" />
    </span>
  );
}
