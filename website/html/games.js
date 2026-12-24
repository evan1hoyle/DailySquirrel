// The games. Each one calls begin() at the start and end() with the score; XP is counted on the server.
const random = (low, high) => low + Math.random() * (high - low);

let level; // the latest known, across all the games

// ---- Leaderboard ----
const boardPick = $('board');
let boards;
function showBoard() {
    if (!boards) return;
    const id = boardPick.value, { top, you, players } = boards[id], unit = id === 'xp' ? ' XP' : '';
    $('board-list').replaceChildren(...top.map((row) => {
        const item = document.createElement('li');
        item.classList.toggle('you', row.you);
        for (const text of [['🥇', '🥈', '🥉'][row.place - 1] || row.place, row.username + (row.you ? ' (you)' : ''), row.score.toLocaleString() + unit]) {
            const part = document.createElement('span');
            part.textContent = text;
            item.append(part);
        }
        item.firstChild.setAttribute('aria-label', `Place ${row.place}`);
        return item;
    }));
    $('board-you').textContent = !top.length ? 'Nobody is on this board yet. It could be you.'
        : you ? `You are number ${you.place} of ${players}, with ${you.score.toLocaleString()}${unit}.`
            : id === 'xp' ? 'Play a game to earn XP and get on the board.' : 'Play this game to get on the board.';
}
async function loadBoards() {
    try {
        if (!await whoami()) return;
        boards = (await api('leaderboard')).boards;
        showBoard();
    } catch (error) {
        $('board-you').textContent = error.message;
    }
}
boardPick.append(...Object.entries(GAME_NAMES).map(([id, name]) => new Option(name, id)));
boardPick.addEventListener('change', showBoard);
loadBoards();


function setUp(id) {
    const card = $(id), part = (name) => card.querySelector('.' + name);
    const game = { id, card, part, arena: part('arena'), start: part('start'), playing: false, score: 0 };
    let best = Number(store.get('chester-best-' + id)) || 0, started;
    part('best').textContent = best;
    whoami().then((user) => {
        if (user) part('best').textContent = best = user.best[id] || 0;
    });
    game.add = (points) => { game.score += points; part('score').textContent = Math.floor(game.score); };
    game.begin = () => {
        game.playing = true;
        game.score = 0;
        game.add(0);
        game.start.hidden = true;
        part('result').textContent = '';
        started = whoami().then((user) => user && api('play/start', { game: id }));
        started.catch(() => {});
    };
    game.end = async (words) => {
        game.playing = false;
        const score = Math.floor(game.score), record = score > best, result = part('result');
        game.start.textContent = 'Play again';
        game.start.hidden = false;
        if (record) part('best').textContent = best = score;
        const summary = `${words}${record ? ' New best!' : ''}`;
        result.textContent = summary;
        const user = await whoami();
        if (!user) {
            store.set('chester-best-' + id, best);
            return;
        }
        try {
            await started;
            const { earned, user: now } = await api('play/finish', { game: id, score });
            showUser({ ...user, ...now });
            loadBoards();
            result.textContent = `${summary} ${earned ? `+${earned} XP` : score ? 'You have earned all the XP you can today.' : ''}`;
            if (now.level > (level ?? user.level)) result.textContent += ` You are now level ${now.level}: ${now.title}!`;
            level = now.level;
        } catch (error) {
            result.textContent = `${summary} XP was not saved: ${error.message}`;
        }
    };
    // Calls step(seconds, now) every frame until the game ends.
    game.loop = (step) => {
        let last = performance.now();
        const frame = (now) => {
            if (!game.playing) return;
            const seconds = Math.min((now - last) / 1000, 0.05);
            last = now;
            step(seconds, now);
            requestAnimationFrame(frame);
        };
        requestAnimationFrame(frame);
    };
    game.thing = (text, name = '') => {
        const element = document.createElement(name === 'willow' ? 'img' : 'div');
        element.className = 'thing ' + name;
        if (name === 'willow') Object.assign(element, { src: 'pics/willow.svg', alt: '', draggable: false });
        else element.textContent = text;
        game.arena.append(element);
        return element;
    };
    return game;
}
const move = (element, x, y, flip = false) => { element.style.transform = `translate(${x}px, ${y}px)${flip ? ' scaleX(-1)' : ''}`; };

