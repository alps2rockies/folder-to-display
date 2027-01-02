// The folders that something was moved to last, in this browser. Each source has its own.
const KEY = 'recentPlaces';
const MOST = 4;
const MOST_SOURCES = 20;

const read = (): Record<string, string[]> => {
	try {
		const stored = JSON.parse(localStorage.getItem(KEY) ?? '{}');
		return stored && typeof stored === 'object' ? stored : {};
	} catch {
		return {};
	}
};
const nameOf = (videos: boolean, source: string) => `${videos ? 'videos' : 'photos'}:${source}`;

export const recentPlaces = (videos: boolean, source: string): string[] => {
	const places = read()[nameOf(videos, source)];
	return Array.isArray(places) ? places : [];
};

export function rememberPlace(videos: boolean, source: string, place: string) {
	const { [nameOf(videos, source)]: before = [], ...others } = read();
	const rest = Object.entries(others).slice(0, MOST_SOURCES - 1);
	const places = [place, ...before.filter((x) => x !== place)].slice(0, MOST);
	try {
		localStorage.setItem(KEY, JSON.stringify({ [nameOf(videos, source)]: places, ...Object.fromEntries(rest) }));
	} catch {
		// It is only a shortcut
	}
}
