// place files you want to import through the `$lib` alias in this folder.
import { defaults, type AssetTypeEnum, type ClientSettingsDto } from './immichFrameApi.js';
import { authSecretStore, clientIdentifierStore } from '$lib/stores/persist.store';
import type { VideoFormat } from '$lib/constants/video';
import { galleryAmong, galleryOpen, searchOpen } from '$lib/stores/viewer.store';
import { get } from 'svelte/store';

export * from './immichFrameApi.js';

let isAuthListenerRegistered = false;

export const init = () => {
	setBearer();
	sendAuthSecretToServiceWorker();
};

const sendMessage = () => {
	if (navigator.serviceWorker.controller) {
		navigator.serviceWorker.controller.postMessage({
			type: 'SET_AUTH_SECRET',
			authSecret: get(authSecretStore)
		});
	}
};

export const sendAuthSecretToServiceWorker = () => {
	if (typeof navigator === 'undefined' || !('serviceWorker' in navigator)) return;

	// Send immediately if controller is ready
	sendMessage();

	// Also send when service worker becomes ready (for initial page load)
	navigator.serviceWorker.ready.then(sendMessage);

	// Listen for auth secret requests from service worker (register only once)
	if (!isAuthListenerRegistered) {
		isAuthListenerRegistered = true;
		navigator.serviceWorker.addEventListener('message', (event) => {
			if (event.data && event.data.type === 'REQUEST_AUTH_SECRET') {
				sendMessage();
			}
		});
	}
};

export const getBaseUrl = () => defaults.baseUrl;

export const setBaseUrl = (baseUrl: string) => {
	defaults.baseUrl = baseUrl;
};

export const setBearer = () => {
	defaults.headers = defaults.headers || {};
	defaults.headers['Authorization'] = 'Bearer ' + get(authSecretStore);
};

export class TokenNeeded extends Error {}

const deviceRequest = async (body?: string, path = '/api/Device', values: Record<string, string> = {}) => {
	const query = new URLSearchParams({ clientIdentifier: get(clientIdentifierStore), ...values });
	const res = await fetch(`${path}?${query}`, {
		method: body ? 'POST' : 'GET',
		headers: { Authorization: 'Bearer ' + get(authSecretStore), 'Content-Type': 'application/json' },
		body
	});
	if (res.status === 401) throw new TokenNeeded('This screen needs the access token.');
	if (!res.ok) throw new Error(await res.text());
	return res.json();
};

export interface GalleryFolder {
	path: { id: string; name: string }[]; // from the top to this folder, without its source
	from?: { id: string; name: string } | null; // its source
	/** The cover is the id of a photo. The source is only there if another folder has the same name. A whole source can't be marked. */
	folders: GalleryItem<{ count: number; hidden: number; cover: string; source?: string; group?: number; whole: boolean }>[];
	sources?: string[]; // the names of all, only at the top. The group of a folder is its place in these.
	photos: GalleryItem[];
	filtered: boolean; // only what is marked with the types of "Show only" is listed and counted
	whole?: boolean; // it was asked for in spite of the filter
	inMarked?: boolean; // this folder or one above it is marked with a type of the filter
	everywhere?: boolean; // what is marked in all folders, in one list
	total?: number; // of the photos in that list or found by a search, which can be more than are listed
	totalFolders?: number; // the same for the folders that a search has found
	unread?: number; // dates that the server still has to read. The photos are sorted by name until then.
}

type GalleryItem<T = object> = T & {
	id: string;
	name: string;
	mark: string; // the type of favorite that it is, or empty
	where?: string; // its path, in the favorites and in what a search has found
	video?: boolean; // it is a video, or a folder with videos. The gallery sets it.
};


// Stands for the id of a folder, with the text of a search after it
const SEARCH = 'search:';
export const searchId = (text: string) => SEARCH + text;
export const isSearch = (id: string) => id.startsWith(SEARCH);
export const searchText = (id: string) => (isSearch(id) ? id.slice(SEARCH.length) : '');

// The videos have folders and favorites of their own, which are used in the same way
const kindOf = (videos: boolean): Record<string, string> => (videos ? { kind: 'videos' } : {});