// ---- Fence Run ----
{
    const game = setUp('fence'), hero = game.part('hero'), killer = game.part('killer');
    const HERO_X = 90, ground = () => game.arena.clientHeight - 40;
    let height, speed, things, next, time, falling;
    // Killer has no depth perception: every few seconds she pounces, and lands well short.
    const chase = () => {
        const pounce = Math.max(0, (time % 3.6) - 2.9) / 0.7, leap = Math.sin(pounce * Math.PI);
        move(killer, 4 + 6 * Math.sin(time * 3) + 20 * leap, ground() - (pounce ? 34 * leap : Math.abs(Math.sin(time * 9)) * 8));
    };
    const rest = () => { move(hero, HERO_X, ground(), true); move(killer, 4, ground()); };
    rest();
    const jump = () => { if (game.playing && height === 0) falling = -600; };
    game.start.addEventListener('click', () => {
        things?.forEach((t) => t.element.remove());
        height = falling = time = 0;
        things = [];
        next = 1;
        game.begin();
        game.loop((seconds) => {
            time += seconds;
            speed = Math.min(230 + time * 5, 480);
            if (falling || height) {
                height = Math.max(0, height - falling * seconds);
                falling = height ? falling + 1800 * seconds : 0;
            }
            move(hero, HERO_X, ground() - height, true);
            chase();
            if (time > next) {
                const willow = game.score > 3 && Math.random() < 0.3;
                things.push({ element: game.thing(willow ? '' : ['🪵', '🪨', '🪴'][Math.floor(Math.random() * 3)], willow ? 'willow' : ''), x: game.arena.clientWidth + 10, willow });
                next = time + random(1.15, 2);
            }
            for (const thing of [...things]) {
                thing.x -= speed * (thing.willow ? 1.25 : 1) * seconds;
                move(thing.element, thing.x, ground() + (thing.willow ? 0 : 13));
                if (Math.abs(thing.x - HERO_X - 4) < 24 && height < 24) {
                    return game.end(thing.willow ? `Willow was waiting. You cleared ${game.score}.` : `You tripped. Killer pounced, missed by a yard and licked the fence. You cleared ${game.score}.`);
                }
                if (thing.x < HERO_X - 34) {
                    if (!thing.counted) { thing.counted = true; game.add(1); }
                    if (thing.x < -40) { thing.element.remove(); things = things.filter((t) => t !== thing); }
                }
            }
        });
    });
    game.arena.addEventListener('pointerdown', jump);
    addEventListener('keydown', (event) => {
        if (!game.playing || (event.code !== 'Space' && event.key !== 'ArrowUp')) return;
        event.preventDefault();
        jump();
    });
    addEventListener('resize', () => { if (!game.playing) rest(); });
}

