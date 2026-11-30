"""Real-browser test: drives the actual web UI against the Flask server.

Skipped automatically when Playwright or Chromium is not installed:
    pip install playwright && playwright install chromium
"""
import re
import threading

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from werkzeug.serving import make_server           # noqa: E402

from mafia.roster import CHARACTER_KEYS, CHARACTER_NAMES   # noqa: E402
from mafia.ui.server import create_app               # noqa: E402

CAST = list(CHARACTER_KEYS)

ROLES = ["Villager", "Mafia", "Doctor", "Detective"]
ROLE_WORDS = r"Villager|Mafia|Doctor|Detective"

WATCH_BUBBLE = """(() => { window.__bubbles = [];
  const arm = () => { const a = document.getElementById('b-act'); if (!a) return setTimeout(arm, 20);
    new MutationObserver(() => window.__bubbles.push([window.__mafia ? window.__mafia.bubbleFor : null, a.hidden]))
      .observe(a, { attributes: true, childList: true, characterData: true, subtree: true }); };
  arm(); })();"""


@pytest.fixture(scope="module")
def base_url():
    srv = make_server("127.0.0.1", 0, create_app(), threaded=True)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_port}/"
    srv.shutdown()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:                       # browser binary missing
            pytest.skip(f"chromium unavailable: {e}")
        yield b
        b.close()


def play_ui(browser, url, role, seed, spectate=False, chars=None, me=None):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.add_init_script(WATCH_BUBBLE)
    errors, leaks = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error"
            and "fonts" not in m.text.lower() and "ERR_" not in m.text else None)
    page.goto(url)
    page.wait_for_selector("#btn-play")
    if role:
        page.evaluate("""([r, s]) => { const a = window.MafiaAPI, o = a.newGame;
            a.newGame = b => o(Object.assign({}, b, {role: r, seed: s})); }""",
                      [role.lower(), seed])
    page.evaluate("window.__mafia.speedF = 0.02")     # make every pause instant
    for key in (chars and [k for k in CAST if k not in chars] or []):
        page.click(f".card[data-key='{key}']")        # untick the characters that are not playing
    page.click("#btn-watch" if spectate else "#btn-play")
    if not spectate:                                  # the player chooses who they are, nothing else
        page.click(f".card.pickme[data-key='{me}']" if me else ".card.pickme >> nth=0")
    clicks = 0
    for _ in range(2000):
        if page.locator('#actions button:has-text("Play again")').count():
            break
        if spectate:                                   # watching: roles stay hidden until the game reveals them
            early = page.evaluate("""() => { const g = window.__mafia.g; if (!g || g.over) return null;
                return [[...document.querySelectorAll('.seat .sub')].map(d => d.textContent),
                        [...document.querySelectorAll('.msg.secret:not(.priv)')].filter(e => getComputedStyle(e).display !== 'none').length]; }""")
            if early:
                for txt in early[0]:
                    if re.search(ROLE_WORDS, txt): leaks.append(("plate", txt))
                if early[1]: leaks.append(("secret move shown early", early[1]))
        if not spectate:                               # secrecy, checked in the DOM
            seats = page.evaluate("""() => { const g = window.__mafia.g;
                if (!g || g.over || !g.players[0].alive) return null;
                return [g.players[0].role, [...document.querySelectorAll('.seat')]
                        .map(d => d.querySelector('.sub').textContent)]; }""")
            if seats:
                mine, subs = seats
                for i, txt in enumerate(subs):
                    if i and re.search(r"Villager|Mafia|Doctor|Detective", txt) \
                            and not (mine == 1 and "Mafia" in txt):
                        leaks.append((i, txt))
        try:
            if page.locator("#actions .chip").count():
                if not page.locator("#actions .chip[aria-pressed='true']").count():
                    page.locator("#actions .chip").first.click(timeout=800)
                prim = page.locator("#actions .btn.primary")
                if prim.count() and prim.first.is_enabled():
                    page.wait_for_timeout(100)
                    prim.first.click(timeout=800)
                    clicks += 1
            else:
                prim = page.locator("#actions .btn.primary")
                if prim.count():
                    prim.first.click(timeout=800)
                    clicks += 1
        except Exception:
            pass
        page.wait_for_timeout(50)
    done = page.locator('#actions button:has-text("Play again")').count() > 0
    techs = page.locator(".techs p").count()
    names = page.evaluate("[...document.querySelectorAll('.seat .nm')].map(e => e.textContent)")
    bubbles = page.evaluate("window.__bubbles")
    page.close()
    play_ui.last = {"names": names, "bubbles": bubbles}
    return done, clicks, errors, leaks, techs


