import type { ClientSettingsDto } from '$lib/immichFrameApi';
import { frameShape } from './grid';

// The size of a picture on the wall is the longer side of its frame, in pixels
export const MIN_SIZE = 10;
export const MAX_SIZE = 1500;
export const WALL_SIZE = 160; // until another one is chosen

// Steps of the slider in the quick settings
export const wallSizes = [
	10, 12, 14, 17, 20, 24, 28, 34, 40, 48, 56, 68, 80, 95, 110, 135, 160, 190, 225, 270, 320, 380, 450, 535, 640, 760, 900, 1075, 1280, 1500
];

export const limitSize = (size: number) => Math.max(MIN_SIZE, Math.min(MAX_SIZE, size));

/** Where a size is on a slider, from 0 to 1. Each step changes it by the same part. */
export const placeOfSize = (size: number, least = MIN_SIZE, most = MAX_SIZE) => Math.log(size / least) / Math.log(most / least);
export const sizeAtPlace = (place: number, least = MIN_SIZE, most = MAX_SIZE) => least * (most / least) ** place;

export const SHEET_SIZES = [16, 32, 64, 128]; // of the copies that come many in one image
const ENLARGED = 1.25; // how much larger than they are they can be shown
export const LARGEST_IN_SHEET = ENLARGED * 128; // on the screen. Larger photos are loaded one by one.

/** How many photos a block has along each side. Those of 128 pixels have fewer, or they would be too large. */
export const blockSide = (sheet: number) => (sheet === 128 ? 8 : 16);
export const WHOLE_BLOCK = 16; // the wall is as wide and as high as a number of these

/** The copies for pictures of a size in pixels of the screen, or 0 if they are loaded one by one */
export const sheetFor = (size: number) => SHEET_SIZES.find((x) => x * ENLARGED >= size) ?? 0;

// Of the copies that come one by one. Those below 400 are made smaller here, or so many of them would move slowly.
export const PHOTO_SIZES = [200, 300, 400, 800, 0]; // 0 is the largest one
export const photoCopy = (size: number) => PHOTO_SIZES.find((x) => x * 1.1 >= size) ?? 0;

export interface Frame {
	width: number;
	height: number;
	/** From one picture to the next */
	across: number;
	down: number;
}

/**
 * The frame of a picture and the border after it. The border gets thinner together with small pictures,
 * so that blocks of them can be drawn in each size. `density` is the number of pixels of the screen in one of the page.
 */
export function wallFrame(settings: ClientSettingsDto, size: number, density: number): Frame {
	const { ratio } = frameShape(settings);
	const border = (settings.borderSize ?? 2) * Math.min(1, (size * density) / LARGEST_IN_SHEET);
	const [width, height] = [size * Math.min(1, ratio), size * Math.min(1, 1 / ratio)];
	return { width, height, across: width + border, down: height + border };
}

/** Width and height of a copy in a sheet. The server calculates them in the same way. */
export const fitted = (ratio: number, size: number) => [
	Math.max(1, Math.floor(size * Math.min(1, ratio) + 0.5)),
	Math.max(1, Math.floor(size * Math.min(1, 1 / ratio) + 0.5))
];

export const wrap = (value: number, length: number) => ((value % length) + length) % length;

function shuffled(ids: string[]) {
	const mixed = [...ids];
	for (let i = mixed.length - 1; i > 0; i--) {
		const j = Math.floor(Math.random() * (i + 1));
		[mixed[i], mixed[j]] = [mixed[j], mixed[i]];
	}
	return mixed;
}

/** Pictures in rows, in blocks of WHOLE_BLOCK both ways */
export interface Places {
	columns: number;
	rows: number;
	cells: string[];
	index: (column: number, row: number) => number;
	/** If it has an end: the columns and rows that are in use, and the pictures in the last row */
	end?: { columns: number; rows: number; last: number };
}

/**
 * Which photo is where: a mixed order, in rows. The wall goes on with its first column after the last one, and
 * the same with the rows. Photos that are shown twice fill up the last rows.
 */
export class Wall implements Places {
	columns: number;
	cells: string[];
	private started: number; // photos at the beginning

	/** `shape` is how many more columns than rows make it as wide as the screen */
	constructor(ids: string[], shape: number) {
		const wanted = Math.round(Math.sqrt(ids.length * shape) / WHOLE_BLOCK);
		this.columns = WHOLE_BLOCK * Math.max(1, Math.min(Math.ceil(ids.length / WHOLE_BLOCK ** 2), wanted));
		this.cells = shuffled(ids);
		this.started = ids.length;
		this.fill(ids);
	}

	get rows() {
		return this.cells.length / this.columns;
	}

	index(column: number, row: number) {
		return wrap(row, this.rows) * this.columns + wrap(column, this.columns);
	}

	private fill(ids: string[]) {
		const first = this.cells.length;
		const whole = this.columns * WHOLE_BLOCK;
		const total = Math.ceil(first / whole) * whole;
		while (this.cells.length < total) this.cells.push(...shuffled(ids).slice(0, total - this.cells.length));
		// No photo twice beside itself, if there are enough
		if (ids.length < 12) return;
		for (let at = first; at < total; at++) {
			const [column, row] = [at % this.columns, Math.floor(at / this.columns)];
			const near = new Set<string>();
			for (let i = 0; i < 9; i++) if (i !== 4) near.add(this.cells[this.index(column + (i % 3) - 1, row + Math.floor(i / 3) - 1)]);
			while (near.has(this.cells[at])) this.cells[at] = ids[Math.floor(Math.random() * ids.length)];
		}
	}

	/**
	 * New photos take the place of those that are gone or shown twice, and the others stay where they are.
	 * Returns the places that have changed, or nothing if it should be built again.
	 */
	update(ids: string[]): number[] | undefined {
		if (!ids.length || ids.length > 2 * this.started || ids.length < this.started / 2) return;
		const now = new Set(ids);
		const seen = new Set<string>();
		const free: number[] = []; // those that are gone
		const twice: number[] = [];
		this.cells.forEach((id, at) => {
			if (!now.has(id)) free.push(at);
			else if (seen.has(id)) twice.push(at);
			else seen.add(id);
		});
		const added = shuffled(ids.filter((id) => !seen.has(id)));
		const changed: number[] = [];
		for (const at of [...free, ...twice.slice(0, Math.max(0, added.length - free.length))]) {
			this.cells[at] = added.pop() ?? ids[Math.floor(Math.random() * ids.length)];
			changed.push(at);
		}
		if (added.length) {
			for (const id of added) this.cells.push(id);
			this.fill(ids);
		}
		return changed;
	}
}