// ---- Feeder Raid ----
{
    const game = setUp('feeder'), grab = game.part('grab'), emily = game.part('emily'), warning = game.part('warning');
    let holding = false, state, since, until, time;
    const SCENES = { away: ['🏠', ''], near: ['👣', 'Footsteps...'], watching: ['👧', 'Emily is looking!'] };
    const enter = (name, seconds) => {
        state = name;
        since = time;
        until = time + seconds;
        [emily.textContent, warning.textContent] = SCENES[name];
    };
    const hold = (on) => { holding = on && game.playing; game.arena.classList.toggle('busy', holding); };
    const over = (words, seen) => {
        hold(false);
        grab.disabled = true;
        game.arena.classList.toggle('seen', seen);
        game.end(words);
    };
    game.start.addEventListener('click', () => {
        time = 0;
        game.arena.classList.remove('seen');
        grab.disabled = false;
        game.begin();
        enter('away', random(1.5, 3));
        game.loop((seconds) => {
            time += seconds;
            if (holding && state !== 'watching') game.add(5 * seconds);
            // A short grace period, because nobody can let go instantly.
            if (holding && state === 'watching' && time > since + 0.3) {
                return over(`"Hey! Shoo!" You got away with ${Math.floor(game.score)} seeds.`, true);
            }
            if (time >= 45) return over(`A perfect raid: ${Math.floor(game.score)} seeds.`, false);
            if (time < until) return;
            if (state === 'away') enter('near', random(0.5, 1));
            else if (state === 'near') {
                // Sometimes it is nothing.
                if (Math.random() < 0.2) enter('away', random(0.8, 2));
                else enter('watching', random(0.9, 1.9));
            } else enter('away', random(1, 3.2));
        });
    });
    grab.addEventListener('pointerdown', (event) => { grab.setPointerCapture(event.pointerId); hold(true); });
    for (const name of ['pointerup', 'pointercancel', 'lostpointercapture']) grab.addEventListener(name, () => hold(false));
    grab.addEventListener('contextmenu', (event) => event.preventDefault());
    addEventListener('keydown', (event) => { if (game.playing && event.code === 'Space') { event.preventDefault(); hold(true); } });
    addEventListener('keyup', (event) => { if (event.code === 'Space') hold(false); });
    addEventListener('blur', () => hold(false));
}

