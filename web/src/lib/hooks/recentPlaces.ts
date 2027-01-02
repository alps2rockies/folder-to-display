// The folders that something was moved to last, in this browser, each with its source
const KEY = 'movePlaces';
const MOST = 4;

const read = (): Record<string, string[]> => {
	try {
		const stored = JSON.parse(localStorage.getItem(KEY) ?? '{}');
		return stored && typeof stored === 'object' ? stored : {};
	} catch {
		return {};
	}
};

export const recentPlaces = (videos: boolean): string[] => {
	const places = read()[videos ? 'videos' : 'photos'];
	return Array.isArray(places) ? places : [];
};

export function rememberPlace(videos: boolean, place: string) {
	const places = [place, ...recentPlaces(videos).filter((x) => x !== place)].slice(0, MOST);
	try {
		localStorage.setItem(KEY, JSON.stringify({ ...read(), [videos ? 'videos' : 'photos']: places }));
	} catch {
		// It is only a shortcut
	}
}
