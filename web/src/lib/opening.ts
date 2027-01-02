import { openMode, type Mode } from '$lib/modes';
import { playSplash } from '$lib/splash';
import { galleryOpen, wallOpen } from '$lib/stores/viewer.store';
import { get, writable } from 'svelte/store';

/** The mode that opens by itself after the opening animation. The buttons above it can choose another one until then. */
export const opening = writable<Mode | undefined>(undefined);

/** Whether those buttons show, so that the ones at the top right don't */
export const openingShown = writable(false);

const LEFT_MS = 1000; // after the mouse has left the buttons, so that it can slip off them
const STILL_MS = 10000; // the longest wait for a mouse that just lies there
const TAPPED_MS = 3000; // after a tap on the shield, to choose a mode or tap it again

let held = false; // nothing opens by itself while the mouse is on the buttons
let slideshowChosen = false;
let releaseTimer: number | undefined;
let waiting: (() => void)[] = [];

function release() {
	window.clearTimeout(releaseTimer);
	held = false;
	waiting.forEach((goOn) => goOn());
	waiting = [];
}

/** At each movement of the mouse on the buttons, and when the shield is pressed */
export function holdOpening(tapped = false) {
	if (!get(opening) || slideshowChosen) return;
	held = true;
	window.clearTimeout(releaseTimer);
	releaseTimer = window.setTimeout(release, tapped ? TAPPED_MS : STILL_MS);
}

/** Once it has left them */
export function leaveOpening() {
	if (!held) return;
	window.clearTimeout(releaseTimer);
	releaseTimer = window.setTimeout(release, LEFT_MS);
}

/** Resolves when the animation has ended and the buttons above it aren't in use */
export async function openingDone() {
	await playSplash();
	while (held) await new Promise<void>((resolve) => waiting.push(resolve));
}

export function endOpening() {
	opening.set(undefined);
	release();
}

/** Called once, before the page is drawn. All but the slideshow open after the animation, over the slideshow, which waits. */
export function openView(view: Mode = 'slideshow') {
	opening.set(view);
	// However it was opened
	galleryOpen.subscribe((open) => open && endOpening());
	wallOpen.subscribe((open) => open && endOpening());
	// Before the first photos, which wait for the animation too, so that none of them shows for a moment
	if (view !== 'slideshow')
		openingDone().then(() => {
			const mode = get(opening);
			if (mode && mode !== 'slideshow') openMode(mode);
		});
}

let videosGone = false;

/** The shield can take the videos away, and bring them back. The slideshow opens instead of them. */
export function checkOpening(hasVideos: boolean) {
	const mode = get(opening);
	if (!hasVideos && mode === 'videos') {
		videosGone = true;
		opening.set('slideshow');
	} else if (hasVideos && videosGone) {
		videosGone = false;
		if (mode === 'slideshow' && !slideshowChosen) opening.set('videos');
	}
}

/** Goes directly to one of them. The slideshow starts as soon as its first photos are there. */
export function chooseOpening(mode: Mode) {
	if (mode !== 'slideshow') return openMode(mode);
	opening.set(mode);
	slideshowChosen = true;
	release();
}
