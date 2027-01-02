import type { ClientSettingsDto } from '$lib/immichFrameApi';

const KEPT_TOP = 0.2; // heads are mostly in the upper part of a photo

/** How much of what Fill cuts off a photo's height is at the top, from 0 to 1 */
export const topShare = (settings: ClientSettingsDto) => (settings.imageFill && settings.keepTop ? KEPT_TOP : 0.5);

/** The same for the style of an image */
export const cropPosition = (settings: ClientSettingsDto) => `50% ${100 * topShare(settings)}%`;
