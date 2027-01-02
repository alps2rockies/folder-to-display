/*
 * How large everything was last shown in this browser. Like the sizes of the folders in folderSizes.ts, it
 * isn't saved on the server, because it depends on the screen.
 */
import type { ClientSettingsDto } from '$lib/immichFrameApi';

const KEY = 'zoomLevels';
// Those that begin with a setting, which is the same on all screens. `from` is what that was at the time, and
// `set` how often it had been set for all screens: once that is done again, the setting counts.
const WITH_SETTING = ['layout', 'gridSize', 'wallSize'] as const;
export type ZoomSettings = Pick<ClientSettingsDto, (typeof WITH_SETTING)[number]>;
type Value = string | number;

interface Levels {
	settings?: Partial<Record<keyof ZoomSettings, { value: Value; from: Value; set?: number }>>;
	folderView?: number; // the longer side of a picture in pixels, when a whole folder shows
	results?: number; // tiles along the longer side of the window, for what a search has found
}

let kept: Levels = {}; // for browsers that store nothing

// Read each time, because another tab may have changed it
function read(): Levels {
	try {
		const stored = JSON.parse(localStorage.getItem(KEY) ?? 'null');
		if (stored && typeof stored === 'object') kept = stored;
	} catch {
		// What this tab remembers
	}
	return kept;
}

function write(levels: Levels) {
	kept = levels;
	try {
		localStorage.setItem(KEY, JSON.stringify(levels));
	} catch (err) {
		console.warn('Could not save the zoom:', err);
	}
}

/** The settings of the server, with the zoom of this browser */
export function withZoom(shared: ClientSettingsDto): ClientSettingsDto {
	const own = read().settings ?? {};
	const levels = WITH_SETTING.flatMap((key) => {
		const level = own[key];
		const fits = level && level.from === shared[key] && level.set === shared.zoomSet?.[key] && typeof level.value === typeof shared[key];
		return fits ? [[key, level.value]] : [];
	});
	return { ...shared, ...Object.fromEntries(levels) };
}

export function keepZoom(changes: ZoomSettings, shared: ClientSettingsDto) {
	const levels = read();
	const settings = { ...levels.settings };
	for (const key of WITH_SETTING) {
		const [value, from] = [changes[key], shared[key]];
		if (value != null && from != null) settings[key] = { value, from, set: shared.zoomSet?.[key] };
	}
	write({ ...levels, settings });
}

/** Takes the zoom settings out of other changes */
export function splitZoom(changes: ClientSettingsDto) {
	const isZoom = ([key]: [string, unknown]) => (WITH_SETTING as readonly string[]).includes(key);
	const all = Object.entries(changes);
	return {
		zoom: Object.fromEntries(all.filter(isZoom)) as ZoomSettings,
		others: Object.fromEntries(all.filter((x) => !isZoom(x))) as ClientSettingsDto
	};
}

export function zoomLevel(what: 'folderView' | 'results') {
	const level = read()[what];
	return typeof level === 'number' && level > 0 ? level : undefined;
}

export const keepZoomLevel = (what: 'folderView' | 'results', level: number) => write({ ...read(), [what]: level });