@pytest.mark.parametrize("role", ROLES)
def test_a_human_can_play_a_whole_game_in_the_browser(browser, base_url, role):
    for seed in (3, 11):
        done, clicks, errors, leaks, techs = play_ui(browser, base_url, role, seed)
        assert done, f"{role} seed {seed} never reached the end screen"
        assert not errors, errors[:3]
        assert not leaks, leaks[:3]
        assert techs >= 8                       # the reveal lists every character's technique


def test_spectator_mode_plays_to_the_reveal(browser, base_url):
    done, _, errors, _, techs = play_ui(browser, base_url, None, 0, spectate=True)
    assert done and not errors and techs == 9


def test_the_human_speech_bubble_has_no_header_but_the_ai_ones_keep_theirs(browser, base_url):
    done, _, errors, leaks, _ = play_ui(browser, base_url, "villager", 3)
    assert done and not errors
    rec = play_ui.last["bubbles"]
    mine = [hidden for who, hidden in rec if who == 0]
    theirs = [hidden for who, hidden in rec if who not in (0, None)]
    assert mine and all(mine), "the human's own bubble should be just the bubble"
    assert theirs and not all(theirs), "AI speakers still get a name header"


def test_watching_a_chosen_cast_shows_their_real_brains_and_keeps_roles_hidden(browser, base_url):
    chosen = ["panda", "frog", "cow", "fox", "owl", "sheep", "pig"]
    done, _, errors, leaks, techs = play_ui(browser, base_url, None, 0, spectate=True, chars=chosen)
    assert done and not errors and not leaks, (errors[:2], leaks[:2])
    assert techs == 7
    assert sorted(play_ui.last["names"]) == sorted(CHARACTER_NAMES[k] for k in chosen)


def test_the_character_select_dashboard(browser, base_url):
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url)
    page.wait_for_selector(".card")
    assert page.locator(".card").count() == 9
    assert page.locator(".card[aria-pressed='true']").count() == 9
    assert "brain" not in page.locator("#cast").inner_text().lower()          # no brain, no role on this screen
    for r in ROLES:
        assert r.lower() not in page.locator("#cast").inner_text().lower()
    # too few characters: the game cannot start
    for key in ("penguin", "panda", "pig", "sheep"):
        page.click(f".card[data-key='{key}']")
    assert page.locator(".card[aria-pressed='true']").count() == 5
    assert page.locator("#btn-play").is_disabled() and page.locator("#btn-watch").is_disabled()
    page.click(".card[data-key='pig']")                                         # six again
    assert page.locator("#btn-play").is_enabled() and page.locator("#btn-watch").is_enabled()
    # Deal me in -> only the chosen six are offered as "who are you"
    page.click("#btn-play")
    assert page.locator(".card.pickme").count() == 6
    assert page.locator("#btn-back").is_visible()
    page.click("#btn-back")
    assert page.locator(".card[aria-pressed='true']").count() == 6
    # one screen on a laptop, no Lab anywhere
    assert page.evaluate("document.documentElement.scrollHeight <= innerHeight")
    assert page.locator("a[href='/lab']").count() == 0 and "lab" not in page.locator(".controls").inner_text().lower()
    page.close()
    assert not errors


def test_the_top_of_the_scene_is_three_hanging_signs_and_no_awning(browser, base_url):
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    page.goto(base_url)
    page.wait_for_selector(".hang")
    assert page.locator(".awning").count() == 0
    txt = page.evaluate("[...document.querySelectorAll('.hang')].map(e => e.textContent.replace(/\\s+/g, ' ').trim())")
    joined = " ".join(txt)
    assert "OPEN ALL NIGHT" in joined
    assert "MOHALLA MAFIA" in joined and "CHAI & SAMOSAY" in joined
    assert "محلہ مافیا" in joined and "چائے اور سموسے" in joined
    page.close()
