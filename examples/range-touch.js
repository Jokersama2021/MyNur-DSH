// SPDX-License-Identifier: Apache-2.0
// Holding Enter must not repeat a download, undo a toggle, or activate
// the cancel button that just received focus inside a new dialog.
document.addEventListener('keydown', event => {
  if (event.repeat && event.key === 'Enter' && event.target instanceof HTMLButtonElement) {
    event.preventDefault();
  }
});

// A native range can fire input on the first touch, before the browser knows
// whether the user will tap, scroll vertically or zoom. Keep gestures local
// to the control. Preview only horizontal motion and commit once on release.
function bindRangeTouch(control, current, beginPreview) {
  let gesture;
  function cancel() {
    if (!gesture || gesture.cancelled) return;
    gesture.cancelled = true;
    gesture.preview?.cancel();
    control.value = current();
  }
  document.addEventListener('touchstart', event => {
    if (gesture) return cancel();
    if (event.target !== control) return;
    const {clientX:x, clientY:y, identifier} = event.changedTouches[0];
    gesture = {x, y, identifier, cancelled:event.touches.length !== 1};
  }, {capture:true, passive:true});

  control.addEventListener('touchmove', event => {
    if (!gesture || gesture.cancelled || gesture.horizontal) return;
    if (event.touches.length !== 1) return cancel();
    const dx = Math.abs(event.touches[0].clientX - gesture.x);
    const dy = Math.abs(event.touches[0].clientY - gesture.y);
    if (Math.max(dx, dy) < 8) return;
    if (dy >= dx) return cancel();
    gesture.horizontal = true;
  }, {passive:true});

  control.addEventListener('input', event => {
    if (!gesture) return;
    event.stopImmediatePropagation();
    gesture.pending = control.valueAsNumber;
    if (gesture.cancelled || !gesture.horizontal) {
      control.value = current();
      return;
    }
    gesture.preview ??= beginPreview();
    gesture.preview.show(gesture.pending);
  }, true);
  control.addEventListener('change', event => {
    if (!gesture) return;
    event.stopImmediatePropagation();
    gesture.earlyChange = true;
  }, true);

  function finish(event) {
    if (!gesture || !Array.from(event.changedTouches).some(t => t.identifier === gesture.identifier)) return;
    if (event.type === 'touchcancel') cancel();
    const last = gesture;
    gesture = null;
    if (last.cancelled || last.pending === undefined) return;
    control.value = last.pending;
    control.dispatchEvent(new Event('input', {bubbles:true}));
    if (last.earlyChange) control.dispatchEvent(new Event('change', {bubbles:true}));
  }
  control.addEventListener('pointercancel', cancel);
  control.addEventListener('touchcancel', finish);
  control.addEventListener('touchend', finish);
  // Keyboard navigation during a mouse drag can switch the page's active
  // draft, question or scene. The thumb can still own native mouse capture
  // even when the input reports no pointer capture. Release it on handoff.
  return function cancelInteraction() {
    cancel();
    if (!control.disabled && control.matches?.(':active')) {
      const focused = document.activeElement === control;
      control.disabled = true;
      control.disabled = false;
      if (focused) control.focus({preventScroll:true});
    }
  };
}
