import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { validate } from '../state/validators';
import { applyDemoEdit, applyHandoffEdit, EditError, refUses } from './edits';
import { REPO } from './python';
import { buildHandoffTimeline } from './timeline';
import type { ClipSpec, DemoCardItem, DemoDoc, DemoSceneItem, HandoffDoc, RefShotSpec } from './types';

const handoff = () => JSON.parse(readFileSync(join(REPO, 'examples/acme-invoice-bot/handoff.json'), 'utf8')) as HandoffDoc;
const demo = () => JSON.parse(readFileSync(join(REPO, 'examples/acme-invoice-bot/demo.json'), 'utf8')) as DemoDoc;
const todo = () => JSON.parse(readFileSync(join(REPO, 'examples/todo-sample/demo.json'), 'utf8')) as DemoDoc;

describe('handoff edits', () => {
  it('trims a clip without touching the input and keeps _ keys and key order', () => {
    const doc = handoff();
    const before = JSON.stringify(doc);
    const next = applyHandoffEdit(doc, 1, { op: 'shot', scene: 1, shot: 1, patch: { in: 2.25 } });
    expect(JSON.stringify(doc)).toBe(before);
    const clip = next.videos[1].scenes[1].shots[1] as ClipSpec;
    expect(clip.in).toBe(2.25);
    expect(Object.keys(next)).toEqual(Object.keys(doc));
    expect(next._comment).toBe(doc._comment);
    expect(validate('handoff', next)).toEqual([]);
  });

  it('overrides a ref shot for one video only', () => {
    const next = applyHandoffEdit(handoff(), 0, { op: 'shot', scene: 0, shot: 1, patch: { out: 7 }, mode: 'override' });
    expect(next.videos[0].scenes[0].shots[1]).toEqual({ ref: 'THREAD', out: 7 });
    expect(next.shots?.THREAD.out).toBe(9);
  });

  it('changes the shared shot everywhere and drops this shot\'s override of that field', () => {
    const doc = handoff();
    const next = applyHandoffEdit(doc, 1, { op: 'shot', scene: 3, shot: 1, patch: { speed: 2 }, mode: 'shared' });
    expect(next.shots?.THREAD.speed).toBe(2);
    expect(next.videos[1].scenes[3].shots[1]).toEqual({ ref: 'THREAD' });
    const promoThread = buildHandoffTimeline(next, 0).shots[1];
    expect(promoThread.length).toBeCloseTo(4, 9);
  });

  it('asks for a mode before editing a ref shot', () => {
    expect(() => applyHandoffEdit(handoff(), 0, { op: 'shot', scene: 0, shot: 1, patch: { in: 2 } })).toThrow(EditError);
  });

  it('refuses an out point before the in point', () => {
    expect(() => applyHandoffEdit(handoff(), 1, { op: 'shot', scene: 1, shot: 1, patch: { out: 0.5 } })).toThrow(EditError);
  });

  it('splits a clip at a source time into two shots', () => {
    const next = applyHandoffEdit(handoff(), 1, { op: 'split', scene: 1, shot: 1, at: 5 });
    const [a, b] = next.videos[1].scenes[1].shots.slice(1) as ClipSpec[];
    expect([a.in, a.out, b.in, b.out]).toEqual([0.8, 5, 5, 10]);
  });

  it('splits a ref shot into two overrides of the same ref', () => {
    const next = applyHandoffEdit(handoff(), 0, { op: 'split', scene: 0, shot: 1, at: 4 });
    expect(next.videos[0].scenes[0].shots.slice(1)).toEqual([{ ref: 'THREAD', out: 4 }, { ref: 'THREAD', in: 4 }]);
    expect(validate('handoff', next)).toEqual([]);
  });

  it('moves a shot to another scene and blocks emptying a scene', () => {
    const next = applyHandoffEdit(handoff(), 0, { op: 'move', from: { scene: 1, shot: 1 }, to: { scene: 0, index: 0 } });
    expect((next.videos[0].scenes[0].shots[0] as RefShotSpec).ref).toBe('DRAFT');
    expect(() => applyHandoffEdit(handoff(), 0, { op: 'move', from: { scene: 2, shot: 0 }, to: { scene: 0, index: 0 } })).toThrow(EditError);
  });

  it('reorders inside a scene', () => {
    const next = applyHandoffEdit(handoff(), 0, { op: 'move', from: { scene: 1, shot: 0 }, to: { scene: 1, index: 2 } });
    expect(next.videos[0].scenes[1].shots.map((s) => (s as RefShotSpec).ref)).toEqual(['DRAFT', 'ASK']);
  });

  it('inserts raw takes, cards and named shots from the bin', () => {
    let doc = applyHandoffEdit(handoff(), 0, { op: 'insert', scene: 0, index: 1, item: { kind: 'raw', file: '09-new-thing-t1.mp4', duration: 2.5 } });
    expect(doc.videos[0].scenes[0].shots[1]).toEqual({ source: '09-new-thing-t1.mp4', in: 0, out: 2.5, speed: 1, screen: 'new thing' });
    doc = applyHandoffEdit(doc, 0, { op: 'insert', scene: 0, index: 0, item: { kind: 'shot', name: 'APPROVE' } });
    doc = applyHandoffEdit(doc, 0, { op: 'insert', scene: 0, index: 0, item: { kind: 'card', name: 'card-use' } });
    expect(doc.videos[0].scenes[0].shots.slice(0, 2)).toEqual([{ card: 'card-use', length: 3 }, { ref: 'APPROVE' }]);
    expect(validate('handoff', doc)).toEqual([]);
  });

  it('removes a shot, and the scene with its last shot', () => {
    const doc = handoff();
    const next = applyHandoffEdit(doc, 0, { op: 'remove', scene: 2, shot: 0 });
    expect(next.videos[0].scenes.map((s) => s.name)).not.toContain('Approve');
  });

  it('edits scene, video, card and brand fields', () => {
    let doc = applyHandoffEdit(handoff(), 0, { op: 'scene', scene: 0, patch: { name: 'Opening', voiceover: 'Short line.' } });
    doc = applyHandoffEdit(doc, 0, { op: 'video', patch: { label: '' } });
    doc = applyHandoffEdit(doc, 0, { op: 'card', name: 'card-end', patch: { subtitle: 'New subtitle' } });
    doc = applyHandoffEdit(doc, 0, { op: 'brand', patch: { accent: '#112233' } });
    expect(doc.videos[0].scenes[0]).toMatchObject({ name: 'Opening', voiceover: 'Short line.' });
    expect('label' in doc.videos[0]).toBe(false);
    expect(doc.cards?.['card-end'].subtitle).toBe('New subtitle');
    expect(doc.brand?.accent).toBe('#112233');
    expect(validate('handoff', doc)).toEqual([]);
  });

  it('moves and sizes a clip\'s on-screen text, and clears it back to the default', () => {
    const moved = applyHandoffEdit(handoff(), 1, { op: 'shot', scene: 1, shot: 1, patch: { textPos: [0.251234, 0.8], textSize: 56 } });
    const clip = moved.videos[1].scenes[1].shots[1] as ClipSpec;
    expect(clip.text_pos).toEqual([0.251, 0.8]);
    expect(clip.text_size).toBe(56);
    expect(validate('handoff', moved)).toEqual([]);
    const reset = applyHandoffEdit(moved, 1, { op: 'shot', scene: 1, shot: 1, patch: { textPos: null, textSize: null } });
    const back = reset.videos[1].scenes[1].shots[1] as ClipSpec;
    expect('text_pos' in back || 'text_size' in back).toBe(false);
  });

  it('edits a card\'s on-screen text without losing its length', () => {
    const next = applyHandoffEdit(handoff(), 1, { op: 'shot', scene: 1, shot: 0, patch: { text: 'Setup', textPos: [0.3, 0.2] } });
    expect(next.videos[1].scenes[1].shots[0]).toEqual({ card: 'card-setup', length: 3, text: 'Setup', text_pos: [0.3, 0.2] });
    expect(validate('handoff', next)).toEqual([]);
  });

  it('moves a card\'s text without dropping its text or screen', () => {
    const doc = handoff();
    const card = doc.videos[0].scenes[0].shots[0];
    const moved = applyHandoffEdit(doc, 0, { op: 'shot', scene: 0, shot: 0, patch: { textPos: [0.4, 0.6] } });
    expect(moved.videos[0].scenes[0].shots[0]).toEqual({ ...card, text_pos: [0.4, 0.6] });
  });

  it('sets a font on the text, bundled or the demo\'s own, and clears it back to the default', () => {
    const own = applyHandoffEdit(handoff(), 1, { op: 'shot', scene: 1, shot: 1, patch: { textFont: 'fonts/Brand Sans.woff2' } });
    expect((own.videos[1].scenes[1].shots[1] as ClipSpec).text_font).toBe('fonts/Brand Sans.woff2');
    expect(validate('handoff', own)).toEqual([]);
    expect(buildHandoffTimeline(own, 1).shots.find((s) => s.sceneIndex === 1 && s.shotIndex === 1)?.textFont).toBe('fonts/Brand Sans.woff2');
    const back = applyHandoffEdit(own, 1, { op: 'shot', scene: 1, shot: 1, patch: { textFont: null } });
    expect('text_font' in back.videos[1].scenes[1].shots[1]).toBe(false);
    expect(validate('handoff', { ...own, videos: [{ ...own.videos[1], scenes: [{ name: 'x', shots: [{ card: 'card-open', length: 1, text_font: '../x.ttf' }] }] }] }).length).toBeGreaterThan(0);
  });

  it('keeps a moved text inside the frame', () => {
    const moved = applyHandoffEdit(handoff(), 1, { op: 'shot', scene: 1, shot: 1, patch: { textPos: [1.4, -0.2] } });
    expect((moved.videos[1].scenes[1].shots[1] as ClipSpec).text_pos).toEqual([1, 0]);
  });

  it('shows the moved text on the timeline shot', () => {
    const moved = applyHandoffEdit(handoff(), 1, { op: 'shot', scene: 1, shot: 1, patch: { textPos: [0.3, 0.2], textSize: 60 } });
    const shot = buildHandoffTimeline(moved, 1).shots.find((s) => s.sceneIndex === 1 && s.shotIndex === 1);
    expect(shot?.textPos).toEqual([0.3, 0.2]);
    expect(shot?.textSize).toBe(60);
  });

  it('counts the uses of a named shot', () => {
    expect(refUses(handoff(), 'THREAD')).toBe(2);
  });
});

