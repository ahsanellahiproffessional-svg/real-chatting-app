"""
Real Internet Chatting App v2
=============================
FastAPI + WebSocket real-time chat with complete features:
public lobby, private one-to-one chat, online presence, typing
indicators, emoji, photo and voice messages, message history,
delete own message, unread badges, dark mode and share link.

Local run:
    pip install -r requirements.txt
    uvicorn main:app --reload
"""

import json
import re
import sqlite3
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

app = FastAPI(title="Real Internet Chatting App")
DB_PATH = Path(__file__).with_name("chat.db")
ROOM_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
MAX_TEXT = 1000
MAX_MEDIA_CHARS = 900_000  # ~675 KB binary, base64 encoded


# ---------------------------------------------------------------- database

def init_db() -> None:
    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room TEXT NOT NULL,
                username TEXT NOT NULL,
                recipient TEXT,
                kind TEXT NOT NULL DEFAULT 'text',
                text TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        # Purani database ho to naye columns add kar do (migration)
        columns = {row[1] for row in db.execute("PRAGMA table_info(messages)")}
        if "recipient" not in columns:
            db.execute("ALTER TABLE messages ADD COLUMN recipient TEXT")
        if "kind" not in columns:
            db.execute("ALTER TABLE messages ADD COLUMN kind TEXT NOT NULL DEFAULT 'text'")


def save_message(room, username, recipient, kind, text, created_at) -> int:
    with sqlite3.connect(DB_PATH) as db:
        cur = db.execute(
            "INSERT INTO messages (room, username, recipient, kind, text, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (room, username, recipient, kind, text, created_at),
        )
        return cur.lastrowid


def load_history(room: str, username: str, limit: int = 200) -> list[dict]:
    with sqlite3.connect(DB_PATH) as db:
        rows = db.execute(
            """
            SELECT id, username, recipient, kind, text, created_at FROM messages
            WHERE room = ? AND (recipient IS NULL OR username = ? OR recipient = ?)
            ORDER BY id DESC LIMIT ?
            """,
            (room, username, username, limit),
        ).fetchall()
    return [
        {"type": "message", "id": i, "username": u, "to": r, "kind": k,
         "text": t, "created_at": c}
        for i, u, r, k, t, c in reversed(rows)
    ]


def delete_message(message_id: int, username: str) -> bool:
    with sqlite3.connect(DB_PATH) as db:
        cur = db.execute(
            "DELETE FROM messages WHERE id = ? AND username = ?",
            (message_id, username),
        )
        return cur.rowcount > 0


init_db()


# ------------------------------------------------------------- connections

class ChatManager:
    """Har room mein username -> WebSocket. Naam unique hona chahiye."""

    def __init__(self) -> None:
        self.rooms: dict[str, dict[str, WebSocket]] = {}

    def users(self, room: str) -> list[str]:
        return sorted(self.rooms.get(room, {}))

    def is_online(self, room: str, username: str) -> bool:
        return username in self.rooms.get(room, {})

    async def send_to(self, room: str, username: str, payload: dict) -> None:
        ws = self.rooms.get(room, {}).get(username)
        if ws is None:
            return
        try:
            await ws.send_json(payload)
        except Exception:
            self.rooms.get(room, {}).pop(username, None)

    async def broadcast(self, room: str, payload: dict, exclude: str | None = None) -> None:
        for name in list(self.rooms.get(room, {})):
            if name != exclude:
                await self.send_to(room, name, payload)


manager = ChatManager()


# ------------------------------------------------------------------- pages

@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    return HTML_PAGE


@app.get("/manifest.webmanifest")
def manifest() -> dict:
    """PWA manifest - Play Store (TWA) packaging ke liye zaroori hai."""
    return {
        "name": "Chatting App",
        "short_name": "Chat",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#ece5dd",
        "theme_color": "#075e54",
        "icons": [
            {"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml",
             "purpose": "any maskable"}
        ],
    }


@app.get("/icon.svg")
def icon() -> HTMLResponse:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
        '<rect width="512" height="512" rx="96" fill="#075e54"/>'
        '<path d="M256 96a160 160 0 1 0 96 288l84 32-22-80A160 160 0 0 0 256 96z" fill="#25d366"/>'
        '<circle cx="176" cy="256" r="26" fill="#fff"/>'
        '<circle cx="256" cy="256" r="26" fill="#fff"/>'
        '<circle cx="336" cy="256" r="26" fill="#fff"/></svg>'
    )
    return HTMLResponse(svg, media_type="image/svg+xml")


