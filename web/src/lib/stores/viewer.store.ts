import type { FolderPlace } from '$lib/constants/folder';
import type { Job } from '$lib/index';
import { derived, writable } from 'svelte/store';

export interface ViewedPhoto {
	id: string;
	src: string; // the copy that is already on screen
	ratio: number; // width divided by height
	from: { left: number; top: number; width: number; height: number }; // where it is on screen
	crop?: string; // its object-position there, if it isn't the middle that shows
	video?: boolean; // one of the Picture Wall, which the player opens
}

// The photo that is open over the slideshow, which waits meanwhile
export const viewedPhoto = writable<ViewedPhoto | undefined>(undefined);

// Whether it is small between all photos of its folder at the moment
export const folderViewOpen = writable(false);

// The photo was chosen there, so a click on it goes back to this place
export const chosenAt = writable<FolderPlace | undefined>(undefined);

// The play button on the large photo was pressed, so it goes on to the next one by itself
export const playingPhotos = writable(false);

// Whether the Picture Wall is open over the slideshow. The gallery can open over both.
export const wallOpen = writable(false);

// The size of its pictures, as in constants/wall. It is saved a moment later. 0 is before it is known.
export const wallSize = writable(0);

// Finds the photo of the wall at a point, while it is open. It is one large image, so the page has no places for them.
export const wallPhotos: { at?: (x: number, y: number, held?: boolean) => ViewedPhoto | undefined } = {};

// Whether the gallery is open over the slideshow
export const galleryOpen = writable(false);

// Whether it shows the videos, which have folders of their own
export const videosOpen = writable(false);

export interface ViewedVideo {
	id: string;
	name: string;
	at?: number; // where it goes on, in seconds
	paused?: boolean; // it only shows that place
}

// The video that is open over the gallery or the slideshow, and whether it plays at the moment
export const viewedVideo = writable<ViewedVideo | undefined>(undefined);
export const videoPlaying = writable(false);

// Where that video is at the moment, while one is open
export const videoPlace: { read?: () => Pick<ViewedVideo, 'at' | 'paused'> } = {};

// Whether the admin page is over everything else, which waits and stays as it is
export const adminOpen = writable(false);

// How often it was closed. What can be done here may have changed there, such as deleting.
export const adminReturns = writable(0);

// The right button was pressed on this photo or video of the slideshow or the wall. Both wait then, until its list and the
// question about deleting it are closed.
export const pictureHeld = writable<ViewedPhoto | undefined>(undefined);

export const slideshowWaits = derived(
	[viewedPhoto, viewedVideo, galleryOpen, wallOpen, adminOpen, pictureHeld],
	([photo, video, gallery, wall, admin, held]) => !!photo || !!video || gallery || wall || admin || !!held
);

// Whether the controls over that video show. On touch screens, the symbol for the filter menu shows with them.
export const videoControls = writable(false);

// Whether the controls over the gallery show
export const galleryBars = writable(true);

// What the page of the gallery shows, so that the large view goes through the same: what is marked on that page,
// what is marked in all folders, or a whole folder in spite of the filter
export const galleryAmong = writable<'marked' | 'all' | 'folder'>('marked');

// The id of the search whose results the gallery shows, or empty. The large view goes through those then.
export const searchOpen = writable('');

// One of the names that a search has found
export interface Found {
	id: string;
	name: string;
	video: boolean; // or a folder of videos
	folder: boolean;
}

// A text from the box in the filter menu, which the gallery then looks for
export const searchWanted = writable('');

// The id of a folder that was chosen from the list of names, which the gallery of its kind then opens
export const folderWanted = writable<{ id: string; video: boolean } | undefined>(undefined);

// A photo or video that was chosen from that list. It opens over what is on screen.
export const fileWanted = writable<{ found: Found; search: string } | undefined>(undefined);

// While one of these is open: the id of the search, whose results the large view goes through, and what
// returns to the photo or video that was open before it. The gallery or the slideshow behind it just stays.
export const chosenFound = writable<{ search: string; back: () => void } | undefined>(undefined);

