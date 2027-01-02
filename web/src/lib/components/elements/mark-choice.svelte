<script lang="ts">
	import { onMount } from 'svelte';
	import { favoriteTypes } from '$lib/constants/favorites';
	import { configStore } from '$lib/stores/config.store';
	import { folderToMark, markChoice, type DeleteEntry, type MarkChoice } from '$lib/stores/viewer.store';
	import MarkMenu from '../gallery-page/mark-menu.svelte';

	// The list of types that holding the symbol for favorites, the right button or a finger on the picture opens. That is still held then: letting go
	// on a type chooses it, and resting on one is for the folder.

	let { at, mark, photo, video, onchoose, heldOn, deletes = [] }: MarkChoice = $props();

	const REST_MS = 2000; // like holding one, see holdButton
	const NEAR = 10; // in pixels, around the symbol
	const GAP = 8; // in pixels, around it
	let dialog: HTMLDialogElement;
	let place = $state('');
	let deletesFirst = $state(false); // so that they aren't the nearest ones to the mouse

	const close = () => ($markChoice = undefined);

	function choose(type: string) {
		const chosen = type !== mark && onchoose; // closing takes these away
		close();
		if (chosen) chosen(type);
	}

	function forFolder(type: string) {
		$folderToMark = { photo: photo!, type, video };
		close();
	}

	function remove(entry: DeleteEntry, action: (() => void) | undefined = entry.action) {
		close();
		action?.();
	}

	let pointed: HTMLElement | undefined; // the entry that it is over
	let restTimer: number | undefined;
	let pointedAt = 0;
	const NO_CLICK_MS = 500; // letting go later deletes nothing if the entry is filling for the folder, like the trash can

	function point(row: HTMLElement | undefined) {
		if (row === pointed) return;
		window.clearTimeout(restTimer);
		pointed?.classList.remove('pointed', 'held-down');
		pointed = row;
		pointedAt = performance.now();
		row?.classList.add('pointed');
		const entry = row?.dataset.delete ? deletes[Number(row.dataset.delete)] : undefined;
		if (!row || !photo || (entry && !entry.onhold)) return;
		row.classList.add('held-down'); // it fills
		restTimer = window.setTimeout(() => {
			letGo();
			if (entry) remove(entry, entry.onhold);
			else forFolder(row.dataset.mark!);
		}, REST_MS);
	}

	// A finger that is down still belongs to what it has pressed, so the events don't tell what it is over
	const under = ({ clientX, clientY }: MouseEvent) => document.elementFromPoint(clientX, clientY);

	function onMove(event: PointerEvent) {
		if (!event.isPrimary) return; // another finger
		if (event.pointerType !== 'touch' && !event.buttons) return onEnd(event); // it was let go outside of the window
		point(under(event)?.closest<HTMLElement>('#mark-choice :is([data-mark], [data-delete])') ?? undefined);
	}

	function onEnd(event: MouseEvent) {
		if (event.type === 'mouseup' && event.button !== (heldOn === 'picture' ? 2 : 0)) return;
		if (event instanceof PointerEvent && !event.isPrimary) return;
		const row = pointed;
		const rested = performance.now() - pointedAt > NO_CLICK_MS;
		letGo();
		endedAt = performance.now();
		if (event.type === 'pointercancel') return;
		if (row?.dataset.delete) {
			const entry = deletes[Number(row.dataset.delete)];
			return entry.onhold && rested ? close() : remove(entry);
		}
		if (row) return choose(row.dataset.mark!);
		const { clientX: x, clientY: y } = event;
		const onSymbol = x > at.left - NEAR && x < at.right + NEAR && y > at.top - NEAR && y < at.bottom + NEAR;
		const target = under(event);
		const inList = target !== dialog && dialog.contains(target);
		// It stays for a click if the symbol was let go at once
		if (heldOn === 'picture' || !(onSymbol || inList)) close();
	}

	// Some browsers send a click after a long touch too, which must not close the list or press something in it
	const CLICK_MS = 400;
	let endedAt = -Infinity;
	function onClickFirst(event: MouseEvent) {
		if (heldOn === 'finger' && event.detail && performance.now() - endedAt < CLICK_MS) event.stopPropagation();
	}

	function letGo() {
		point(undefined);
		for (const [name, listener] of whileHeld) window.removeEventListener(name, listener, true);
	}

	const whileHeld = [
		['pointermove', onMove],
		['pointerup', onEnd],
		['mouseup', onEnd], // of one of two buttons, which sends no pointerup
		['pointercancel', onEnd],
		['touchmove', (event) => event.cancelable && event.preventDefault()] // or the gallery would scroll
	] as [string, (event: Event) => void][];

	onMount(() => {
		for (const [name, listener] of whileHeld) window.addEventListener(name, listener, { capture: true, passive: false });
		dialog.showModal();
		const { offsetWidth: width, offsetHeight: height } = dialog;
		const { innerWidth, innerHeight } = window;
		// Below it, or above it if there is no room, or else beside it. It must not be on it, or letting go would choose something.
		const below = at.bottom + GAP;
		const above = at.top - GAP - height;
		const fits = { below: below + height + GAP <= innerHeight, above: above >= GAP };
		const isAbove = fits.above && (heldOn === 'finger' || !fits.below); // the hand is below a finger
		const top = isAbove ? above : fits.below ? below : Math.max(GAP, innerHeight - height - GAP);
		const beside = !isAbove && !fits.below;
		deletesFirst = isAbove || (beside && at.top > innerHeight / 2);
		const right = at.right + GAP;
		const wanted = !beside ? at.left + at.width / 2 - width / 2 : right + width + GAP <= innerWidth ? right : at.left - GAP - width;
		const left = Math.max(GAP, Math.min(innerWidth - width - GAP, wanted));
		place = `left: ${left}px; top: ${top}px`;
		return letGo;
	});
</script>

<svelte:window onresize={close} />

<!-- A click beside it only closes it -->
<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
<dialog
	bind:this={dialog}
	id="mark-choice"
	data-quick-settings
	aria-label="Categories"
	style={place}
	onclickcapture={onClickFirst}
	onclick={(event) => event.target === dialog && close()}
	oncancel={(event) => {
		event.preventDefault();
		close();
	}}
>
	<MarkMenu
		types={favoriteTypes($configStore)}
		current={mark}
		alone
		onchoose={choose}
		{deletes}
		{deletesFirst}
		ondelete={(entry) => remove(entry)}
		onholddelete={(entry) => remove(entry, entry.onhold)}
		onhold={photo ? forFolder : undefined}
	/>
</dialog>

<style>
	dialog {
		position: fixed;
		margin: 0;
		padding: 0;
		max-width: calc(100vw - 1rem);
		max-height: calc(100dvh - 1rem);
		overflow: visible;
		border-radius: 0.75rem;
		background: none;
	}
	dialog::backdrop {
		background: none;
	}
</style>