@app.get("/sw.js")
def service_worker() -> HTMLResponse:
    js = (
        "self.addEventListener('install', e => self.skipWaiting());"
        "self.addEventListener('activate', e => e.waitUntil(clients.claim()));"
        "self.addEventListener('fetch', e => {"
        "  if (e.request.method !== 'GET') return;"
        "  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));"
        "});"
    )
    return HTMLResponse(js, media_type="application/javascript")


@app.websocket("/ws/{room}")
async def chat_socket(
    websocket: WebSocket,
    room: str,
    username: str = Query(default="Guest", max_length=30),
) -> None:
    username = username.strip()[:30] or "Guest"
    if not ROOM_RE.match(room):
        await websocket.close(code=1008)
        return

    await websocket.accept()
    if manager.is_online(room, username):
        await websocket.send_json(
            {"type": "error", "text": "Ye naam pehle se online hai. Koi aur naam choose karo."}
        )
        await websocket.close(code=1008)
        return

    manager.rooms.setdefault(room, {})[username] = websocket
    sent_at: deque[float] = deque()

    try:
        await websocket.send_json(
            {"type": "history", "messages": load_history(room, username),
             "users": manager.users(room)}
        )
        await manager.broadcast(
            room,
            {"type": "system", "text": f"{username} chat mein shamil ho gaya",
             "users": manager.users(room)},
            exclude=username,
        )

        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue
            msg_type = data.get("type")
            to = data.get("to") or None
            if to == username:
                to = None

            if msg_type == "typing":
                payload = {"type": "typing", "username": username, "to": to}
                if to:
                    await manager.send_to(room, to, payload)
                else:
                    await manager.broadcast(room, payload, exclude=username)
                continue

            if msg_type == "delete":
                try:
                    message_id = int(data.get("id"))
                except (TypeError, ValueError):
                    continue
                if delete_message(message_id, username):
                    await manager.broadcast(
                        room, {"type": "deleted", "id": message_id}
                    )
                continue

            if msg_type not in ("message", "image", "audio"):
                continue

            now = time.monotonic()
            while sent_at and now - sent_at[0] > 60:
                sent_at.popleft()
            if len(sent_at) >= 30:
                await websocket.send_json(
                    {"type": "system", "text": "Bohat tez messages bhej rahe ho, thoda ruko."}
                )
                continue

            if msg_type == "message":
                text = str(data.get("text", "")).strip()[:MAX_TEXT]
                kind = "text"
                if not text:
                    continue
            else:
                text = str(data.get("data", ""))
                kind = msg_type
                prefix = "data:image/" if kind == "image" else "data:audio/"
                if not text.startswith(prefix) or len(text) > MAX_MEDIA_CHARS:
                    await websocket.send_json(
                        {"type": "system", "text": "File bohat bari hai ya format sahi nahi."}
                    )
                    continue

            sent_at.append(now)
            created_at = datetime.now(timezone.utc).isoformat()
            message_id = save_message(room, username, to, kind, text, created_at)
            payload = {
                "type": "message", "id": message_id, "username": username,
                "to": to, "kind": kind, "text": text, "created_at": created_at,
            }
            if to:
                # Private message sirf bhejne wale aur lene wale ko
                await manager.send_to(room, username, payload)
                await manager.send_to(room, to, payload)
            else:
                await manager.broadcast(room, payload)
    except WebSocketDisconnect:
        pass
    finally:
        room_users = manager.rooms.get(room, {})
        if room_users.get(username) is websocket:
            room_users.pop(username, None)
            if not room_users:
                manager.rooms.pop(room, None)
            await manager.broadcast(
                room,
                {"type": "system", "text": f"{username} chat se chala gaya",
                 "users": manager.users(room)},
            )