// One after the other, so that quick clicks arrive in their order
let marking: Promise<unknown> = Promise.resolve();

/** Makes folders and photos this type of favorite, or none if it is empty. This is the same on all screens. */
export function markFavorites(folders: string[], photos: string[], mark: string, videos = false): Promise<unknown> {
	const send = () => deviceRequest(JSON.stringify({ folders, photos, mark, ...kindOf(videos) }), '/api/Favorites');
	return (marking = marking.then(send, send));
}

/** The types of favorites that something in the sources of this screen has, after what was just marked is saved */
export const getTypesThere = async (videos = false): Promise<string[]> => {
	await marking.catch(() => undefined);
	return (await deviceRequest(undefined, '/api/Types', kindOf(videos))).types;
};

export interface SourceChoice {
	name: string;
	on: boolean;
}

/** The sources that are on at the admin page, and whether the filter menu leaves them on. None with the shield. */
export const getSources = (): Promise<{ photos: SourceChoice[]; videos: SourceChoice[] }> =>
	deviceRequest(undefined, '/api/Sources');

/** Turns a source on or off on all screens. Returns the settings that this screen should now use. */
export const turnSource = (name: string, on: boolean, videos = false): Promise<ClientSettingsDto> =>
	deviceRequest(JSON.stringify({ name, on, ...kindOf(videos) }), '/api/Sources');

/** Whether a photo or video is in a source that this screen shows */
export const isInSources = async (id: string, videos = false): Promise<boolean> =>
	(await deviceRequest(undefined, '/api/Sources', { file: id, ...kindOf(videos) })).shown;

/** The ids of those of these folders and photos that the gallery still shows with the filter of this screen */
export const stillShown = async (folders: string[], photos: string[], videos = false): Promise<string[]> => {
	const left = await deviceRequest(JSON.stringify({ folders, photos, ...kindOf(videos) }), '/api/Playing');
	return [...left.folders, ...left.photos];
};

/** Those of the photos that a slideshow with a filter still plays */
export const stillPlaying = async (photos: string[]): Promise<Set<string>> =>
	new Set((await deviceRequest(JSON.stringify({ photos }), '/api/Playing')).photos);

/** Without an id, it is the top of the gallery. The limit is for a search, for its folders and its photos each. */
export const getGalleryFolder = (id: string, videos = false, limit?: number, whole?: string): Promise<GalleryFolder> =>
	deviceRequest(undefined, '/api/Gallery', { folder: id, ...kindOf(videos), ...(limit ? { limit: `${limit}` } : {}), ...(whole ? { whole } : {}) });

/** Its formats, and an address that needs no token, which ends after a few hours */
export const getVideo = (id: string): Promise<VideoFormat & { url: string }> =>
	deviceRequest(undefined, `/api/Video/${encodeURIComponent(id)}/Info`);

/** The ids of all photos for the Picture Wall and of its videos, or nothing if they are still those of this version */
export async function getWall(known = ''): Promise<{ version: string; ids: string[]; videos: Set<string> } | undefined> {
	const query = new URLSearchParams({ clientIdentifier: get(clientIdentifierStore), known });
	const res = await fetch(`/api/Wall?${query}`, { headers: { Authorization: 'Bearer ' + get(authSecretStore) } });
	if (res.status === 401) throw new TokenNeeded('This screen needs the access token.');
	if (!res.ok) throw new Error(await res.text());
	const bytes = new Uint8Array(await res.arrayBuffer());
	const hex = Array.from({ length: 256 }, (_, i) => i.toString(16).padStart(2, '0'));
	const text = (from: number, to: number) => {
		let all = '';
		for (let i = from; i < to; i++) all += hex[bytes[i]];
		return all;
	};
	const version = text(0, 4);
	if (version === known) return;
	const ids: string[] = [];
	for (let at = 8; at < bytes.length; at += 16)
		ids.push([[0, 4], [4, 6], [6, 8], [8, 10], [10, 16]].map(([from, to]) => text(at + from, at + to)).join('-'));
	const videos = new DataView(bytes.buffer).getUint32(4, true);
	return { version, ids, videos: new Set(videos ? ids.slice(-videos) : []) };
}

