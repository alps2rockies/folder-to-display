// Makes ../icons.json.gz, which the admin page searches for the icons of favorites:
//   npm pack @mdi/svg@7.4.47 && tar xf mdi-svg-7.4.47.tgz && node make-icons.mjs package && rm -r package mdi-svg-7.4.47.tgz
// Each icon is [name, other words for it, its path, the path of its outline or an empty text].
import { readFileSync, writeFileSync } from 'node:fs';
import { gzipSync } from 'node:zlib';

const from = process.argv[2];
// Drawn for this app
const OWN = [
	['party', 'celebration birthday confetti popper', 'M8.1 7.6L5.5 13.2C6.6 15.4 8.7 17.5 10.8 18.5L16.4 15.9C15.5 12.3 11.7 8.5 8.1 7.6ZM4.7 14.9L2.1 20.5C1.8 21.3 2.7 22.2 3.5 21.9L9.1 19.3C7.3 18.2 5.7 16.6 4.7 14.9ZM10.6 2L12.2 1.6C13.2 4 13 6.3 11.7 8.4L10.3 7.5C11.3 5.8 11.4 4 10.6 2ZM13 10L18.8 4.2L20 5.4L14.2 11.2ZM15.6 12.4C17.7 11 20 10.8 22.4 11.8L22 13.4C20 12.6 18.2 12.7 16.5 13.8ZM16 1.8A1.2 1.2 0 1 0 16 4.2A1.2 1.2 0 1 0 16 1.8ZM21 7.2A1.2 1.2 0 1 0 21 9.6A1.2 1.2 0 1 0 21 7.2ZM6.2 2.8A1.2 1.2 0 1 0 6.2 5.2A1.2 1.2 0 1 0 6.2 2.8ZM20 16.4A1.2 1.2 0 1 0 20 18.8A1.2 1.2 0 1 0 20 16.4Z', ''],
	['high-heel', 'shoe shoes fashion pump', 'M4.6 2.6C3 3.7 2 5.3 2 7.2C2 9.6 2.9 11.6 3 14.5L3.3 21H4.3L4.6 13.4C4.7 11.9 5.9 11.6 7 12.7C8.6 14.3 9 16.5 10.2 18.6C11.2 20.4 12.5 21 14.5 21C17 21 19.8 20.8 21.9 20.3C22.9 20 22.8 18.9 21.8 18.5L16.6 16.2C15.6 17.4 13.2 17.4 12.1 15.8C9.9 12.4 8.6 6.4 4.6 2.6Z', '']
];

const all = JSON.parse(readFileSync(`${from}/meta.json`, 'utf8')).filter((x) => !x.deprecated); // those are mostly brands
const names = new Set(all.map((x) => x.name));
const path = (name) => readFileSync(`${from}/svg/${name}.svg`, 'utf8').match(/ d="([^"]+)"/)[1];
const icons = all
	.filter(({ name }) => !(name.endsWith('-outline') && names.has(name.slice(0, -8))))
	.map(({ name, aliases, tags }) => [
		name,
		[...aliases, ...tags].join(' ').replace(/[-/]/g, ' ').toLowerCase(),
		path(name),
		names.has(`${name}-outline`) ? path(`${name}-outline`) : ''
	]);
const clash = OWN.find(([name]) => names.has(name));
if (clash) throw new Error(`There is another icon named ${clash[0]}`);
writeFileSync('../icons.json.gz', gzipSync(JSON.stringify([...OWN, ...icons]), { level: 9 }));
console.log(`${OWN.length + icons.length} icons`);