# -------------------------------------------------------------------- page

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="ur">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#075e54">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icon.svg">
<title>Chatting App</title>
<style>
  * { box-sizing: border-box; margin: 0; font-family: system-ui, sans-serif; }
  :root { --bg:#ece5dd; --panel:#fff; --head:#075e54; --accent:#25d366;
          --me:#dcf8c6; --text:#111; --muted:#666; }
  body.dark { --bg:#0b141a; --panel:#1f2c34; --head:#1f2c34; --me:#005c4b;
              --text:#e9edef; --muted:#aebac1; }
  body { background: var(--bg); color: var(--text); height: 100dvh;
         display: flex; flex-direction: column; }
  header { background: var(--head); color: #fff; padding: 10px 14px;
           display: flex; align-items: center; gap: 10px; }
  header .avatar { width: 38px; height: 38px; border-radius: 50%;
                   background: var(--accent); display: grid; place-items: center;
                   font-weight: 700; }
  header h1 { font-size: 16px; }
  header small { opacity: .85; display: block; font-size: 12px; }
  header button { background: rgba(255,255,255,.15); color: #fff; border: 0;
                  padding: 7px 11px; border-radius: 16px; cursor: pointer; }
  header .spacer { margin-left: auto; display: flex; gap: 6px; }
  #join { max-width: 380px; margin: auto; background: var(--panel); padding: 28px;
          border-radius: 12px; box-shadow: 0 4px 24px rgba(0,0,0,.15);
          width: calc(100% - 32px); }
  #join h2 { margin-bottom: 6px; color: #128c7e; }
  #join p { color: var(--muted); font-size: 14px; margin-bottom: 18px; }
  #join input { width: 100%; padding: 11px; border: 1px solid #ccc;
                border-radius: 8px; margin-bottom: 14px; font-size: 15px; }
  #join button { width: 100%; padding: 12px; background: var(--accent); border: 0;
                 color: #fff; font-size: 16px; font-weight: 600;
                 border-radius: 8px; cursor: pointer; }
  #app { display: none; flex: 1; min-height: 0; }
  #sidebar { width: 230px; background: var(--panel); border-right: 1px solid rgba(0,0,0,.08);
             display: flex; flex-direction: column; overflow-y: auto; }
  #sidebar h3 { font-size: 13px; color: var(--muted); padding: 12px 14px 6px;
                text-transform: uppercase; letter-spacing: .04em; }
  .conv { display: flex; align-items: center; gap: 10px; padding: 10px 14px;
          cursor: pointer; border: 0; background: none; width: 100%;
          text-align: left; color: var(--text); font-size: 15px; }
  .conv:hover, .conv.active { background: rgba(37,211,102,.14); }
  .conv .dot { width: 9px; height: 9px; border-radius: 50%; background: var(--accent); }
  .conv .badge { margin-left: auto; background: var(--accent); color: #fff;
                 border-radius: 10px; padding: 1px 7px; font-size: 12px; font-weight: 700; }
  #chat { flex: 1; display: flex; flex-direction: column; min-width: 0; }
  #chatHead { padding: 8px 14px; background: var(--panel); font-weight: 600;
              display: flex; align-items: center; gap: 8px; }
  #chatHead small { color: var(--muted); font-weight: 400; }
  #chatHead button { margin-left: auto; border: 0; background: none; cursor: pointer;
                     color: var(--muted); font-size: 13px; }
  #search { margin: 8px 14px 0; padding: 8px 12px; border-radius: 16px;
            border: 1px solid rgba(0,0,0,.12); background: var(--panel); color: var(--text); }
  #messages { flex: 1; overflow-y: auto; padding: 14px; display: flex;
              flex-direction: column; gap: 6px; }
  .bubble { max-width: 75%; padding: 8px 12px; border-radius: 10px;
            background: var(--panel); align-self: flex-start;
            box-shadow: 0 1px 2px rgba(0,0,0,.12); overflow-wrap: anywhere; }
  .bubble.me { background: var(--me); align-self: flex-end; }
  .bubble .name { font-size: 12px; font-weight: 700; color: #128c7e; margin-bottom: 2px; }
  .bubble .time { font-size: 11px; color: var(--muted); text-align: right; margin-top: 2px; }
  .bubble img { max-width: 240px; border-radius: 8px; display: block; }
  .bubble .del { border: 0; background: none; color: var(--muted); cursor: pointer;
                 font-size: 11px; padding: 0; }
  .system { align-self: center; background: #fdf3c6; color: #555; font-size: 12px;
            padding: 5px 12px; border-radius: 8px; }
  body.dark .system { background: #182229; color: #ffd279; }
  #typing { min-height: 20px; padding: 0 16px; font-size: 13px; color: #128c7e; }
  #emojiBar { display: none; padding: 8px 12px; gap: 4px; flex-wrap: wrap;
              background: var(--panel); }
  #emojiBar button { font-size: 22px; border: 0; background: none; cursor: pointer; }
  #composer { display: flex; gap: 6px; padding: 10px; align-items: center; }
  #composer input[type=text] { flex: 1; padding: 12px 16px; border: 0;
                               border-radius: 24px; font-size: 15px; outline: none;
                               background: var(--panel); color: var(--text); }
  #composer .icon { width: 44px; height: 44px; border-radius: 50%; border: 0;
                    background: var(--panel); cursor: pointer; font-size: 19px; }
  #composer .send { background: var(--accent); color: #fff; }
  #composer .recording { background: #e53935; color: #fff; }
  #backBtn { display: none; border: 0; background: none; font-size: 20px;
             cursor: pointer; color: var(--text); padding: 4px 8px 4px 0; }
  @media (max-width: 700px) {
    header { padding: 8px 10px; }
    header h1 { font-size: 15px; }
    #sidebar { width: 100%; border-right: 0; }
    #chat { display: none; }
    body.chat-open #sidebar { display: none; }
    body.chat-open #chat { display: flex; }
    #backBtn { display: block; }
    .conv { font-size: 16px; padding: 14px; min-height: 56px; }
    .bubble { max-width: 86%; font-size: 15px; }
    #composer { padding: 8px; padding-bottom: calc(8px + env(safe-area-inset-bottom)); }
    #composer .icon { width: 42px; height: 42px; flex: none; }
    #composer input[type=text] { font-size: 16px; min-width: 0; }
    #search { font-size: 16px; }
    .bubble img { max-width: 200px; }
  }