// ---- Shoes From the Sky ----
{
    const game = setUp('luna'), { arena } = game, hero = game.part('hero'), luna = game.part('luna'), shoe = game.part('shoe'), warning = game.part('warning'), guide = game.part('guide'), zones = [...arena.querySelectorAll('.zone')];
    const SHOES = ['👟', '👞', '🥾', '👠', '🩴'], EDGE = 24, CAUGHT = 58, CLEAR = 57, HERO = 32, FALL = 0.45, RUN = 0.8, SHELF = 14;
    const width = () => arena.clientWidth, floor = () => arena.clientHeight, side = () => (right ? width() - EDGE : EDGE);
    // Positions are the middles of things. state is aiming, falling, running (Luna is looking up), missed or lunging.
    let right = false, at, shoeX, heading, state, clock, left, near, message, lungeFrom, lunged, stride;
    const say = (words, seconds = 1) => { warning.textContent = words; message = seconds; };
    const draw = (heroX = side(), flip = !right, shoeY = SHELF) => {
        move(hero, heroX - 20, floor() - 41, flip);
        move(luna, at - 42, floor() - 46);
        move(shoe, shoeX - 13, shoeY);
        // The green patches are where a shoe works: beside Luna, but not on Chester.
        const aiming = state === 'aiming', good = aiming && fits();
        zones.forEach((zone, i) => {
            let from = Math.max(0, i ? at + CLEAR : at - reach()), to = Math.min(width(), i ? at + reach() : at - CLEAR);
            if (right) to = Math.min(to, side() - HERO); else from = Math.max(from, side() + HERO);
            zone.hidden = !aiming || to - from < 6;
            zone.style.width = `${Math.max(0, to - from)}px`;
            move(zone, from, floor() - 12);
        });
        guide.hidden = !aiming;
        guide.style.height = `${floor() - 47}px`;
        guide.classList.toggle('good', good);
        shoe.classList.toggle('good', good);
        move(guide, shoeX - (good ? 2.5 : 1.5), 47);
    };
    const rest = () => { right = false; at = width() / 2; shoeX = width() / 4; state = 'aiming'; draw(); };
    const newShoe = () => { state = 'aiming'; shoe.textContent = SHOES[Math.floor(Math.random() * SHOES.length)]; };
    const reach = () => CLEAR + Math.max(44, Math.min(110, width() * 0.2)) * Math.max(0.6, 1 - game.score * 0.035); // how far away she still notices a shoe; less as the score climbs
    const fits = () => Math.abs(shoeX - at) >= CLEAR && Math.abs(shoeX - at) <= reach() && Math.abs(shoeX - side()) >= HERO;
    // A wrong click brings Luna most of the way to Chester, with just enough room for one good shoe. A second one before he slips past brings her all the way.
    const lunge = (words) => { say(words, 1.4); state = 'lunging'; clock = 0; lungeFrom = at; stride = lunged ? 1 : 0.7; lunged = true; };
    const drop = () => {
        if (!game.playing || state !== 'aiming') return;
        const away = Math.abs(shoeX - at);
        if (lunged && clock < 0.9 && !fits()) return; // an accidental double tap
        if (away < CLEAR) return lunge('Not on her! Now she is coming!');
        if (Math.abs(shoeX - side()) < HERO) return lunge('Not on me! Now she is coming!');
        near = away <= reach() + 10; // a little late still counts
        state = 'falling';
        clock = 0;
    };
    const over = (words) => { warning.textContent = ''; game.end(words); };
    rest();
    game.start.addEventListener('click', () => {
        rest();
        heading = 1;
        left = 3;
        message = 0;
        lunged = false;
        luna.classList.remove('dazed');
        game.part('shoes').textContent = '👟'.repeat(left);
        warning.textContent = '';
        newShoe();
        game.begin();
        game.loop((seconds) => {
            clock += seconds;
            if (message > 0 && (message -= seconds) <= 0) warning.textContent = '';
            if (state === 'aiming') {
                shoeX += heading * (width() - 32) / Math.max(1.1, 2.6 - game.score * 0.12) * seconds;
                if (shoeX > width() - 16 || shoeX < 16) { heading = shoeX < 16 ? 1 : -1; shoeX = Math.max(16, Math.min(width() - 16, shoeX)); }
                at += (right ? 1 : -1) * (width() / 2 - EDGE - CAUGHT) / Math.max(3.8, 9 - game.score * 0.4) * seconds;
                draw();
                if (Math.abs(side() - at) <= CAUGHT) return over(`Luna found you and sat down. It may be hours. You slipped past ${game.score} ${game.score === 1 ? 'time' : 'times'}.`);
                return;
            }
            const landed = floor() - 40;
            if (state === 'falling') {
                draw(side(), !right, SHELF + (landed - SHELF) * Math.min(1, clock / FALL) ** 2);
                if (clock < FALL) return;
                clock = 0;
                state = near ? 'running' : 'missed';
                if (near) return luna.classList.add('dazed');
                game.part('shoes').textContent = '👟'.repeat(--left);
                if (left) lunge('Too far! Now she is coming!');
            } else if (state === 'running') {
                const done = Math.min(1, clock / RUN), from = side(), to = width() - from;
                // He hops over her on the way.
                const x = from + (to - from) * done, hop = 58 * Math.sqrt(Math.max(0, 1 - ((x - at) / CAUGHT) ** 2));
                draw(x, !right, landed);
                move(hero, x - 20, floor() - 41 - hop, !right);
                if (done < 1) return;
                right = !right;
                lunged = false;
                luna.classList.remove('dazed');
                game.add(1);
                newShoe();
            } else if (state === 'lunging') {
                const done = Math.min(1, clock / 0.35), stop = side() + (right ? -CAUGHT : CAUGHT);
                at = lungeFrom + (stop - lungeFrom) * stride * done;
                draw();
                move(luna, at - 42, floor() - 46 - 16 * Math.sin(done * Math.PI));
                if (done === 1) newShoe();
            } else if (clock > 0.5) {
                return over(`Out of shoes, and Luna is coming. You slipped past ${game.score} ${game.score === 1 ? 'time' : 'times'}.`);
            }
        });
    });
    arena.addEventListener('pointerdown', drop);
    addEventListener('keydown', (event) => {
        if (!game.playing || event.code !== 'Space') return;
        event.preventDefault();
        if (!event.repeat) drop();
    });
    addEventListener('resize', () => { if (!game.playing) rest(); });
}

