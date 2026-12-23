// node draw.mjs --ygocarder DIR --jobs jobs.json --art DIR --out DIR [--workers 4] [--size 561x818] [--quality 0.85] [--keep]
// Draws <name>.jpg for every job, using <art>/<passcode>.jpg. done.json in the output folder remembers what each image
// was drawn from, so a second run only draws what changed. Images of older texts are removed, unless --keep is given.
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { parseArgs } from 'node:util';

const { chromium } = createRequire(import.meta.url)('playwright');
const { values: a } = parseArgs({ options: {
	ygocarder: { type: 'string' }, jobs: { type: 'string' }, art: { type: 'string' }, out: { type: 'string' },
	workers: { type: 'string', default: '4' }, size: { type: 'string', default: '561x818' },
	quality: { type: 'string', default: '0.85' }, port: { type: 'string', default: '3112' },
	keep: { type: 'boolean', default: false },
} });
const [width, height] = a.size.split('x').map(Number);
const look = `${a.size} ${a.quality}`;
mkdirSync(a.out, { recursive: true });
const doneFile = `${a.out}/done.json`;
const done = existsSync(doneFile) ? JSON.parse(readFileSync(doneFile, 'utf8')) : {};
const save = () => { writeFileSync(`${doneFile}.tmp`, JSON.stringify(done)); renameSync(`${doneFile}.tmp`, doneFile); };
const jobs = JSON.parse(readFileSync(a.jobs, 'utf8'));
const names = new Map(jobs.map(j => [String(j.id), j.name]));
for (const name of a.keep ? [] : Object.keys(done)) {
	const wanted = names.get(name.split('-')[0]);
	if (wanted && wanted !== name) { rmSync(`${a.out}/${name}.jpg`, { force: true }); delete done[name]; }
}
const queue = jobs.filter(j => done[j.name] !== `${j.mark} ${look}` || !existsSync(`${a.out}/${j.name}.jpg`));
const total = queue.length;
console.log(`${total} to draw`);

const server = spawn('npx', ['vite', '--port', a.port, '--strictPort'], { cwd: a.ygocarder, stdio: 'ignore', detached: true });
const url = `http://localhost:${a.port}/ygocarder/domain-draw.html`;
for (let i = 0; ; ++i) {
	if (await fetch(url).then(r => r.ok, () => false)) break;
	if (i > 100) throw new Error('ygocarder did not start');
	await new Promise(r => setTimeout(r, 200));
}

const failed = [];
let count = 0;
const browser = await chromium.launch();
const open = async () => {
	const page = await browser.newPage();
	page.problems = [];
	page.on('console', m => m.type() === 'error' && page.problems.push(m.text()));
	page.on('requestfailed', r => page.problems.push(`${r.url()} ${r.failure()?.errorText}`));
	page.on('response', r => r.status() >= 400 && page.problems.push(`${r.status()} ${r.url()}`));
	await page.goto(url);
	await page.waitForFunction(() => window.fontCount > 0, null, { timeout: 30000 })
		.catch(() => { throw new Error(`the drawing page did not start: ${page.problems.join('; ')}`); });
	page.problems.length = 0;
	return page;
};
const work = async () => {
	let page = await open();
	for (let job; (job = queue.shift());) {
		let error;
		try {
			const file = `${a.art}/${job.id}.jpg`;
			if (!existsSync(file)) throw new Error('no art');
			page.problems.length = 0;
			const art = `data:image/jpeg;base64,${readFileSync(file).toString('base64')}`;
			const result = await Promise.race([
				page.evaluate(j => window.drawCard(j), { card: job.card, art, width, height, quality: Number(a.quality) }),
				new Promise((_, no) => setTimeout(() => no(new Error('too slow')), 30000)),
			]);
			error = result.error ?? page.problems[0];
			if (!error) {
				// a web server may be giving out this folder: never show half an image
				writeFileSync(`${a.out}/${job.name}.part`, Buffer.from(result.image.split(',')[1], 'base64'));
				renameSync(`${a.out}/${job.name}.part`, `${a.out}/${job.name}.jpg`);
				done[job.name] = `${job.mark} ${look}`;
			}
		} catch (e) {
			error = String(e);
			if (error !== 'Error: no art') {
				// a busy machine can be too slow once: try again at the end
				if (!job.again) { queue.push({ ...job, again: true }); error = null; --count; }
				await page.close().catch(() => {});
				page = await open();
			}
		}
		if (error) failed.push(`${job.id} ${job.card.name}: ${error}`);
		if (++count % 200 === 0) { save(); console.log(`${count}/${total}`); }
	}
};
try {
	await Promise.all(Array.from({ length: Math.min(Number(a.workers), total) }, work));
} finally {
	save();
	await browser.close();
	process.kill(-server.pid);
}
console.log(`${total - failed.length} drawn, ${failed.length} failed`);
failed.forEach(f => console.log(f));
process.exit(failed.length ? 1 : 0);
