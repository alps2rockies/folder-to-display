import type { ClientSettingsDto } from '$lib/immichFrameApi';

// All times are in seconds.
const FADE_LIMIT = 0.7; // a photo has faded in before it is replaced, which can be a little early
const SLOWEST_FADE = 3;
const FADE_CURVE = 0.3; // how quickly fades get shorter: 1.5 s at 10 photos every 10 seconds, 0.5 s at 500
const MIN_TIME = 1 / 3; // a grid frame changes 3 times a second at most, because faster flashing can be harmful

// Positions of the grid's speed slider, from 1 to 500: every number up to 20, then larger steps
export const gridSpeeds: number[] = [];
for (let x = 1; x <= 500; x += x < 20 ? 1 : x < 40 ? 2 : x < 100 ? 5 : x < 200 ? 10 : 20) gridSpeeds.push(x);

export const photoTime = (settings: ClientSettingsDto) => settings.photoTime ?? 20;

export const slideFade = (settings: ClientSettingsDto) =>
	Math.min(settings.fadeTime ?? 1, photoTime(settings) * FADE_LIMIT);

/**
 * The grid changes one photo at a time, evenly spaced. `gridSpeed` is the number every 10 seconds.
 * Returns that number for a grid showing this many photos, the time between changes, how long each
 * photo stays, and the length of its fade. Fades of different photos may overlap.
 */
export function gridTiming(settings: ClientSettingsDto, photos: number) {
	const shown = Math.max(1, photos);
	const speed = Math.min(settings.gridSpeed ?? 4, Math.round((shown * 10) / MIN_TIME));
	const gap = 10 / speed;
	const time = shown * gap;
	return { speed, gap, time, fade: Math.min(SLOWEST_FADE * speed ** -FADE_CURVE, time * FADE_LIMIT) };
}
