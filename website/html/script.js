const $ = (id) => document.getElementById(id);
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const store = {
    get(key) { try { return localStorage.getItem(key); } catch { return null; } },
    set(key, value) { try { localStorage.setItem(key, value); } catch { /* storage can be blocked */ } }
};

async function api(path, body) {
    let response, result;
    try {
        response = await fetch('/api/' + path, body && {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        result = await response.json();
    } catch {
        throw new Error('Something went wrong. Please try again later.');
    }
    if (!response.ok) throw new Error(result.error || 'Something went wrong. Please try again later.');
    return result;
}

// Sends a form, shows the outcome in its .message, and keeps the button from being pressed twice.
function onSubmit(form, send) {
    form?.addEventListener('submit', async (event) => {
        event.preventDefault();
        const button = form.querySelector('[type=submit]'), message = form.querySelector('.message');
        button.disabled = true;
        message.className = 'message';
        message.textContent = 'One moment...';
        try {
            message.textContent = await send(Object.fromEntries(new FormData(form))) || '';
        } catch (error) {
            message.classList.add('bad');
            message.textContent = error.message;
        }
        button.disabled = false;
    });
}

// ---- Theme ----
const root = document.documentElement, moonButton = $('moon-btn');
function showTheme() {
    const dark = root.classList.contains('moonlight');
    moonButton.textContent = dark ? '☀️' : '🌙';
    moonButton.setAttribute('aria-label', dark ? 'Switch to daylight' : 'Switch to moonlight');
}
moonButton.addEventListener('click', () => {
    store.set('chester-theme', root.classList.toggle('moonlight') ? 'dark' : 'light');
    showTheme();
});
showTheme();

// ---- Blog ----
function postCard(post) {
    const article = document.createElement('article');
    article.className = 'card post';
    for (const [tag, name, text] of [['p', 'post-date', post.date], ['h2', '', post.title], ['p', 'post-body', post.content]]) {
        const element = document.createElement(tag);
        element.className = name;
        element.textContent = text;
        article.append(element);
    }
    return article;
}
async function showBlog() {
    const latest = $('latest-post'), all = $('all-posts');
    if (!latest && !all) return;
    try {
        const posts = await (await fetch('blog_archive.json', { cache: 'no-cache' })).json();
        if (latest) latest.replaceChildren(...postCard(posts[0]).children);
        if (all) all.replaceChildren(...posts.map(postCard));
    } catch {
        (latest || all).textContent = 'Chester is still sharpening his pencil. Check back soon.';
    }
}
showBlog();

// ---- Acorn stash and falling leaves ----
let stash = Number(store.get('chester-stash')) || 0;
function addAcorn() {
    stash++;
    store.set('chester-stash', stash);
    if ($('stash')) $('stash').textContent = stash;
}
if ($('stash')) $('stash').textContent = stash;
if ($('tuesday')) $('tuesday').hidden = new Date().getDay() !== 2;

function dropLeaf() {
    if (document.hidden) return;
    const leaf = document.createElement('button'), acorn = Math.random() < 0.25;
    leaf.className = 'leaf';
    leaf.tabIndex = -1;
    leaf.setAttribute('aria-hidden', 'true');
    leaf.textContent = acorn ? '🌰' : ['🍂', '🍃', '🍁'][Math.floor(Math.random() * 3)];
    leaf.style.left = Math.random() * 94 + 'vw';
    leaf.style.animationDuration = 6 + Math.random() * 4 + 's';
    leaf.addEventListener('click', () => {
        new Audio('audio/pop.mp3').play().catch(() => {});
        if (acorn) addAcorn();
        leaf.remove();
    });
    leaf.addEventListener('animationend', () => leaf.remove());
    document.body.append(leaf);
}
if (!calm && $('stash')) setInterval(dropLeaf, 2500);

// ---- Trash can ----
const trash = $('trash');
if (trash) {
    const scream = new Audio();
    scream.preload = 'none';
    scream.src = 'audio/squirrel.mp3';
    let timer;
    trash.addEventListener('click', () => {
        clearTimeout(timer);
        trash.classList.add('open');
        document.body.classList.remove('fury');
        void document.body.offsetWidth; // restart the shake
        document.body.classList.add('fury');
        scream.currentTime = 0.5;
        scream.play().catch(() => {});
        timer = setTimeout(() => {
            trash.classList.remove('open');
            document.body.classList.remove('fury');
            scream.pause();
        }, 1800);
    });
}

// ---- Acorn Harvest Dash ----
const area = $('game-area');
if (area) {
    const player = $('player'), startButton = $('start-game'), keys = new Set();
    let best = Number(store.get('chester-best')) || 0, playing = false, nuts = [], score, x, target, last, nextNut;
    $('high-score').textContent = best;
    const width = () => area.clientWidth, height = () => area.clientHeight;
    const place = () => { player.style.transform = `translate(${x - 20}px, ${height() - 52}px)`; };
    const centre = () => { x = target = width() / 2; place(); };
    centre();
    addEventListener('resize', () => { if (!playing) centre(); });

    function frame(now) {
        if (!playing) return;
        const seconds = Math.min((now - last) / 1000, 0.05);
        last = now;
        if (keys.has('ArrowLeft')) target -= 420 * seconds;
        if (keys.has('ArrowRight')) target += 420 * seconds;
        target = Math.max(20, Math.min(width() - 20, target));
        x += (target - x) * Math.min(1, 14 * seconds);
        place();
        if (now >= nextNut) {
            const element = document.createElement('div');
            element.className = 'nut';
            element.textContent = '🌰';
            area.append(element);
            nuts.push({ element, x: 16 + Math.random() * (width() - 32), y: -30 });
            nextNut = now + Math.max(450, 1100 - score * 20);
        }
        for (const nut of [...nuts]) {
            nut.y += (150 + score * 4) * seconds;
            nut.element.style.transform = `translate(${nut.x - 12}px, ${nut.y}px)`;
            if (nut.y > height() - 70 && nut.y < height() - 25 && Math.abs(nut.x - x) < 34) {
                nut.element.remove();
                nuts = nuts.filter((n) => n !== nut);
                $('game-score').textContent = ++score;
                addAcorn();
            } else if (nut.y > height()) {
                return stop();
            }
        }
        requestAnimationFrame(frame);
    }
    function stop() {
        playing = false;
        keys.clear();
        nuts.forEach((n) => n.element.remove());
        nuts = [];
        if (score > best) store.set('chester-best', best = score);
        $('high-score').textContent = best;
        startButton.textContent = `Play again (you caught ${score})`;
        startButton.hidden = false;
    }
    startButton.addEventListener('click', () => {
        playing = true;
        score = 0;
        $('game-score').textContent = 0;
        startButton.hidden = true;
        centre();
        last = nextNut = performance.now();
        requestAnimationFrame(frame);
    });
    const aim = (event) => { if (playing) target = event.clientX - area.getBoundingClientRect().left; };
    area.addEventListener('pointerdown', aim);
    area.addEventListener('pointermove', aim);
    addEventListener('keydown', (event) => {
        if (!playing || !event.key.startsWith('Arrow')) return;
        event.preventDefault();
        keys.add(event.key);
    });
    addEventListener('keyup', (event) => keys.delete(event.key));
}

// ---- Daily email ----
onSubmit($('signup-form'), async (data) => {
    await api('subscribe', data);
    $('signup-form').reset();
    return 'Almost there! Check your inbox for a link to confirm.';
});

// ---- Accounts ----
function showUser(user) {
    document.querySelectorAll('[data-for]').forEach((e) => { e.hidden = (e.dataset.for === 'member') !== Boolean(user); });
    if (!user) return;
    document.querySelectorAll('[data-user]').forEach((e) => { e.textContent = user[e.dataset.user]; });
    if ($('squeaks-left')) $('squeaks-left').textContent = user.squeaks_left === 1 ? '1 squeak left today' : `${user.squeaks_left} squeaks left today`;
}
if (document.querySelector('[data-for]')) {
    api('me').then((result) => showUser(result.user), () => showUser(null));
}

onSubmit($('squeak-form'), async (data) => {
    const result = await api('squeak', data);
    $('squeak-form').reset();
    showUser(result.user);
    return 'Squeak delivered! Chester is writing back. Look for his letter in your inbox in a few minutes.';
});

// ---- Account page ----
const panels = document.querySelectorAll('[data-panel]');
if (panels.length) {
    const resetToken = location.hash.startsWith('#reset=') ? location.hash.slice(7) : '';
    if (resetToken) history.replaceState(null, '', location.pathname);
    const show = (name) => panels.forEach((p) => { p.hidden = p.dataset.panel !== name; });
    document.querySelectorAll('[data-show]').forEach((b) => b.addEventListener('click', () => show(b.dataset.show)));
    const fromHash = () => (location.hash === '#join' ? 'join' : 'login');
    show(resetToken ? 'reset' : fromHash());
    addEventListener('hashchange', () => show(fromHash()));
    if (!resetToken) api('me').then((result) => { if (result.user) { showUser(result.user); show('home'); } }, () => {});

    onSubmit($('login-form'), async (data) => {
        await api('login', data);
        location.href = '/#squeak';
    });
    onSubmit($('join-form'), async (data) => {
        await api('register', { ...data, daily: data.daily === 'on' });
        $('join-form').reset();
        return 'Almost there! Check your inbox and use the link to confirm your account.';
    });
    onSubmit($('forgot-form'), async (data) => {
        await api('forgot', data);
        return 'If that account exists, a reset link is on its way to its email address.';
    });
    onSubmit($('reset-form'), async (data) => {
        await api('reset', { ...data, token: resetToken });
        show('login');
        $('login-form').querySelector('.message').textContent = 'Password changed. You can log in now.';
    });
    onSubmit($('delete-form'), async (data) => {
        await api('delete', data);
        location.href = '/';
    });
    $('logout').addEventListener('click', async () => {
        await api('logout', {}).catch(() => {});
        location.href = '/';
    });
}

// ---- Confirmation page ----
if ($('confirm-form')) {
    const token = location.hash.slice(1);
    history.replaceState(null, '', location.pathname);
    if (!token) {
        $('confirm-text').textContent = 'This link is incomplete. Open it from your email, or sign up again.';
        $('confirm-form').hidden = true;
    }
    onSubmit($('confirm-form'), async () => {
        const result = await api('confirm', { token });
        $('confirm-form').hidden = true;
        $('confirm-text').textContent = result.account
            ? 'Your account is ready. Log in and send Chester a squeak!'
            : "You're in! Your first squirrel arrives with the next morning's post.";
        $('confirm-login').hidden = !result.account;
    });
}