</style>
</head>
<body>
<header>
  <div class="avatar">C</div>
  <div><h1>Chatting App</h1><small id="roomLabel">Internet par doston se chat karo</small></div>
  <div class="spacer">
    <button id="darkBtn" title="Dark mode">🌙</button>
    <button id="shareBtn" style="display:none">Link copy karo</button>
  </div>
</header>

<section id="join">
  <h2>Chat join karo</h2>
  <p>Sirf apna naam likho. Tum public chat mein aa jaoge, aur online users se private chat bhi kar sakoge.</p>
  <input id="nameInput" placeholder="Masalan: Ahsan" maxlength="30">
  <button id="joinBtn">Chat shuru karo</button>
</section>

<div id="app">
  <aside id="sidebar">
    <h3>Chats</h3>
    <div id="convList"></div>
  </aside>
  <main id="chat">
    <div id="chatHead"><button id="backBtn" title="Wapas">←</button><span id="chatTitle">Public Chat</span><small id="chatSub"></small>
      <button id="blockBtn" style="display:none">Block karo</button></div>
    <input id="search" type="text" placeholder="Messages search karo...">
    <div id="messages"></div>
    <div id="typing"></div>
    <div id="emojiBar"></div>
    <form id="composer">
      <button type="button" class="icon" id="emojiBtn" title="Emoji">😊</button>
      <button type="button" class="icon" id="photoBtn" title="Photo bhejo">📷</button>
      <input type="file" id="photoInput" accept="image/*" hidden>
      <input type="text" id="msgInput" placeholder="Message likho..." autocomplete="off" maxlength="1000">
      <button type="button" class="icon" id="micBtn" title="Voice message">🎤</button>
      <button type="submit" class="icon send" title="Bhejo">➤</button>
    </form>
  </main>
</div>

<script>
const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const room = params.get("room") || "public-lobby";
let ws = null, myName = "", active = "public", users = [], messages = [];
let unread = {}, blocked = JSON.parse(localStorage.getItem("blocked") || "[]");
let typingTimer = null, recorder = null, audioChunks = [];

if (localStorage.getItem("dark") === "1") document.body.classList.add("dark");
$("darkBtn").onclick = () => {
  document.body.classList.toggle("dark");
  localStorage.setItem("dark", document.body.classList.contains("dark") ? "1" : "0");
};
$("nameInput").value = localStorage.getItem("chatName") || "";

const EMOJIS = ["😀","😂","😍","😎","🤔","😢","😡","👍","👎","🙏","🔥","❤️","🎉","👏","💯","🤝","😴","🥳","😇","🙌"];
EMOJIS.forEach(e => {
  const b = document.createElement("button"); b.type = "button"; b.textContent = e;
  b.onclick = () => { $("msgInput").value += e; $("msgInput").focus(); };
  $("emojiBar").appendChild(b);
});
$("emojiBtn").onclick = () => {
  const bar = $("emojiBar");
  bar.style.display = bar.style.display === "flex" ? "none" : "flex";
};