// ---- Acorn Harvest Dash ----
{
    const game = setUp('harvest'), { arena } = game, hero = game.part('hero'), keys = new Set();
    const width = () => arena.clientWidth, height = () => arena.clientHeight;
    let nuts = [], x, target, next;
    const place = () => move(hero, x - 20, height() - 52);
    const centre = () => { x = target = width() / 2; place(); };
    centre();
    addEventListener('resize', () => { if (!game.playing) centre(); });
    game.start.addEventListener('click', () => {
        centre();
        next = 0;
        game.begin();
        game.loop((seconds, now) => {
            target += 420 * seconds * (keys.has('ArrowRight') - keys.has('ArrowLeft'));
            target = Math.max(20, Math.min(width() - 20, target));
            x += (target - x) * Math.min(1, 14 * seconds);
            place();
            if (now >= next) {
                nuts.push({ element: game.thing('🌰', 'nut'), x: random(16, width() - 16), y: -30 });
                next = now + Math.max(450, 1100 - game.score * 20);
            }
            for (const nut of [...nuts]) {
                nut.y += (150 + game.score * 4) * seconds;
                move(nut.element, nut.x - 12, nut.y);
                if (nut.y > height() - 70 && nut.y < height() - 25 && Math.abs(nut.x - x) < 34) {
                    nut.element.remove();
                    nuts = nuts.filter((n) => n !== nut);
                    game.add(1);
                    addAcorn();
                } else if (nut.y > height()) {
                    nuts.forEach((n) => n.element.remove());
                    nuts = [];
                    keys.clear();
                    return game.end(`You caught ${game.score}.`);
                }
            }
        });
    });
    const aim = (event) => { if (game.playing) target = event.clientX - arena.getBoundingClientRect().left; };
    arena.addEventListener('pointerdown', aim);
    arena.addEventListener('pointermove', aim);
    addEventListener('keydown', (event) => {
        if (!game.playing || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
        event.preventDefault();
        keys.add(event.key);
    });
    addEventListener('keyup', (event) => keys.delete(event.key));
}

// ---- Where Did I Bury It? ----
{
    const game = setUp('memory'), board = game.part('memory');
    const NAMES = { '🌰': 'acorn', '🍄': 'mushroom', '🌻': 'sunflower', '🍂': 'leaf', '🪶': 'feather', '🥜': 'nut' };
    let open = [], found;
    const cover = (card) => { card.textContent = ''; card.className = ''; card.setAttribute('aria-label', 'Buried spot'); };
    const deal = () => {
        const kinds = Object.keys(NAMES).flatMap((k) => [k, k]);
        for (let i = kinds.length - 1; i > 0; i--) {
            const j = Math.floor(Math.random() * (i + 1));
            [kinds[i], kinds[j]] = [kinds[j], kinds[i]];
        }
        board.replaceChildren(...kinds.map((kind) => {
            const card = document.createElement('button');
            card.type = 'button';
            cover(card);
            card.disabled = !game.playing;
            card.addEventListener('click', () => turn(card, kind));
            return card;
        }));
    };
    function turn(card, kind) {
        if (!game.playing || card.classList.contains('up') || open.length === 2) return;
        card.textContent = kind;
        card.className = 'up';
        card.setAttribute('aria-label', NAMES[kind]);
        open.push({ card, kind });
        if (open.length < 2) return;
        if (open[0].kind === open[1].kind) {
            open.forEach((o) => o.card.classList.add('found'));
            open = [];
            if (++found === 6) game.end(`Everything found, with ${game.score} points.`);
            return;
        }
        game.add(-Math.min(5, game.score - 10));
        const wrong = open;
        setTimeout(() => {
            wrong.forEach((o) => cover(o.card));
            if (open === wrong) open = [];
        }, 750);
    }
    game.start.addEventListener('click', () => {
        found = 0;
        open = [];
        game.begin();
        game.add(100);
        deal();
    });
    deal();
}