// Saves settings for all screens, or what each screen has for itself: the shield and the filter.
// Returns the settings this one should now use.
export const saveDeviceSettings = (changes: ClientSettingsDto): Promise<ClientSettingsDto> =>
	deviceRequest(JSON.stringify(changes));

// Browsers open 6 connections to a server at most. Photos leave one free, because everything else
// would wait for them, such as the question whether the server is still resizing.
const MAX_DOWNLOADS = 5;
let downloads = 0;
const queued: (() => void)[] = [];

export async function downloadPhoto<T>(download: () => Promise<T>): Promise<T> {
	if (downloads < MAX_DOWNLOADS) downloads++;
	else await new Promise<void>((resolve) => queued.push(resolve)); // takes over the place of a finished one
	try {
		return await download();
	} finally {
		const next = queued.shift();
		if (next) next();
		else downloads--;
	}
}

// Whether the server is making resized copies at the moment, for any screen
export const getCacheStatus = (): Promise<{ resizing: number }> =>
	deviceRequest(undefined, '/api/Cache');

// What has to be changed in the setup before there can be photos, or an empty text
// `looking` is true while the server counts the photos after its start.
export const getProblem = (videos = false): Promise<{ problem: string; looking: boolean }> =>
	deviceRequest(undefined, '/api/Problem', kindOf(videos));

export const getAssetStreamUrl = (
	id: string,
	clientIdentifier?: string,
	assetType?: AssetTypeEnum
) => {
	const params = new URLSearchParams();
	if (clientIdentifier) params.set('clientIdentifier', clientIdentifier);
	if (assetType !== undefined) params.set('assetType', String(assetType));
	const query = params.toString();
	return `/api/Asset/${encodeURIComponent(id)}/Asset${query ? '?' + query : ''}`;
};

export interface PhotoAround {
	previous: string; // ids of the photos beside it in its folder, or empty if it is the only one
	next: string;
	before: string[]; // ids of up to 30 photos before it, the nearest one first
	after: string[];
	position: number; // in the folder, from 1
	count: number; // of the photos in the folder
	version: string; // changes when the file does
	folder: string; // only its name
	folderId: string; // for the gallery, or empty at the top of a source
	folderMark: string; // the type of favorite that the folder is, or empty
	folderCount: number; // of the photos in it, also further inside
	folderHidden: number; // how many of these the filter hides
	folderNested: boolean; // some of them are in folders inside of it
	parent: string; // the name of the folder above it, or empty at the top of a source
	mark: string; // the type of favorite that it is, or empty
	name: string; // of the file
	destructive: boolean; // photos can be deleted, by those who are signed in
	unread: number; // dates that the server still has to read, before the photos can be sorted by them
}

/** Beside it in its folder, there only those that the filter shows, in the list of favorites, or in a search with this id */
/** The kind of page in the gallery that is open, which decides what the filter hides in a folder */
const pageOpen = () => (get(galleryOpen) && !get(searchOpen) ? get(galleryAmong) : '');

export const getPhotoAround = async (id: string, among = 'folder', videos = false): Promise<PhotoAround> => {
	const query = new URLSearchParams({ clientIdentifier: get(clientIdentifierStore), among, page: pageOpen(), ...kindOf(videos) });
	const res = await fetch(`/api/Asset/${encodeURIComponent(id)}/Beside?${query}`, {
		headers: { Authorization: 'Bearer ' + get(authSecretStore) }
	});
	if (!res.ok) throw new Error(await res.text());
	return res.json();
};

/** A part of the list that a photo is in */
export interface PhotoList {
	ids: string[];
	from: number; // the place of the first one in the whole list, from 0
	position: number; // of the photo that was asked for, from 1
	count: number; // of the whole list
	order: string; // how it is sorted, which changes once the dates are known
}