function convOf(msg) {
  if (!msg.to) return "public";
  return msg.username === myName ? msg.to : msg.username;
}
function scrollDown() { const m = $("messages"); m.scrollTop = m.scrollHeight; }

function renderConvs() {
  const list = $("convList"); list.innerHTML = "";
  const names = ["public", ...users.filter(u => u !== myName)];
  names.forEach(name => {
    const b = document.createElement("button");
    b.className = "conv" + (active === name ? " active" : "");
    const dot = document.createElement("span"); dot.className = "dot";
    const label = document.createElement("span");
    label.textContent = name === "public" ? "🌍 Public Chat" : name;
    b.append(dot, label);
    if (unread[name]) {
      const badge = document.createElement("span");
      badge.className = "badge"; badge.textContent = unread[name];
      b.appendChild(badge);
    }
    b.onclick = () => { active = name; unread[name] = 0; document.body.classList.add("chat-open"); renderConvs(); renderMessages(); };
    list.appendChild(b);
  });
  $("chatTitle").textContent = active === "public" ? "🌍 Public Chat" : active;
  $("chatSub").textContent = active === "public"
    ? users.length + " online" : (users.includes(active) ? "online" : "offline");
  $("blockBtn").style.display = active === "public" ? "none" : "block";
  $("blockBtn").textContent = blocked.includes(active) ? "Unblock karo" : "Block karo";
}

function renderMessages() {
  const box = $("messages"); box.innerHTML = "";
  const q = $("search").value.trim().toLowerCase();
  messages.filter(m => convOf(m) === active && !blocked.includes(m.username))
    .filter(m => !q || (m.kind === "text" && m.text.toLowerCase().includes(q)))
    .forEach(m => box.appendChild(bubbleEl(m)));
  scrollDown();
}

function bubbleEl(msg) {
  const bubble = document.createElement("div");
  bubble.className = "bubble" + (msg.username === myName ? " me" : "");
  if (msg.username !== myName && active === "public") {
    const name = document.createElement("div");
    name.className = "name"; name.textContent = msg.username;
    bubble.appendChild(name);
  }
  if (msg.kind === "image") {
    const img = document.createElement("img"); img.src = msg.text; img.alt = "Photo";
    bubble.appendChild(img);
  } else if (msg.kind === "audio") {
    const audio = document.createElement("audio");
    audio.controls = true; audio.src = msg.text;
    bubble.appendChild(audio);
  } else {
    const text = document.createElement("div");
    text.textContent = msg.text; bubble.appendChild(text);
  }
  const time = document.createElement("div");
  time.className = "time";
  let tick = "";
  if (msg.username === myName && msg.to) tick = users.includes(msg.to) ? " ✓✓" : " ✓";
  time.textContent = new Date(msg.created_at).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}) + tick;
  bubble.appendChild(time);
  if (msg.username === myName && msg.id) {
    const del = document.createElement("button");
    del.className = "del"; del.textContent = "🗑 Delete";
    del.onclick = () => ws.send(JSON.stringify({type: "delete", id: msg.id}));
    bubble.appendChild(del);
  }
  return bubble;
}

function addSystem(text) {
  if (active !== "public") return;
  const el = document.createElement("div");
  el.className = "system"; el.textContent = text;
  $("messages").appendChild(el); scrollDown();
}

function beep() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const osc = ctx.createOscillator(), gain = ctx.createGain();
    osc.connect(gain); gain.connect(ctx.destination);
    osc.frequency.value = 880; gain.gain.value = 0.05;
    osc.start(); osc.stop(ctx.currentTime + 0.12);
  } catch (e) {}
}

