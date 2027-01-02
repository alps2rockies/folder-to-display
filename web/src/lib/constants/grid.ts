import type { ClientSettingsDto } from "$lib/immichFrameApi";

// Positions of the frame shape slider, from tall to wide: width divided by height
export const FRAME_SHAPES = [
	{ value: '9:16', ratio: 9 / 16, text: 'Tall 9:16' },
	{ value: '2:3', ratio: 2 / 3, text: 'Tall 2:3' },
	{ value: '3:4', ratio: 3 / 4, text: 'Tall 3:4' },
	{ value: '4:5', ratio: 4 / 5, text: 'Tall 4:5' },
	{ value: '1:1', ratio: 1, text: 'Square' },
	{ value: '5:4', ratio: 5 / 4, text: 'Wide 5:4' },
	{ value: '4:3', ratio: 4 / 3, text: 'Wide 4:3' },
	{ value: '3:2', ratio: 3 / 2, text: 'Wide 3:2' },
	{ value: '16:9', ratio: 16 / 9, text: 'Wide 16:9' }
];
export const GRID_SIZES = Array.from({ length: 22 }, (_, i) => i + 1);
const MAX_CELLS = 288;
const LARGEST_MOVING = 16; // more photos than this shows are too much to move at once.

export const frameShape = (settings: ClientSettingsDto) =>
	FRAME_SHAPES.find((x) => x.value === settings.gridShape) ?? FRAME_SHAPES[6];

/** Whether Ken Burns works: in every layout, but only in grids with large photos. */
export const canMove = (settings: ClientSettingsDto) =>
	settings.layout !== 'grid' || (settings.gridSize ?? 5) <= LARGEST_MOVING;

// Small photos move a little more, or it would hardly show
const movingAmounts = (gridSize: number) =>
	gridSize <= 10 ? { zoom: 0.25, pan: 12.5 } : { zoom: 0.3125, pan: 18.75 };

/** Where a photo in the grid starts and ends its slow movement, or nothing if it stays still. */
export function gridMovement(settings: ClientSettingsDto, zoomIn: boolean, direction: number) {
	if (!settings.kenBurns || !canMove(settings)) return;
	const { zoom, pan } = movingAmounts(settings.gridSize ?? 5); // pan is in percent of the frame
	// The photo is always a little larger than its frame, so that no edge comes into it
	const small = 1.02 + pan / 100;
	const large = small + zoom;
	const half = pan / 2;
	const [x, y] = [[half, 0], [-half, 0], [0, half], [0, -half]][direction];
	return {
		from: `translate(${x}%, ${y}%) scale(${zoomIn ? small : large})`,
		to: `translate(${-x}%, ${-y}%) scale(${zoomIn ? large : small})`
	};
}

/**
 * The grid for a window. `gridSize` is the number of square frames along its longer side. Other
 * shapes have the same area, so the shape hardly changes how many photos there are.
 */
export function gridLayout(
	settings: ClientSettingsDto,
	width: number,
	height: number,
) {
	const { ratio } = frameShape(settings);
	const side = Math.max(
		Math.max(width, height) / (settings.gridSize ?? 5),
		Math.sqrt((width * height) / MAX_CELLS),
	);
	const columns = Math.max(1, Math.round(width / (side * Math.sqrt(ratio))));
	const rows = Math.max(1, Math.round(height / (side / Math.sqrt(ratio))));
	const allowed = settings.gridWideCells !== false;
	// Which photos may take two frames: wide ones side by side, or tall ones one above the other
	const doubles: "wide" | "tall" | "" =
		allowed && ratio < 1 && columns > 1
			? "wide"
			: allowed && ratio > 1 && rows > 1
				? "tall"
				: "";
	return { columns, rows, doubles };
}
