// --- 1. Global State ---
let gameActive = false;
let gameScore = 0;
let highScore = 0;
let playerPos = 50; 
let nutCount = 0;
let audioContextUnlocked = false; 

// --- 2. Master Initialization ---
document.addEventListener('DOMContentLoaded', () => {
    // A. Hard Reset: Kill any "ghost" styles or audio from a previous session
    document.body.classList.remove('chester-fury');
    const scream = document.getElementById('chester-scream');
    if (scream) {
        scream.pause();
        scream.currentTime = 0;
        scream.muted = true; // Essential: Start muted to bypass autoplay blocks
    }

    // B. Load Background Content (Non-Interactive)
    initBlogAndTheme();
    checkTuesdayCommemoration();
    setInterval(createLeaf, 800);

    // C. The Splash Screen "Power-On" Sequence
    const splash = document.getElementById('splash-screen');
    const okBtn = document.getElementById('protocol-ok');

    if (okBtn && splash) {
        okBtn.addEventListener('click', function() {
            // 1. CREATE THE AUDIO DYNAMICALLY (Nuclear Fix)
            // By creating it here, the browser 100% associates it with a click.
            chesterScream = new Audio('audio/squirrel.mp3');
            chesterScream.id = 'chester-scream';
            chesterScream.preload = 'auto';
            
            // Prime it
            chesterScream.play().then(() => {
                chesterScream.pause();
                chesterScream.currentTime = 0.5;
            }).catch(e => console.log("Manual unlock required"));

            // 2. INITIALIZE SYSTEMS
            initControls();
            initChesterDefenses();
            initBlogAndTheme();

            // 3. EXIT SPLASH
            splash.style.opacity = '0';
            setTimeout(() => splash.remove(), 500);
        }, { once: true });
    }

    // D. Theme Persistence
    if (localStorage.getItem('theme') === 'dark') toggleMoonlight();
});

function initChesterDefenses() {
    const trashCard = document.getElementById('trashcan-perimeter');
    const body = document.body;

    if (!trashCard) return;

    const startChaos = (e) => {
        // Prevent mobile scroll/zoom/phantom clicks
        if (e.type === 'touchstart') e.preventDefault(); 
        
        body.classList.add('chester-fury');
        trashCard.classList.add('active');
        
        if (chesterScream) {
            chesterScream.currentTime = 0.5;
            chesterScream.play().catch(() => {});
        }
    };

    const stopChaos = () => {
        body.classList.remove('chester-fury');
        trashCard.classList.remove('active');
        if (chesterScream) {
            chesterScream.pause();
            chesterScream.currentTime = 0.5;
        }
    };

    // Desktop
    trashCard.addEventListener('mouseenter', startChaos);
    trashCard.addEventListener('mouseleave', stopChaos);

    // Mobile
    trashCard.addEventListener('touchstart', startChaos, { passive: false });
    trashCard.addEventListener('touchend', stopChaos);
    trashCard.addEventListener('touchcancel', stopChaos);
}

// --- 4. Supporting Logic ---

function initControls() {
    document.addEventListener('keydown', (e) => {
        if (!gameActive) return;
        if (e.key === 'ArrowLeft') movePlayer(-10);
        if (e.key === 'ArrowRight') movePlayer(10);
    });

    const gameArea = document.getElementById('game-area');
    if (gameArea) {
        gameArea.addEventListener('click', (e) => {
            if (!gameActive) return;
            const rect = e.currentTarget.getBoundingClientRect();
            const x = e.clientX - rect.left;
            movePlayer(x < rect.width / 2 ? -15 : 15);
        });
    }
}

function movePlayer(delta) {
    playerPos = Math.max(5, Math.min(95, playerPos + delta));
    const player = document.getElementById('player-squirrel');
    if (player) player.style.left = playerPos + '%';
}

function startGame() {
    gameActive = true;
    gameScore = 0;
    document.getElementById('game-score').innerText = "0";
    document.getElementById('start-game-btn').style.display = 'none';
    spawnGameNut();
}