describe('demo.json edits', () => {
  it('trims into the trim pair and captions into caption', () => {
    const next = applyDemoEdit(demo(), { op: 'shot', scene: 1, shot: 0, patch: { in: 1.5, text: 'New caption' } });
    expect(next.sequence[1]).toMatchObject({ trim: [1.5, 9], caption: 'New caption' });
    expect(validate('demo', next)).toEqual([]);
  });

  it('changes a card\'s title or length without dropping the other', () => {
    const doc = demo();
    const index = doc.sequence.findIndex((item) => 'card' in item);
    const card = doc.sequence[index];
    const titled = applyDemoEdit(doc, { op: 'shot', scene: index, shot: 0, patch: { screen: 'New title' } }).sequence[index];
    expect(titled).toEqual({ ...card, title: 'New title' });
    const longer = applyDemoEdit(doc, { op: 'shot', scene: index, shot: 0, patch: { length: 4 } }).sequence[index];
    expect(longer).toEqual({ ...card, duration: 4 });
  });

  it('moves a caption pill without dropping its caption or speed', () => {
    const doc = demo();
    const item = doc.sequence[1];
    const moved = applyDemoEdit(doc, { op: 'shot', scene: 1, shot: 0, patch: { textPos: [0.5, 0.3] } }).sequence[1];
    expect(moved).toEqual({ ...item, caption_pos: [0.5, 0.3] });
  });

  it('sets the caption pill font into caption_font', () => {
    const next = applyDemoEdit(demo(), { op: 'shot', scene: 1, shot: 0, patch: { textFont: 'geist' } });
    expect((next.sequence[1] as DemoSceneItem).caption_font).toBe('geist');
    expect(validate('demo', next)).toEqual([]);
  });

  it('moves a caption pill into caption_pos', () => {
    const next = applyDemoEdit(demo(), { op: 'shot', scene: 1, shot: 0, patch: { textPos: [0.5, 0.3] } });
    expect((next.sequence[1] as DemoSceneItem).caption_pos).toEqual([0.5, 0.3]);
    expect(validate('demo', next)).toEqual([]);
    const reset = applyDemoEdit(next, { op: 'shot', scene: 1, shot: 0, patch: { textPos: null } });
    expect('caption_pos' in reset.sequence[1]).toBe(false);
  });

  it('edits the first callout\'s text, position and font on an item with callouts, adding no caption', () => {
    const doc = todo();
    const item = doc.sequence[1] as DemoSceneItem;
    const two = { ...item, callouts: [...(item.callouts ?? []), { at: 5, dur: 3, text: 'Second pill' }] };
    doc.sequence[1] = two;
    const next = applyDemoEdit(doc, { op: 'shot', scene: 1, shot: 0, patch: { text: 'New pill', textPos: [0.5, 0.3], textFont: 'geist' } });
    const edited = next.sequence[1] as DemoSceneItem;
    expect(edited).toEqual({ ...two, callouts: [{ ...two.callouts[0], text: 'New pill', pos: [0.5, 0.3], font: 'geist' }, two.callouts[1]] });
    expect(Object.keys(edited).some((k) => k.startsWith('caption'))).toBe(false);
    expect(validate('demo', next)).toEqual([]);
    const reset = applyDemoEdit(next, { op: 'shot', scene: 1, shot: 0, patch: { textPos: null, textFont: null } });
    expect((reset.sequence[1] as DemoSceneItem).callouts?.[0]).toEqual({ ...two.callouts[0], text: 'New pill' });
  });

  it('removes the first callout when its text is cleared, and drops callouts when it was the only one', () => {
    const doc = todo();
    const item = doc.sequence[1] as DemoSceneItem;
    const next = applyDemoEdit(doc, { op: 'shot', scene: 1, shot: 0, patch: { text: '' } });
    const { callouts: _callouts, ...rest } = item;
    expect(next.sequence[1]).toEqual(rest);
    expect(validate('demo', next)).toEqual([]);
    const second = { at: 5, text: 'Second pill' };
    doc.sequence[1] = { ...item, callouts: [...(item.callouts ?? []), second] };
    const kept = applyDemoEdit(doc, { op: 'shot', scene: 1, shot: 0, patch: { text: '' } });
    expect((kept.sequence[1] as DemoSceneItem).callouts).toEqual([second]);
  });

  describe('pill timing', () => {
    const withTwo = () => {
      const doc = todo();
      const item = doc.sequence[1] as DemoSceneItem;
      item.callouts = [{ ...item.callouts![0], pos: [0.4, 0.2], font: 'geist' }, { at: 5, dur: 3, text: 'Second pill' }];
      item.voiceover = 'Type it, then press Enter.';
      return doc;
    };

    it('sets only the first callout\'s at to a word cue and leaves the rest alone', () => {
      const doc = withTwo();
      const before = doc.sequence[1] as DemoSceneItem;
      const next = applyDemoEdit(doc, { op: 'cue', scene: 1, at: { word: 'press', offset: -0.2 } });
      const item = next.sequence[1] as DemoSceneItem;
      expect(item.callouts![0]).toEqual({ ...before.callouts![0], at: { word: 'press', offset: -0.2 } });
      expect(item.callouts![1]).toEqual(before.callouts![1]);
      expect({ ...item, callouts: undefined }).toEqual({ ...before, callouts: undefined });
      expect(validate('demo', next)).toEqual([]);
    });

    it('switching to seconds drops word, nth and offset', () => {
      const cued = applyDemoEdit(withTwo(), { op: 'cue', scene: 1, at: { word: 'it', nth: 2, offset: 0.5 } });
      const timed = applyDemoEdit(cued, { op: 'cue', scene: 1, at: 1.2 });
      expect((timed.sequence[1] as DemoSceneItem).callouts![0].at).toBe(1.2);
      expect(JSON.stringify((timed.sequence[1] as DemoSceneItem).callouts![0])).not.toMatch(/word|nth|offset/);
    });

    it('leaves the input untouched, so undo can restore it', () => {
      const doc = withTwo();
      const snapshot = JSON.stringify(doc);
      const next = applyDemoEdit(doc, { op: 'cue', scene: 1, at: { word: 'enter' } });
      expect(JSON.stringify(doc)).toBe(snapshot);
      expect(JSON.stringify(applyDemoEdit(next, { op: 'cue', scene: 1, at: (doc.sequence[1] as DemoSceneItem).callouts![0].at }))).toBe(snapshot);
    });

    it('refuses an item with no callout', () => {
      expect(() => applyDemoEdit(demo(), { op: 'cue', scene: 1, at: 1 })).toThrow(EditError);
    });

    it('a document with only numeric at is byte-identical after an edit that does not touch timing', () => {
      const doc = todo();
      const item = doc.sequence[1] as DemoSceneItem;
      const same = applyDemoEdit(doc, { op: 'shot', scene: 1, shot: 0, patch: { text: item.callouts![0].text } });
      expect(JSON.stringify(same)).toBe(JSON.stringify(doc));
    });
  });

  it('still writes caption and caption_pos on an item without callouts', () => {
    const doc = demo();
    const item = doc.sequence[1] as DemoSceneItem;
    expect(item.callouts).toBeUndefined();
    const next = applyDemoEdit(doc, { op: 'shot', scene: 1, shot: 0, patch: { text: 'Plain caption', textPos: [0.5, 0.3] } });
    expect(next.sequence[1]).toEqual({ ...item, caption: 'Plain caption', caption_pos: [0.5, 0.3] });
    expect(validate('demo', next)).toEqual([]);
  });

  it('splits a scene item, giving the second half a new scene id', () => {
    const next = applyDemoEdit(demo(), { op: 'split', scene: 1, shot: 0, at: 5 });
    const [a, b] = next.sequence.slice(1, 3) as DemoSceneItem[];
    expect(a.trim).toEqual([1, 5]);
    expect(b).toMatchObject({ scene: '01b', trim: [5, 9] });
    expect(validate('demo', next)).toEqual([]);
  });

  it('adds a take from the bin as a scene item', () => {
    const next = applyDemoEdit(demo(), { op: 'insert', scene: 0, index: 1, item: { kind: 'raw', file: '07-missing-amount-t1.mp4', duration: 12 } });
    expect(next.sequence[1]).toEqual({ scene: '07', stem: '07-missing-amount', take: 1 });
    expect(() => applyDemoEdit(demo(), { op: 'insert', scene: 0, index: 1, item: { kind: 'raw', file: 'Screen Recording.mov', duration: 3 } })).toThrow(EditError);
  });

  it('reorders items', () => {
    const next = applyDemoEdit(demo(), { op: 'move', from: { scene: 0, shot: 0 }, to: { scene: 1, index: 1 } });
    expect(next.sequence.slice(0, 2).map((i) => ('card' in i ? i.card : i.scene))).toEqual(['01', 'intro']);
  });

  it('gives every half of a twice-split card its own name', () => {
    let doc = applyDemoEdit(demo(), { op: 'split', scene: 0, shot: 0, at: 1 });
    doc = applyDemoEdit(doc, { op: 'split', scene: 0, shot: 0, at: 0.5 });
    const names = doc.sequence.slice(0, 3).map((i) => ('card' in i ? i.card : ''));
    expect(new Set(names).size).toBe(3);
    expect(names[0]).toBe('intro');
    expect(validate('demo', doc)).toEqual([]);
  });

  it('gives a duplicated card a new name and a duplicated scene a new id', () => {
    const card = applyDemoEdit(demo(), { op: 'addScene', after: 0 });
    const [a, b] = card.sequence.slice(0, 2) as DemoCardItem[];
    expect(b.card).not.toBe(a.card);
    expect(b.title).toBe(a.title);
    const scene = applyDemoEdit(demo(), { op: 'addScene', after: 1 });
    const [c, d] = scene.sequence.slice(1, 3) as DemoSceneItem[];
    expect(d.scene).not.toBe(c.scene);
    expect(d.stem).toBe(c.stem);
    expect(validate('demo', scene)).toEqual([]);
  });

  it('splits a card without a duration at its kind\'s default length', () => {
    const doc: DemoDoc = { title: 'T', sequence: [{ card: 'open', title: 'Open', subtitle: 'Hero' }, { scene: '01', stem: '01-x', take: 1 }] };
    const next = applyDemoEdit(doc, { op: 'split', scene: 0, shot: 0, at: 1 });
    expect(next.sequence.slice(0, 2).map((i) => ('card' in i ? i.duration : null))).toEqual([1, 2]);
  });

  it('keeps the end card\'s outro out of its duration when its length changes', () => {
    const base = demo();
    const last = base.sequence.length - 1;
    // The house ends on the card (no outro); a look with a sweep gives the end card an outro.
    const doc = { ...base, sequence: base.sequence.map((item, i) => (i === last ? { ...item, outro: 5 } : item)) };
    const next = applyDemoEdit(doc, { op: 'shot', scene: last, shot: 0, patch: { length: 9 } });
    expect((next.sequence[last] as DemoCardItem).duration).toBe(4);
    const plain = applyDemoEdit(base, { op: 'shot', scene: last, shot: 0, patch: { length: 9 } });
    expect((plain.sequence[last] as DemoCardItem).duration).toBe(9);
    expect(() => applyDemoEdit(doc, { op: 'split', scene: last, shot: 0, at: 5 })).toThrow(EditError);
  });
});