/** The same photos that getPhotoAround goes through. Without `from`, the photo is in the middle of them. At most 5000 at once. */
export const getPhotoList = async (id: string, among: string, from?: number, count = 5000): Promise<PhotoList> => {
	const query = new URLSearchParams({ clientIdentifier: get(clientIdentifierStore), among, count: String(count) });
	if (from !== undefined) query.set('from', String(from));
	const res = await fetch(`/api/Asset/${encodeURIComponent(id)}/List?${query}`, {
		headers: { Authorization: 'Bearer ' + get(authSecretStore) }
	});
	if (!res.ok) throw new Error(await res.text());
	return res.json();
};

// Only a browser that is signed in to the admin page can delete photos. The page keeps this.
const adminRequest = (path: string, body?: string) => {
	const session = localStorage.getItem('adminSession') ?? sessionStorage.getItem('adminSession');
	if (!session) return undefined;
	return fetch('/api/admin/' + path, {
		method: body ? 'POST' : 'GET',
		headers: { Authorization: 'Bearer ' + session },
		body
	});
};

/** Whether this browser is signed in to the admin page, and whether photos can be deleted here */
export const getRights = async (): Promise<{ signedIn: boolean; canDelete: boolean }> => {
	try {
		const res = await adminRequest('destructive');
		return { signedIn: !!res?.ok, canDelete: !!res?.ok && (await res.json()).on };
	} catch {
		return { signedIn: false, canDelete: false };
	}
};

export const canDeletePhotos = async () => (await getRights()).canDelete;

const checkedAdminRequest = async (path: string, body?: object) => {
	const res = await adminRequest(path, body && JSON.stringify({ ...body, client: get(clientIdentifierStore) }));
	if (!res || res.status === 401) throw new Error('Sign in at the admin page in this browser first.');
	if (!res.ok) throw new Error(await res.text());
	return res;
};

/** Returns its id in the list of deleted media, and how many are in there. */
export const deletePhoto = async (id: string, version: string): Promise<{ id: string; count: number }> =>
	(await checkedAdminRequest('delete', { id, version })).json();

// What would be deleted with some folders and photos
export interface DeletePlan {
	id: string;
	photos: number;
	hidden: number; // how many of these the filter hides
	folders: number; // inside of the chosen ones
	others: number; // files that the app doesn't show
	names: string[]; // of the first ones of those
}

export const planDelete = async (folders: string[], photos: string[], videos = false): Promise<DeletePlan> =>
	(await checkedAdminRequest('delete-many/plan', { folders, photos, page: pageOpen(), ...kindOf(videos) })).json();

// Work on many files, which goes on in the server
export interface Job {
	id: string;
	kind: 'delete' | 'undelete' | 'index' | 'duplicates' | 'move' | 'rename' | 'unmove';
	total: number;
	done: number;
	failed: number;
	reason: string; // why the last one failed
	running: boolean;
	item: string; // its id in the list of deleted media, or the one to undo moving
	photos: string[]; // their ids, at the end
	arrived?: string[]; // the new ids of those that were moved
	label?: string; // where they were moved to, or the new name of the folder
	videos: boolean; // it is about videos
	size: number; // of all files, in bytes
	copied: number; // so far
	count: number; // how many entries can be put back
	phase?: 'files' | 'compare' | 'read'; // of a search for duplicates
	items?: string[]; // ids in the list of deleted media, one for each source that duplicates were deleted in
}

export const deleteMany = async (plan: string, videos = false): Promise<Job> =>
	(await checkedAdminRequest('delete-many', { plan, ...kindOf(videos) })).json();
export const getJob = async (kind = 'files'): Promise<Job> =>
	(await checkedAdminRequest(`job${forClient()}&kind=${kind}`)).json();

/** Makes the resized copies of all photos in these folders and further inside, and of these photos */
export const startIndex = async (folders: string[], photos: string[], large: boolean): Promise<Job> =>
	(await checkedAdminRequest('index', { folders, photos, large })).json();

// The folders that something can be moved to
export interface MovePlaces {
	inside: string; // the place that they are in: a source and the path in it, such as Family/2019. Empty for the list of sources.
	sources: number; // that can be moved to
	readOnly: number; // those that can't
	from: string[]; // the folders that what is moved is in now. Two are enough to know that there are several.
	folders: { path: string; name: string }[];
	total: number; // which can be more than are listed
}

