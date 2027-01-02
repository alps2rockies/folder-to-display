import { mount, unmount } from 'svelte';
import HoldRing from '$lib/components/elements/hold-ring.svelte';

const HOLD_MS = 2000;
const CLICK_MS = 500; // a press that takes longer is not a click anymore
const MOST_MOVE = 10; // of a finger, in pixels

export interface Hold {
	/** That fills the button meanwhile, and the ring around a finger */
	color?: string;
	/** It opens a list, which comes sooner and without any color */
	opens?: boolean;
	/** With a mouse, holding it is an ordinary click */
	notMouse?: boolean;
	/** After the 2 seconds, while the button is still held down */
	onhold: () => void;
	/** What it is for, such as the id of a photo. The hold ends when this changes. */
	of?: string;
}

/**
 * Something else for a button that is held down, with a mouse or one finger. A click still does what it always does, and
 * letting go between that and the end of the hold does nothing. The color shows behind the symbol, see app.css.
 */
export function holdButton(button: HTMLElement, hold: Hold | undefined) {
	let timer: number | undefined;
	let downAt = -Infinity;
	let from: { id: number; touch: boolean; x: number; y: number } | undefined; // while it is held
	let held = false; // by a finger that may still be down
	let spoiled = false; // this press is not a click anymore
	let ring: Record<string, unknown> | undefined;

	function onDown(event: PointerEvent) {
		stop();
		spoiled = held = false;
		const ordinary = !!hold?.notMouse && event.pointerType === 'mouse';
		downAt = ordinary ? Infinity : performance.now();
		// Control and a click is a right click on a Mac. With Shift too, it turns the shield off.
		if (!hold || ordinary || event.button || !event.isPrimary || event.ctrlKey) return;
		const { clientX: x, clientY: y } = event;
		from = { id: event.pointerId, touch: event.pointerType === 'touch', x, y };
		if (hold.color) {
			button.style.setProperty('--hold-color', hold.color);
			button.classList.add('held-down');
			// An open dialog is above everything that isn't in it
			const target = button.closest('dialog') ?? document.body;
			if (from.touch) ring = mount(HoldRing, { target, props: { x, y, color: hold.color } });
		}
		timer = window.setTimeout(() => {
			held = from?.touch ?? false;
			stop();
			ignoreClick();
			hold?.onhold();
		}, hold.opens ? CLICK_MS : HOLD_MS);
		for (const [name, listener] of whileHeld) window.addEventListener(name, listener, true);
	}

	function stop() {
		window.clearTimeout(timer);
		from = undefined;
		button.classList.remove('held-down');
		if (ring) unmount(ring);
		ring = undefined;
		for (const [name, listener] of whileHeld) window.removeEventListener(name, listener, true);
	}

	function spoil() {
		spoiled = true;
		stop();
	}

	const whileHeld = [
		['pointerup', stop],
		['mouseup', stop], // of one of two buttons, which sends no pointerup
		['pointercancel', spoil],
		['blur', (event) => event.target === window && spoil()],
		['pointerdown', (event) => (event as PointerEvent).pointerId !== from?.id && spoil()], // a second finger
		[
			'pointermove',
			(event) => {
				const { pointerId, clientX, clientY } = event as PointerEvent;
				if (from?.touch && pointerId === from.id && Math.hypot(clientX - from.x, clientY - from.y) > MOST_MOVE) spoil();
			}
		]
	] as [string, (event: Event) => void][];

	// Before the button's own listener
	function onClick(event: MouseEvent) {
		if (!hold || !event.detail) return; // 0 is a key
		if (spoiled || performance.now() - downAt > CLICK_MS) event.stopPropagation();
	}

	// The browser's own menu would end the hold
	function onContextMenu(event: MouseEvent) {
		if (from?.touch || held) event.preventDefault();
	}

	button.classList.add('hold-button');
	button.addEventListener('pointerdown', onDown);
	button.addEventListener('click', onClick, true);
	button.addEventListener('contextmenu', onContextMenu);
	return {
		update(now: Hold | undefined) {
			if (from && now?.of !== hold?.of) spoil();
			hold = now;
		},
		destroy() {
			stop();
			button.removeEventListener('pointerdown', onDown);
			button.removeEventListener('click', onClick, true);
			button.removeEventListener('contextmenu', onContextMenu);
		}
	};
}

// The button or finger is still down when the question opens under it. Letting go must not press anything there.
function ignoreClick() {
	const ignore = (event: MouseEvent) => {
		if (!event.detail) return;
		event.stopPropagation();
		event.preventDefault();
	};
	window.addEventListener('click', ignore, true);
	window.addEventListener('pointerdown', () => window.removeEventListener('click', ignore, true), { capture: true, once: true });
}
