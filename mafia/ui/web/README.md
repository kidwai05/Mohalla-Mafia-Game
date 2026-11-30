# Mohalla Mafia: web UI

Plain HTML, CSS and JS, no build step. Served by `mafia/ui/server.py`.

The game runs in Python; the browser only draws what the server says it may see
and asks the human for decisions.

```
index.html        one-screen shell: top bar / scene / action tray, plus overlays
css/dhaba.css     the whole game look (pixel UI, dhaba scene, characters, bubbles, tray, overlays)
js/api.js         fetch wrapper
js/scene.js       the dhaba (drawn from code): tin roof, beam, the three hanging signs, shelves,
                  lights; the character registry; day/night wipe; confetti;
                  and MafiaAudio, an event hook with nothing wired yet (click, speak, accuse, vote,
                  death, night, day, win ...) so sound can be added with MafiaAudio.on(...)
js/app.js         game flow + rendering + the character-select dashboard
img/*.png         the nine characters, hand-drawn 32x32 pixel art
fonts/            Press Start 2P, Pixelify Sans, Noto Nastaliq Urdu (SIL OFL, self-hosted)
```

## Choosing a game

The dashboard lets the player tick **which characters sit down** (6 to 9 of the nine).
That is the only thing the player chooses (plus *which one they are* in Human Play).
Everything behind a character is dealt by the server from the game seed, fresh every game:

* the **role** (`Game` shuffles the role pool), and
* the **brain** (`roster.lineup` shuffles the brains).

`POST /api/new {chars: [...], me?: "fox", human, reveal, mode}`; `me` must be one of `chars`
and sits in seat 0. Omitting `chars` keeps the old 9-seat game with human names.

## Watching the AIs

Under every character: its name, **Brain** (the brain really assigned, sent in the spectator's
setup), **Suspicion** (the average chance the other living AIs give that character of being
Mafia, from `/api/mind`; "-" until they have formed beliefs) and **Look in their brain**.
Roles stay hidden until the game reveals them (a death with reveal-roles on, or the end), and the
"behind the scenes" night moves in the chat log wait for the end too.

DOM hooks the browser tests rely on: `#btn-play`, `#btn-watch`, `.card[data-key]`,
`.card.pickme`, `#actions .chip`, `#actions .btn.primary`, `.seat .sub`, `.techs p`, `window.__mafia`.