// A photo that was made another type of favorite in the large view, or none. Or the folder of one.
export const markChanged = writable<{ photo: string; mark: string } | undefined>(undefined);

// The symbol for favorites is held, which opens the list of types at it. Choosing one marks what it is for, and holding one
// is for the folder of that photo or video. A folder has no such `photo`.
export interface MarkChoice {
	at: DOMRect;
	mark: string; // the type that it is
	photo?: string;
	video: boolean;
	onchoose: (type: string) => void;
	/** What still holds the button or finger down: letting go on a type chooses it. Letting go at once leaves the list of the symbol open. */
	heldOn: HeldOn;
	/** Below the types, or above them if the list is above the mouse */
	deletes?: DeleteEntry[];
}
/** The symbol, or the picture with the right button or a finger */
export type HeldOn = 'symbol' | 'picture' | 'finger';
export interface DeleteEntry {
	text: string;
	action: () => void;
	/** Holding it for 2 seconds is for the whole folder */
	onhold?: () => void;
}
export const markChoice = writable<MarkChoice | undefined>(undefined);

// The right button was pressed here on a photo, a video or a folder. Whatever is there opens that list, and then clears this.
// It can take a moment, because the server tells how it is marked.
export const menuAt = writable<DOMRect | undefined>(undefined);

// That button is still down
export const rightDown = writable(false);

// A type was held in that list for the folder of this photo or video, which asks whether to mark it. Empty is for none.
export const folderToMark = writable<{ photo: string; type: string; video: boolean } | undefined>(undefined);

// From then on until that question is answered
export const folderQuestionOpen = writable(false);

// Something to say in that line, such as how a photo of the slideshow was marked
export const toSay = writable('');

// The line at the bottom that says so afterwards, with Undo, is there
export const folderLineShown = writable(false);

// The line at the bottom of the gallery with Undo or the progress is there
export const undoLineShown = writable(false);

// How far the film strip moves up what is at the bottom of a large photo, in rem
export const stripLift = writable(0);

// A photo that was just deleted with the trash can on its tile
export const photoDeleted = writable<{ item: string; photo: string; count: number } | undefined>(undefined);

// Whether the quick settings button shows. The symbol for the filter menu shows with it.
export const menuButtonShown = writable(false);

// Set when many files begin to be deleted. The line at the top then shows how far it is.
export const deletingMany = writable<Job | undefined>(undefined);

// While that goes on, or many files are put back
export const fileJobRunning = writable(false);

// Why something couldn't be deleted, for the line at the bottom
export const deleteProblem = writable('');

// Ids of videos that are being deleted or wait for that, and of those that are gone. See deleteVideos.
export const videosLeaving = writable<ReadonlySet<string>>(new Set());

// Ids of photos deleted here, which the slideshow must not show again
export const removedPhotos = writable<ReadonlySet<string>>(new Set());

// Escape has nothing to close or to go up to in the gallery, so two quick presses turn on the shield
export const galleryAtTop = writable(false);

// Two fingers are held to turn off the shield, so they don't pinch until they are up
export const holdingShield = writable(false);

// The fingers that are down, or were last, may be the third quick tap with two of them. It turns on the shield and does nothing else.
export const thirdTwoFingerTap = writable(false);

// The symbol that shows for a moment after a swipe or a key has paused the slideshow or let it go on
export const pauseShown = writable<'pause' | 'play' | undefined>(undefined);
const PAUSE_SHOWN_MS = 800;
let pauseTimer: number | undefined;

export function showPause(symbol: 'pause' | 'play') {
	pauseShown.set(symbol);
	window.clearTimeout(pauseTimer);
	pauseTimer = window.setTimeout(() => pauseShown.set(undefined), PAUSE_SHOWN_MS);
}

// The right mouse button is held on the large photo, which shows the names of its folders meanwhile
export const namesHeld = writable(false);

// The accent and background color from the quick settings, until they are saved
export const colorsTried = writable<{ accent?: string; background?: string }>({});

// While the wheel that has closed a large photo still turns, which is not for the gallery or the grid behind it
export const wheelTaken = writable(false);
