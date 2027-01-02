import { pushState, replaceState } from '$app/navigation';
import { page } from '$app/state';
import { adminOpen, chosenAt, chosenFound, folderViewOpen, galleryOpen, videosOpen, viewedPhoto, viewedVideo, wallOpen } from '$lib/stores/viewer.store';
import { derived, get } from 'svelte/store';

/*
 * Each folder of the gallery on the way to the one that is open has an entry in the history of the
 * browser, and so does a photo that is open there. So all ways to go back lead one step up: the button
 * of the browser, the one on a mouse, and the gesture on Android. At the top, they stay there.
 * What was chosen from the list of names has an entry over the slideshow too, and so does a photo of the Picture Wall.
 * The folder view of a photo has one too. Going back from it leads to the photo, which then gets its own again.
 * So does a photo that was chosen there.
 */
export interface Step {
	id: string;
	name: string;
}

export interface GalleryState {
	gallery?: number; // entries that belong to the gallery, up to this one
	folder?: string;
	start?: string; // the favorite folder, or the one that a search has found, that the way to it begins with
	trail?: Step[]; // the way to that search, which is the last one of them
	photo?: boolean; // or a video
	admin?: boolean; // the admin page is over all that
}

export const galleryState = () => page.state as GalleryState;

const POP_MS = 500; // the longest wait for the browser
let steps: Promise<unknown> = Promise.resolve(); // one at a time, because the browser goes back a little later

const inTurn = (step: () => unknown) => (steps = steps.then(step));

export const push = (state: GalleryState, address = '') =>
	inTurn(() => pushState(address, { gallery: (galleryState().gallery ?? 0) + 1, ...state } as App.PageState));

const pop = (entries: number) => (entries < 1 ? undefined : travel(-entries));

function travel(entries: number) {
	return new Promise((resolve) => {
		window.addEventListener('popstate', () => window.setTimeout(resolve), { once: true });
		window.setTimeout(resolve, POP_MS);
		history.go(entries);
	});
}

/** Once all steps so far are done, such as the one back from a video that was closed */
export const settled = () => inTurn(() => {});

/** Makes this the entry with that number, in place of the one that has it and those after it */
export const putAt = (entry: number, state: GalleryState) =>
	inTurn(async () => {
		const before = (galleryState().gallery ?? 0) - entry;
		const next = { gallery: entry, ...state } as App.PageState;
		if (!before) return replaceState('', next);
		await pop(before + 1);
		pushState('', next);
	});

export const goBackTo = (entry: number) => inTurn(() => pop((galleryState().gallery ?? 0) - entry));

/** Undoes a step back that has left the first entry of the gallery. A new entry could be skipped by the browser. */
export const stayInGallery = () => inTurn(() => (galleryState().gallery ? undefined : travel(1)));

/** Opens the admin page over everything else. With its address, so that it stays when the page is loaded again. */
export async function openAdminPage() {
	await settled();
	if (get(adminOpen)) return;
	const { folder, start, trail, photo } = galleryState();
	adminOpen.set(true);
	return push({ folder, start, trail, photo, admin: true }, '/admin#this-screen');
}

export const stepForward = () => inTurn(() => travel(1));

/** Calls it after each step back or forward, once the new state is known */
export function onStep(action: () => void) {
	const listener = () => window.setTimeout(action);
	window.addEventListener('popstate', listener);
	return () => window.removeEventListener('popstate', listener);
}

const isViewing = () => !!(get(viewedPhoto) ?? get(viewedVideo));

/** When something that was chosen from the list of names is closed, what was open before comes back */
function returnFromFound() {
	const chosen = get(chosenFound);
	if (!chosen || isViewing()) return;
	chosenFound.set(undefined);
	chosen.back();
}

function keepPhotoEntry() {
	const { folder, start, trail, photo, gallery = 0 } = galleryState();
	const needed = isViewing() && (get(galleryOpen) || get(wallOpen) || get(folderViewOpen) || !!get(chosenAt) || !!get(chosenFound));
	if (needed && !photo) pushState('', { gallery: gallery + 1, folder, start, trail, photo: true } as App.PageState);
	else if (photo && !needed) return pop(1);
}

/** Keeps the history right however the gallery or a photo in it was opened or closed */
export function followGallery() {
	let wasOpen = false;
	const stops = [
		galleryOpen.subscribe((open) => {
			if (!open) goBackTo(0);
			if (!open && wasOpen) videosOpen.set(false); // it opens with the photos again
			wasOpen = open;
		}),
		derived([viewedPhoto, viewedVideo, folderViewOpen], (viewed) => viewed).subscribe(() => {
			// Once one has made way for another one. Both of them have the same entry then.
			queueMicrotask(returnFromFound);
			inTurn(keepPhotoEntry);
		})
	];
	// The forward button of the browser doesn't open it again
	stops.push(onStep(() => galleryState().admin && !get(adminOpen) && inTurn(() => travel(-1))));
	return () => stops.forEach((stop) => stop());
}