function spawnGameNut() {
    if (!gameActive) return;
    const nut = document.createElement('div');
    nut.className = 'game-nut';
    nut.innerText = '🌰';
    nut.style.left = (Math.random() * 90 + 5) + '%';
    nut.style.top = '-30px';
    document.getElementById('game-area').appendChild(nut);

    let fallPos = -30;
    const fallInterval = setInterval(() => {
        if (!gameActive) { clearInterval(fallInterval); nut.remove(); return; }
        fallPos += 4; 
        nut.style.top = fallPos + 'px';
        if (fallPos > 250 && fallPos < 280) {
            const nutX = parseFloat(nut.style.left);
            if (Math.abs(nutX - playerPos) < 12) {
                gameScore++; nutCount++; 
                document.getElementById('game-score').innerText = gameScore;
                document.getElementById('nut-stash').innerText = nutCount;
                clearInterval(fallInterval); nut.remove();
            }
        }
        if (fallPos > 300) { clearInterval(fallInterval); nut.remove(); endGame(); }
    }, 20);
    setTimeout(spawnGameNut, Math.max(400, 1000 - (gameScore * 20)));
}

function endGame() {
    gameActive = false;
    if (gameScore > highScore) {
        highScore = gameScore;
        document.getElementById('high-score').innerText = highScore;
    }
    const btn = document.getElementById('start-game-btn');
    btn.innerText = `Try Again! (${gameScore})`;
    btn.style.display = 'block';
    document.querySelectorAll('.game-nut').forEach(n => n.remove());
}

function toggleMoonlight() {
    const body = document.getElementById('main-body');
    if (!body) return;
    body.classList.toggle('moonlight');
    const isDark = body.classList.contains('moonlight');
    const btn = document.getElementById('moon-btn');
    if (btn) btn.innerText = isDark ? "☀️ Day" : "🌙 Moonlight";
    const icon = document.getElementById('sky-icon');
    if (icon) icon.innerText = isDark ? "🌙" : "☀️";
    localStorage.setItem('theme', isDark ? 'dark' : 'light');
}

function createLeaf() {
    const emojis = ['🍂', '🍃', '🍁', '🌰'];
    const leaf = document.createElement('div');
    leaf.className = 'leaf';
    leaf.style.left = (Math.random() * 100) + 'vw';
    leaf.innerText = emojis[Math.floor(Math.random() * emojis.length)];
    leaf.onclick = () => {
        const crunch = document.getElementById('crunch-sound');
        if (crunch) { crunch.currentTime = 0; crunch.play(); }
        if (leaf.innerText === '🌰') {
            nutCount++;
            document.getElementById('nut-stash').innerText = nutCount;
        }
        leaf.remove();
    };
    document.body.appendChild(leaf);
    setTimeout(() => leaf.remove(), 7000);
}

function checkTuesdayCommemoration() {
    const isTuesday = new Date().getDay() === 2;
    const memorial = document.getElementById('tuesday-memorial');
    const stash = document.getElementById('nut-stash');
    if (memorial) memorial.style.visibility = isTuesday ? 'visible' : 'hidden';
    if (stash && isTuesday) {
        stash.classList.add('memorial-active');
        stash.innerText = '1';
    }
}

async function fetchChesterBlog() {
    try {
        const r = await fetch('blog_archive.json');
        const d = await r.json();
        document.getElementById('blog-date').innerText = d[0].date;
        document.getElementById('blog-content').innerHTML = d[0].content;
    } catch (e) {
        document.getElementById('blog-content').innerHTML = "<p>Chester is still writing...</p>";
    }
}

async function loadArchives() {
    const list = document.getElementById('archive-list');
    if (!list) return;
    try {
        const r = await fetch('blog_archive.json');
        const arc = await r.json();
        list.innerHTML = arc.map(p => `<section class="card"><h3>${p.date}</h3><p>${p.content}</p></section>`).join('');
    } catch (e) { list.innerHTML = "Archives guarded by a sleepy owl."; }
}

function initBlogAndTheme() {
    if (new Date().getHours() >= 18 || new Date().getHours() < 6) toggleMoonlight();
    fetchChesterBlog();
    loadArchives();
}

// --- 5. Newsletter sign-up ---
document.getElementById('signup-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const form = e.target, button = form.querySelector('button'), message = document.getElementById('signup-message');
    button.disabled = true;
    message.textContent = 'Sending...';
    try {
        const response = await fetch('/api/subscribe', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: document.getElementById('signup-email').value, nickname: document.getElementById('signup-nickname').value })
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error);
        message.textContent = 'Almost there! Check your inbox for a link to confirm.';
        form.reset();
    } catch (err) {
        message.textContent = err instanceof TypeError || err instanceof SyntaxError ? 'Something went wrong. Please try again later.' : err.message;
    }
    button.disabled = false;
});
