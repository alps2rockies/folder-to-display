import { topShare } from './crop';
import type { ClientSettingsDto } from '$lib/immichFrameApi';
import type { View } from '$lib/components/wall-page/wall-images';
import { LARGEST_IN_SHEET, MAX_SIZE, MIN_SIZE, wallFrame, WHOLE_BLOCK, type Places } from './wall';

const OPENING_SIZE = 60; // the smallest pictures that it opens with at first. In a larger folder, they don't all fit then.
const MARGIN = { top: 68, bottom: 76, side: 12 }; // in pixels, for the buttons and the slider

/** The size of the pictures, and which place is in the middle */
export type FolderPlace = Pick<View, 'x' | 'y' | 'size'>;

/** All photos of a folder in rows, in their order. On a screen of this size they all fit at the smallest size. */
export class FolderGrid implements Places {
	columns: number;
	rows: number;
	cells: string[];
	end: { columns: number; rows: number; last: number };
	least: number;
	most: number;

	constructor(
		readonly ids: string[],
		settings: ClientSettingsDto,
		{ width, height, density }: View
	) {
		const room = { x: Math.max(1, width - 2 * MARGIN.side), y: Math.max(1, height - MARGIN.top - MARGIN.bottom) };
		const one = wallFrame({ ...settings, borderSize: 0 }, 1, 1);
		const full = wallFrame(settings, MAX_SIZE, 1);
		const border = full.across - full.width;
		// The largest size that this many pictures fit in. The border is thinner between small ones.
		const sizeIn = (length: number, count: number, side: number) => {
			const size = (length / count - border) / side;
			return size * density >= LARGEST_IN_SHEET ? size : length / count / (side + (border * density) / LARGEST_IN_SHEET);
		};
		let [columns, size] = [1, 0];
		for (let wanted = 1; wanted <= ids.length; wanted++) {
			const now = Math.min(sizeIn(room.x, wanted, one.width), sizeIn(room.y, Math.ceil(ids.length / wanted), one.height));
			if (now > size) [columns, size] = [wanted, now];
		}
		const rows = Math.ceil(ids.length / columns);
		this.end = { columns, rows, last: ids.length - (rows - 1) * columns };
		const whole = (count: number) => Math.ceil(count / WHOLE_BLOCK) * WHOLE_BLOCK;
		[this.columns, this.rows] = [whole(columns), whole(rows)];
		this.cells = Array<string>(this.columns * this.rows).fill('');
		ids.forEach((id, at) => (this.cells[this.index(at % columns, Math.floor(at / columns))] = id));
		this.most = MAX_SIZE;
		this.least = Math.max(MIN_SIZE, Math.min(MAX_SIZE / 2, size));
	}

	index(column: number, row: number) {
		return row * this.columns + column;
	}

	limit = (size: number) => Math.max(this.least, Math.min(this.most, size));

	placeOf(id: string) {
		const at = Math.max(0, this.ids.indexOf(id));
		return { column: at % this.end.columns, row: Math.floor(at / this.end.columns) };
	}

	has = (column: number, row: number) =>
		column >= 0 && row >= 0 && column < this.end.columns && row * this.end.columns + column < this.ids.length;

	/** With this photo in the middle, as far as the edges let it */
	open(view: View, settings: ClientSettingsDto, id: string, wanted = OPENING_SIZE) {
		const { column, row } = this.placeOf(id);
		Object.assign(view, { x: column + 0.5, y: row + 0.5, size: this.limit(wanted) });
		this.keepIn(view, settings);
	}

	/** As it was when a photo was chosen in it, with this one on the screen */
	reopen(view: View, settings: ClientSettingsDto, id: string, { x, y, size }: FolderPlace) {
		Object.assign(view, { x, y, size: this.limit(size) });
		this.keepIn(view, settings);
		const { column, row } = this.placeOf(id);
		const { left, top, width, height } = pictureAt(view, { ...settings, imageFill: true }, column, row, 1);
		if (left >= 0 && top >= 0 && left + width <= view.width && top + height <= view.height) return;
		Object.assign(view, { x: column + 0.5, y: row + 0.5 });
		this.keepIn(view, settings);
	}

	/** Stops at the edges. What fits is in the middle. */
	keepIn(view: View, settings: ClientSettingsDto) {
		const { across, down } = wallFrame(settings, view.size, view.density);
		const along = (at: number, count: number, pitch: number, length: number, before: number, after: number) => {
			const [first, last] = [(length / 2 - before) / pitch, count - (length / 2 - after) / pitch];
			return first > last ? (first + last) / 2 : Math.max(first, Math.min(last, at));
		};
		view.x = along(view.x, this.end.columns, across, view.width, MARGIN.side, MARGIN.side);
		view.y = along(view.y, this.end.rows, down, view.height, MARGIN.top, MARGIN.bottom);
	}
}

/** Where a picture is on the screen: its frame, and the photo with this ratio in it */
export function pictureAt(view: View, settings: ClientSettingsDto, column: number, row: number, ratio: number) {
	const { width, height, across, down } = wallFrame(settings, view.size, view.density);
	const fits = ratio > width / height !== !!settings.imageFill;
	const [w, h] = fits ? [width, width / ratio] : [height * ratio, height];
	return {
		left: view.width / 2 + (column - view.x) * across + (width - w) / 2,
		top: view.height / 2 + (row - view.y) * down + (height - h) * topShare(settings),
		width: w,
		height: h
	};
}