/** The folders in this place, or with a search all that have this in their name. Without a place, it is where these are now. */
export const getMovePlaces = async (folders: string[], photos: string[], inside: string | undefined, search: string, videos = false): Promise<MovePlaces> =>
	(await checkedAdminRequest('move/folders', { folders, photos, inside, search, ...kindOf(videos) })).json();

export interface MovePlan {
	id: string;
	photos: number;
	hidden: number; // how many of these the filter hides
	others: number; // files that belong to single photos
	merged: string[]; // names of folders that are already there
	to: string; // with the source
	copies: boolean; // at least some have to be copied, because they are on another disk or in another source
	size: number; // of those, in bytes
}

/** What would be moved to this folder, or to a new one in it */
export const planMove = async (folders: string[], photos: string[], to: string, name: string, videos = false): Promise<MovePlan> =>
	(await checkedAdminRequest('move/plan', { folders, photos, to, new: name, page: pageOpen(), ...kindOf(videos) })).json();

export const startMove = async (plan: string, videos = false): Promise<Job> =>
	(await checkedAdminRequest('move/start', { plan, ...kindOf(videos) })).json();

export const renameFolder = async (folder: string, name: string, videos = false): Promise<Job> =>
	(await checkedAdminRequest('move/rename', { folders: [folder], photos: [], name, ...kindOf(videos) })).json();

export const undoMove = async (id: string): Promise<Job> => (await checkedAdminRequest('move/undo', { id })).json();

export const stopJob = (id: string) => checkedAdminRequest('job/stop', { id });

export interface Duplicate {
	id: string;
	path: string; // with its source
	marked: boolean; // it is a favorite
	mark: string; // the name of its category, or empty if that isn't in use
	time: number; // of the file, in seconds
	readOnly: boolean;
}

/** Photos that are the same file. The first one is the one that should stay. */
export interface DuplicateGroup {
	id: string;
	size: number; // of each, in bytes
	files: Duplicate[];
}

export interface Duplicates {
	searched: number; // when, in seconds, or 0
	total: number; // which can be more groups than are listed
	hidden: number; // groups that someone wants to keep
	groups: DuplicateGroup[];
	destructive: boolean;
}

export const getDuplicates = async (): Promise<Duplicates> =>
	(await checkedAdminRequest('duplicates' + forClient())).json();

export const getDuplicatePreview = async (id: string) =>
	(await checkedAdminRequest(`duplicates/${encodeURIComponent(id)}` + forClient())).blob();

export const searchDuplicates = async (): Promise<Job> => (await checkedAdminRequest('duplicates/search', {})).json();

/** Doesn't show these groups anymore, or without any shows all of them again */
export const keepDuplicates = (groups?: string[]) => checkedAdminRequest('duplicates/keep', { groups });

/** Deletes these photos, by the id of their group */
export const deleteDuplicates = async (chosen: Record<string, string[]>): Promise<Job> =>
	(await checkedAdminRequest('duplicates/delete', { delete: chosen })).json();

export interface DeletedPhoto {
	id: string;
	files: number;
	name: string;
	folder: string;
}

const forClient = () => '?clientIdentifier=' + encodeURIComponent(get(clientIdentifierStore));

export const getDeletedPhotos = async (): Promise<DeletedPhoto[]> =>
	(await checkedAdminRequest('deleted' + forClient())).json();

/** How many can be put back: 0 if nothing can be deleted here, or undefined if this browser isn't signed in. */
export const countDeletedPhotos = async () => {
	const res = await adminRequest('deleted' + forClient());
	if (!res || res.status === 401) return undefined;
	return res.ok ? ((await res.json()) as DeletedPhoto[]).length : 0;
};

export const getDeletedPreview = async (id: string) =>
	(await checkedAdminRequest(`deleted/${id}` + forClient())).blob();

/** Puts it back in its folder. Returns the id that the photo itself has, or the work on many files. */
export const undeletePhoto = async (id: string): Promise<{ photo: string; count: number } | Job> =>
	(await checkedAdminRequest('undelete', { id })).json();
