/**
 * Draws one card at a time with ygocarder's own drawing hook, without its editor. setup.sh copies this file into a
 * checkout of ygocarder; draw.mjs calls window.drawCard().
 */
import { useEffect, useRef, useState } from 'react';
import ReactDOM from 'react-dom';
import { CanvasConst, Card, getArtCanvasCoordinate, getEmptyCard, MasterSeriesCanvas } from 'src/model';
import { useCard } from 'src/service/use-card';
import { useMasterSeriDrawer } from 'src/service/use-master-seri';

type Job = { card: Partial<Card>, art: string, width: number, height: number, quality: number };
type Result = { image?: string, error?: string };

const { width: W, height: H } = CanvasConst;
const LAYERS = [
    'frame', 'name', 'cardIcon', 'pendulumScale', 'pendulumEffect', 'type', 'effect', 'stat', 'setId',
    'password', 'creator', 'sticker', 'finish', 'export', 'preview',
    'artwork', 'attribute', 'background', 'iconImage', 'overlay',
];
const canvasMap: Record<string, { current: HTMLCanvasElement | null }> = { lightboxRef: { current: null } };
LAYERS.forEach(name => {
    const canvas = document.createElement('canvas');
    canvas.width = W;
    canvas.height = H;
    canvasMap[`${name}CanvasRef`] = { current: canvas };
});

/** Pendulum art is as tall as both text boxes on most cards; those boxes are then see-through, as in print. */
const SEE_THROUGH = { pendulum: 72, text: 88 };
const loadArt = async (url: string, isPendulum: boolean) => {
    const image = new Image();
    image.src = url;
    await image.decode();
    const { naturalWidth: w, naturalHeight: h } = image;
    const opacity = isPendulum && w / h < 1 ? SEE_THROUGH : {};
    const { ratio } = getArtCanvasCoordinate(isPendulum, opacity);
    /** Largest part of the art with the shape of its window: centred sideways, from the top for pendulums */
    const width = Math.min(w, h * ratio);
    const height = width / ratio;
    const canvas = canvasMap.artworkCanvasRef.current!;
    canvas.width = Math.round(width);
    canvas.height = Math.round(height);
    canvas.getContext('2d')!.drawImage(
        image, (w - width) / 2, isPendulum ? 0 : (h - height) / 2, width, height, 0, 0, canvas.width, canvas.height,
    );
    return opacity;
};

let start: (job: Job) => Promise<Result>;
const Drawer = () => {
    const [count, setCount] = useState(0);
    const done = useRef<(() => void) | null>(null);
    const { onExport } = useMasterSeriDrawer(true, canvasMap as unknown as MasterSeriesCanvas, {
        imageChangeCount: count,
        isInitializing: count === 0,
        language: {} as never,
        globalScale: 1,
    });
    start = async ({ card, art, width, height, quality }) => {
        const opacity = await loadArt(art, !!card.isPendulum);
        const full = { ...getEmptyCard(), ...card, id: card.password! };
        full.opacity = { ...full.opacity, ...opacity };
        await new Promise<void>(resolve => {
            done.current = resolve;
            ReactDOM.unstable_batchedUpdates(() => {
                useCard.setState({ card: full });
                setCount(n => n + 1);
            });
        });
        const small = document.createElement('canvas');
        small.width = width;
        small.height = height;
        const ctx = small.getContext('2d')!;
        ctx.imageSmoothingQuality = 'high';
        ctx.drawImage(canvasMap.exportCanvasRef.current!, 0, 0, width, height);
        return { image: small.toDataURL('image/jpeg', quality) };
    };
    /** Runs after the effects of the hook, which only register what has to be drawn */
    useEffect(() => {
        if (count === 0) return;
        const { isPendulum, opacity, pendulumSize } = useCard.getState().card;
        onExport({
            isPendulum, opacity, pendulumSize,
            isRelevant: () => true, onError: () => {}, onSuccess: () => {},
        }).then(() => done.current?.());
    }, [count]);
    return null;
};

(async () => {
    ReactDOM.render(<Drawer />, document.getElementById('root'));
    const fonts = await Promise.all([...document.fonts].map(font => font.load()));
    Object.assign(window, {
        fontCount: fonts.length,
        drawCard: (job: Job) => start(job).catch(e => ({ error: String(e) })),
    });
})();