$("joinBtn").onclick = () => {
  myName = $("nameInput").value.trim();
  if (!myName) { alert("Pehle apna naam likho"); return; }
  localStorage.setItem("chatName", myName);
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(proto + "://" + location.host + "/ws/" +
                     encodeURIComponent(room) + "?username=" + encodeURIComponent(myName));
  ws.onopen = () => {
    $("join").style.display = "none";
    $("app").style.display = "flex";
    $("shareBtn").style.display = "block";
    $("roomLabel").textContent = myName + " — online";
    $("msgInput").focus();
  };
  ws.onmessage = event => {
    const data = JSON.parse(event.data);
    if (data.type === "error") { alert(data.text); location.reload(); }
    else if (data.type === "history") {
      messages = data.messages; users = data.users;
      renderConvs(); renderMessages();
    } else if (data.type === "message") {
      messages.push(data);
      const conv = convOf(data);
      if (conv !== active && data.username !== myName) { unread[conv] = (unread[conv] || 0) + 1; beep(); }
      renderConvs();
      if (conv === active) renderMessages();
    } else if (data.type === "deleted") {
      messages = messages.filter(m => m.id !== data.id);
      renderMessages();
    } else if (data.type === "system") {
      if (data.users) { users = data.users; renderConvs(); }
      addSystem(data.text);
    } else if (data.type === "typing") {
      const conv = data.to ? data.username : "public";
      if (conv === active) {
        $("typing").textContent = data.username + " likh raha hai...";
        clearTimeout(typingTimer);
        typingTimer = setTimeout(() => $("typing").textContent = "", 1500);
      }
    }
  };
  ws.onclose = () => addSystem("Connection band ho gaya. Page refresh karke dobara join karo.");
};
$("nameInput").addEventListener("keydown", e => { if (e.key === "Enter") $("joinBtn").click(); });

function sendPayload(payload) {
  if (!ws || ws.readyState !== WebSocket.OPEN) return;
  payload.to = active === "public" ? null : active;
  ws.send(JSON.stringify(payload));
}

$("composer").onsubmit = event => {
  event.preventDefault();
  const text = $("msgInput").value.trim();
  if (!text) return;
  sendPayload({type: "message", text: text});
  $("msgInput").value = "";
  $("emojiBar").style.display = "none";
};

let lastTyping = 0;
$("msgInput").addEventListener("input", () => {
  const now = Date.now();
  if (ws && ws.readyState === WebSocket.OPEN && now - lastTyping > 1000) {
    lastTyping = now;
    sendPayload({type: "typing"});
  }
});

$("photoBtn").onclick = () => $("photoInput").click();
$("photoInput").onchange = () => {
  const file = $("photoInput").files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    const img = new Image();
    img.onload = () => {
      const canvas = document.createElement("canvas");
      const scale = Math.min(1, 800 / Math.max(img.width, img.height));
      canvas.width = img.width * scale; canvas.height = img.height * scale;
      canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
      sendPayload({type: "image", data: canvas.toDataURL("image/jpeg", 0.75)});
    };
    img.src = reader.result;
  };
  reader.readAsDataURL(file);
  $("photoInput").value = "";
};

$("micBtn").onclick = async () => {
  if (recorder && recorder.state === "recording") { recorder.stop(); return; }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({audio: true});
    recorder = new MediaRecorder(stream);
    audioChunks = [];
    recorder.ondataavailable = e => audioChunks.push(e.data);
    recorder.onstop = () => {
      stream.getTracks().forEach(t => t.stop());
      $("micBtn").classList.remove("recording");
      const blob = new Blob(audioChunks, {type: recorder.mimeType || "audio/webm"});
      if (blob.size > 650000) { alert("Voice message bohat lamba hai, chhota bhejo."); return; }
      const reader = new FileReader();
      reader.onload = () => sendPayload({type: "audio", data: reader.result});
      reader.readAsDataURL(blob);
    };
    recorder.start();
    $("micBtn").classList.add("recording");
    setTimeout(() => { if (recorder.state === "recording") recorder.stop(); }, 60000);
  } catch (e) { alert("Microphone ki permission nahi mili."); }
};

$("backBtn").onclick = () => document.body.classList.remove("chat-open");
$("search").addEventListener("input", renderMessages);
$("blockBtn").onclick = () => {
  if (blocked.includes(active)) blocked = blocked.filter(u => u !== active);
  else blocked.push(active);
  localStorage.setItem("blocked", JSON.stringify(blocked));
  renderConvs(); renderMessages();
};
$("shareBtn").onclick = async () => {
  const link = location.origin + location.pathname;
  try { await navigator.clipboard.writeText(link); $("shareBtn").textContent = "Link copy ho gaya ✓"; }
  catch (e) { prompt("Ye link copy karke doston ko bhejo:", link); }
  setTimeout(() => $("shareBtn").textContent = "Link copy karo", 2000);
};
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
</script>
</body>
</html>
"""
