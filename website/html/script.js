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
        const buttons = form.querySelectorAll('[type=submit]'), message = form.querySelector('.message');
        buttons.forEach((b) => { b.disabled = true; });
        message.className = 'message';
        message.textContent = 'One moment...';
        try {
            message.textContent = await send(Object.fromEntries(new FormData(form))) || '';
        } catch (error) {
            message.classList.add('bad');
            message.textContent = error.message;
        }
        buttons.forEach((b) => { b.disabled = false; });
    });
}

visit(location.pathname.replace(/index\.html$/, ''));

$('print-btn')?.addEventListener('click', () => print());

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
    const latest = $('latest-post'), all = $('all-posts'), peanut = $('peanut-posts');
    if (!latest && !all && !peanut) return;
    try {
        const posts = await (await fetch('blog_archive.json', { cache: 'no-cache' })).json();
        if (latest) latest.replaceChildren(...postCard(posts[0]).children);
        if (all) all.replaceChildren(...posts.map(postCard));
        if (peanut) peanut.replaceChildren(...posts.filter((p) => p.thread === 'peanut').slice(0, 3).map(postCard));
    } catch {
        if (latest || all) (latest || all).textContent = 'Chester is still sharpening his pencil. Check back soon.';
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

// ---- Daily email ----
$('signup-form')?.addEventListener('focusin', () => human.start());
onSubmit($('signup-form'), async (data) => {
    await api('subscribe', { ...data, ...await human.proof() });
    $('signup-form').reset();
    return 'Almost there! Check your inbox for a link to confirm.';
});

// ---- Accounts ----
const GAME_NAMES = { fence: 'Fence Run', feeder: 'Feeder Raid', luna: 'Shoes From the Sky', harvest: 'Acorn Harvest Dash', memory: 'Where Did I Bury It?' };
function showProgress(user) {
    document.querySelectorAll('.xp-fill').forEach((e) => { e.style.width = 100 * user.level_xp / user.level_size + '%'; });
    document.querySelectorAll('.xp-text').forEach((e) => { e.textContent = `${user.xp} XP in total. ${user.level_size - user.level_xp} more to level ${user.level + 1}.`; });
    const best = Object.entries(user.best).map(([game, score]) => `${GAME_NAMES[game]}: ${score}`);
    if ($('best-scores')) {
        $('best-scores').hidden = !best.length;
        $('best-scores').textContent = 'Best scores: ' + best.join(', ');
    }
}
// Who is logged in, asked once per page.
let asked;
const whoami = () => (asked ||= api('me').then((result) => result.user, () => null));

function showUser(user) {
    document.querySelectorAll('[data-for]').forEach((e) => { e.hidden = (e.dataset.for === 'member') !== Boolean(user); });
    if (!user) return;
    if ($('admin-link')) $('admin-link').hidden = !user.admin;
    document.querySelectorAll('[data-user]').forEach((e) => { e.textContent = user[e.dataset.user]; });
    if (user.level) showProgress(user);
    if ('squeaks_left' in user && $('squeaks-left')) $('squeaks-left').textContent = user.squeaks_left === 1 ? '1 squeak left today' : `${user.squeaks_left} squeaks left today`;
}
if (document.querySelector('[data-for]')) {
    whoami().then(showUser);
}

onSubmit($('squeak-form'), async (data) => {
    const result = await api('squeak', data);
    $('squeak-form').reset();
    showUser(result.user);
    return `Squeak delivered!${result.earned ? ` +${result.earned} XP.` : ''} Chester is writing back. Look for his letter in your inbox in a few minutes.`;
});

// ---- Peanut's memorial ----
if ($('leave-acorn')) {
    const showAcorns = ({ total, left_today: done }) => {
        $('acorn-total').textContent = total;
        $('acorn-word').textContent = total === 1 ? 'acorn' : 'acorns';
        $('acorn-row').textContent = '🌰'.repeat(Math.min(total, 24));
        $('leave-acorn').disabled = done;
        $('leave-acorn').textContent = done ? 'You left one today' : 'Leave an acorn';
    };
    api('peanut').then(showAcorns, () => {});
    $('leave-acorn').addEventListener('click', async () => {
        $('leave-acorn').disabled = true;
        try {
            showAcorns(await api('peanut/acorn', {}));
            $('acorn-message').textContent = 'Chester saw. Thank you.';
        } catch (error) {
            $('acorn-message').textContent = error.message;
            $('leave-acorn').disabled = false;
        }
    });
}

// ---- Account page ----
const panels = document.querySelectorAll('[data-panel]');
if (panels.length) {
    const resetToken = location.hash.startsWith('#reset=') ? location.hash.slice(7) : '';
    const invite = location.hash.match(/^#(invite|owner)=(.+)$/);
    if (resetToken || invite) history.replaceState(null, '', location.pathname);
    let ticket = '';
    const show = (name) => panels.forEach((p) => { p.hidden = p.dataset.panel !== name; });
    document.querySelectorAll('[data-show]').forEach((b) => b.addEventListener('click', () => show(b.dataset.show)));
    const fromHash = () => (location.hash === '#join' ? 'join' : 'login');
    show(resetToken ? 'reset' : invite ? 'accept' : fromHash());
    if (invite?.[1] === 'owner') {
        const form = $('accept-form');
        form.username.value = 'evan1hoyle';
        form.username.readOnly = true;
        $('accept-email').hidden = form.email.disabled = false;
    }
    addEventListener('hashchange', () => show(fromHash()));
    if (!resetToken && !invite) whoami().then((user) => { if (user) { showUser(user); show('home'); } });

    onSubmit($('login-form'), async (data) => {
        const result = await api('login', { ...data, codes: true });
        if (!result.code) { location.href = '/#squeak'; return; }
        ticket = result.ticket; // admins get a code by email after their password
        $('code-form').reset();
        $('code-form').querySelector('.message').textContent = '';
        show('code');
        $('code-form').code.focus();
    });
    onSubmit($('code-form'), async (data) => {
        await api('login/code', { ...data, ticket });
        location.href = '/#squeak';
    });
    $('join-form').addEventListener('focusin', () => human.start());
    onSubmit($('join-form'), async (data) => {
        await api('register', { ...data, ...await human.proof(), daily: data.daily === 'on' });
        $('join-form').reset();
        return 'Almost there! Check your inbox and use the link to confirm your account.';
    });
    onSubmit($('accept-form'), async (data) => {
        await api('accept', { ...data, token: invite?.[2] });
        location.href = invite[1] === 'owner' ? '/admin.html' : '/#squeak';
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

// ---- Admin page ----
if ($('admin')) {
    const list = $('people');
    const boxes = () => [...list.querySelectorAll('input:not(:disabled)')];
    const picked = () => boxes().filter((b) => b.checked).map((b) => b.value);
    const count = () => { $('picked').textContent = picked().length; };
    list.addEventListener('change', count);
    $('pick-all').addEventListener('change', (e) => { boxes().forEach((b) => { b.checked = e.target.checked; }); count(); });

    const GAME_NAMES = { harvest: 'Acorn Harvest Dash', fence: 'Fence Run', feeder: 'Feeder Raid', luna: 'Shoes From the Sky', memory: 'Where Did I Bury It?' };
    function profile(person, owner) {
        const facts = document.createElement('dl');
        facts.className = 'profile';
        facts.hidden = true;
        const add = (title, value) => {
            const dt = document.createElement('dt'), dd = document.createElement('dd');
            dt.textContent = title;
            dd.textContent = value;
            facts.append(dt, dd);
        };
        add('Name', person.name);
        add('Role', person.role);
        add('Joined', new Date(person.joined * 1000).toLocaleDateString());
        // Noon, so the date does not shift in other time zones.
        add('Last active', person.last_active ? new Date(person.last_active + 'T12:00').toLocaleDateString() : 'Nothing yet');
        add('Level', `${person.level}, ${person.title} (${person.xp} XP)`);
        add('Squeaks sent', person.squeaks);
        add('Acorns for Peanut', person.acorns);
        Object.entries(GAME_NAMES).forEach(([id, title]) => add(`${title} best`, person.best[id] || 'Not played'));
        if (person.role === 'user' || (person.role === 'admin' && owner)) {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'link danger';
            button.textContent = 'Delete';
            button.addEventListener('click', async () => {
                if (!confirm(`Delete ${person.username} for good? Their account, XP, scores and squeaks are erased. This can't be undone.`)) return;
                button.disabled = true;
                try {
                    await api('admin/delete', { username: person.username });
                    await load();
                    $('people-message').textContent = `${person.username} was deleted.`;
                } catch (error) {
                    $('people-message').textContent = error.message;
                    button.disabled = false;
                }
            });
            add('Account', '');
            facts.lastChild.append(button);
        }
        return facts;
    }

    function personRow(person, owner) {
        const row = document.createElement('li'), label = document.createElement('label'), box = document.createElement('input');
        const text = document.createElement('span'), name = document.createElement('strong'), details = document.createElement('span');
        box.type = 'checkbox';
        box.value = person.username;
        box.disabled = !person.confirmed;
        name.textContent = person.username;
        details.className = 'soft';
        details.textContent = ` ${person.name}` + (person.confirmed ? '' : ', not confirmed yet') + (person.role === 'user' ? '' : `, ${person.role}`);
        text.append(name, details);
        label.append(box, text);
        const facts = profile(person, owner), view = document.createElement('button');
        view.type = 'button';
        view.className = 'link';
        view.textContent = 'View';
        view.setAttribute('aria-label', `View ${person.username}`);
        view.setAttribute('aria-expanded', 'false');
        view.addEventListener('click', () => {
            facts.hidden = !facts.hidden;
            view.textContent = facts.hidden ? 'View' : 'Hide';
            view.setAttribute('aria-expanded', String(!facts.hidden));
        });
        row.append(label, view);
        if (person.confirmed && (person.role === 'user' || (person.role === 'admin' && owner))) {
            const button = document.createElement('button'), promote = person.role === 'user';
            button.type = 'button';
            button.className = 'link';
            button.textContent = promote ? 'Make admin' : 'Remove admin';
            button.addEventListener('click', async () => {
                if (!confirm(promote ? `Make ${person.username} an admin? They will be able to see everyone, send emails and add admins.` : `Remove ${person.username} as an admin?`)) return;
                button.disabled = true;
                try {
                    await api('admin/role', { username: person.username, admin: promote });
                    $('people-message').textContent = promote ? `${person.username} is now an admin.` : `${person.username} is no longer an admin.`;
                    await load();
                } catch (error) {
                    $('people-message').textContent = error.message;
                    button.disabled = false;
                }
            });
            row.append(button);
        }
        row.append(facts);
        return row;
    }
    async function load() {
        const { users, owner } = await api('admin/users');
        list.replaceChildren(...users.map((u) => personRow(u, owner)));
        $('people-count').textContent = `(${users.length})`;
        $('pick-all').checked = false;
        count();
    }
    load().then(() => {
        $('admin-status').hidden = true;
        document.querySelectorAll('[data-admin]').forEach((e) => { e.hidden = false; });
    }, (error) => { $('admin-status').textContent = error.message; });

    api('admin/visits').then((data) => $('visitors').replaceChildren(visitStats(data)), (error) => { $('visitors').textContent = error.message; });

    // Two buttons, one form: remember which was pressed.
    $('admin-signup-form').querySelectorAll('button').forEach((b) => b.addEventListener('click', () => { $('admin-signup-form').what.value = b.value; }));
    onSubmit($('admin-signup-form'), async (data) => {
        const invite = data.what === 'account';
        const { done, problems } = await api('admin/signup', { emails: data.emails, account: invite, daily: !invite });
        if (!problems.length) $('admin-signup-form').emails.value = '';
        return [`${done} ${done === 1 ? 'person' : 'people'} ${invite ? 'invited to make an account' : 'added to the newsletter'}.`, ...problems].join('\n');
    });
    onSubmit($('admin-email-form'), async (data) => {
        const daily = data.to === 'daily', people = picked();
        if (!daily && !people.length) throw new Error('Choose at least one person in the list above.');
        if (!confirm(daily ? 'Send this to everyone on the Daily Squirrel list?' : `Send this to ${people.length} ${people.length === 1 ? 'person' : 'people'}?`)) return 'Not sent.';
        const result = await api('admin/email', { to: daily ? 'daily' : people, subject: data.subject, message: data.message });
        if (result.failed.length) return `Sent to ${result.sent}. It did not reach: ${result.failed.join(', ')}.`;
        $('admin-email-form').reset();
        return daily ? 'On its way to the Daily Squirrel list.' : `Sent to ${result.sent}.`;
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
