import type { ClientSettingsDto } from '$lib/immichFrameApi';

/** One of the categories. The admin page chooses their names, icons and colors. */
export interface FavoriteType {
	id: string;
	name: string;
	icon: string;
	/** For a photo that isn't one yet. If empty, the lines of the icon are drawn. */
	outline: string;
	/** Of the splash when a photo gets it */
	colors: [string, string];
}

/** Those in use, in the order that was chosen */
export const favoriteTypes = (config: ClientSettingsDto) => config.favoriteDetails ?? [];

export const favoriteType = (id: string | undefined, config: ClientSettingsDto) => favoriteTypes(config).find((x) => x.id === id);

/** Whether the filter has all types in use, so that everything marked shows */
export const isEverything = (filter: string[] | undefined, config: ClientSettingsDto) =>
	favoriteTypes(config).every(({ id }) => filter?.includes(id));

export const HOLD_FOR_TYPES = 'Hold for all categories.';
export const RIGHT_FOR_TYPES = 'Right click for all categories.'; // on a tile in the gallery

/** What a click makes of a photo: the first of the top categories, then the others, and after the last one or any other type none */
export function nextMark(mark: string, { favoriteTop = [] }: ClientSettingsDto) {
	return mark && !favoriteTop.includes(mark) ? '' : (favoriteTop[favoriteTop.indexOf(mark) + 1] ?? '');
}

/** Says what it is now and what a click does */
export function markLabel(mark: string, config: ClientSettingsDto, of = '') {
	const next = favoriteType(nextMark(mark, config), config)?.name;
	const now = favoriteType(mark, config)?.name;
	return `${of ? `${of}: ` : ''}${now ? `${now}. ` : ''}${next ? `Mark as ${next}` : 'Remove the mark'}`;
}
