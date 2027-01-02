import { mdiMovieOpenOutline, mdiPlayBoxMultipleOutline } from '@mdi/js';
import { photoFolders, pictureWall } from '$lib/constants/icons';
import { goBackTo, settled } from '$lib/hooks/galleryHistory';
import { configStore } from '$lib/stores/config.store';
import { galleryOpen, videosOpen, wallOpen } from '$lib/stores/viewer.store';
import { derived, get } from 'svelte/store';

export type Mode = 'wall' | 'slideshow' | 'gallery' | 'videos';

const allModes: { mode: Mode; text: string; icon: string }[] = [
	{ mode: 'wall', text: 'Picture Wall', icon: pictureWall },
	{ mode: 'slideshow', text: 'Slideshow', icon: mdiPlayBoxMultipleOutline },
	{ mode: 'gallery', text: 'Photo Folders', icon: photoFolders },
	{ mode: 'videos', text: 'Video Folders', icon: mdiMovieOpenOutline }
];

/** The one on screen, also behind a large photo or video. The gallery can be open over the wall, after a search. */
export const currentMode = derived([galleryOpen, videosOpen, wallOpen], ([gallery, videos, wall]): Mode =>
	gallery ? (videos ? 'videos' : 'gallery') : wall ? 'wall' : 'slideshow'
);

/** In the order of their buttons. The videos only if there are folders of them. */
export const modes = derived([configStore, currentMode], ([config, current]) =>
	allModes.filter(({ mode }) => mode !== 'videos' || config.hasVideos || current === 'videos')
);

let wanted: Mode | undefined; // the last one, if several are chosen quickly

/** Opens another mode. A gallery starts at its top. */
export async function openMode(mode: Mode) {
	wanted = mode;
	if (mode === get(currentMode)) return;
	if (mode === 'wall' || mode === 'slideshow') {
		wallOpen.set(mode === 'wall');
		galleryOpen.set(false);
		return;
	}
	// The history has to be back where it began before the gallery adds to it again
	await (get(galleryOpen) ? goBackTo(1) : settled());
	if (wanted !== mode) return;
	wallOpen.set(false);
	videosOpen.set(mode === 'videos');
	galleryOpen.set(true);
}
