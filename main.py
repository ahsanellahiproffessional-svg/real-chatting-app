"""
Real Internet Chatting App
==========================
FastAPI + WebSocket par bani hui real-time chatting app.

Flow:
1. User apna naam aur room code likh kar join karta hai.
2. Browser server se WebSocket connection banata hai.
3. Ek user message bhejta hai, server usay usi room ke
   tamam online users ko foran bhej deta hai.

Local run:
    pip install -r requirements.txt
    uvicorn main:app --reload

Phir browser mein http://127.0.0.1:8000 kholo.
"""

import json
import re
import sqlite3
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

app = FastAPI(title="Real Internet Chatting App")

DB_PATH = Path(__file__).with_name("chat.db")
ROOM_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


# ---------------------------------------------------------------- database

def init_db() -> None:
    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room TEXT NOT NULL,
                username TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )


def save_message(room: str, username: str, text: str, created_at: str) -> None:
    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            "INSERT INTO messages (room, username, text, created_at) VALUES (?, ?, ?, ?)",
            (room, username, text, created_at),
        )


def load_history(room: str, limit: int = 100) -> list[dict]:
    with sqlite3.connect(DB_PATH) as db:
        rows = db.execute(
            """
            SELECT username, text, created_at FROM messages
            WHERE room = ? ORDER BY id DESC LIMIT ?
            """,
            (room, limit),
        ).fetchall()
    return [
        {"type": "message", "username": u, "text": t, "created_at": c}
        for u, t, c in reversed(rows)
    ]


init_db()


# ------------------------------------------------------------- connections

class RoomManager:
    """Har room ke online users aur un ke WebSocket connections rakhta hai."""

    def __init__(self) -> None:
        self.rooms: dict[str, dict[WebSocket, str]] = defaultdict(dict)

    async def join(self, room: str, websocket: WebSocket, username: str) -> None:
        await websocket.accept()
        self.rooms[room][websocket] = username

    def leave(self, room: str, websocket: WebSocket) -> None:
        self.rooms[room].pop(websocket, None)
        if not self.rooms[room]:
            self.rooms.pop(room, None)

    def users(self, room: str) -> list[str]:
        return sorted(set(self.rooms.get(room, {}).values()))

    async def broadcast(self, room: str, payload: dict, exclude: WebSocket | None = None) -> None:
        dead: list[WebSocket] = []
        for websocket in list(self.rooms.get(room, {})):
            if websocket is exclude:
                continue
            try:
                await websocket.send_json(payload)
            except Exception:
                dead.append(websocket)
        for websocket in dead:
            self.leave(room, websocket)


manager = RoomManager()


# ------------------------------------------------------------------- pages

@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    return HTML_PAGE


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

    await manager.join(room, websocket, username)
    sent_at: deque[float] = deque()  # simple rate limit ke liye

    try:
        await websocket.send_json(
            {"type": "history", "messages": load_history(room), "users": manager.users(room)}
        )
        await manager.broadcast(
            room,
            {"type": "system", "text": f"{username} chat mein shamil ho gaya", "users": manager.users(room)},
            exclude=websocket,
        )

        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue

            if data.get("type") == "typing":
                await manager.broadcast(
                    room, {"type": "typing", "username": username}, exclude=websocket
                )
                continue

            if data.get("type") != "message":
                continue

            text = str(data.get("text", "")).strip()[:1000]
            if not text:
                continue

            now = time.monotonic()
            while sent_at and now - sent_at[0] > 60:
                sent_at.popleft()
            if len(sent_at) >= 30:
                await websocket.send_json(
                    {"type": "system", "text": "Bohat tez messages bhej rahe ho, thoda ruko."}
                )
                continue
            sent_at.append(now)

            created_at = datetime.now(timezone.utc).isoformat()
            save_message(room, username, text, created_at)
            await manager.broadcast(
                room,
                {
                    "type": "message",
                    "username": username,
                    "text": text,
                    "created_at": created_at,
                },
            )
    except WebSocketDisconnect:
        pass
    finally:
        manager.leave(room, websocket)
        await manager.broadcast(
            room,
            {"type": "system", "text": f"{username} chat se chala gaya", "users": manager.users(room)},
        )


# -------------------------------------------------------------------- page

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="ur">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chatting App</title>
<style>
  * { box-sizing: border-box; margin: 0; font-family: system-ui, sans-serif; }
  body { background: #ece5dd; height: 100dvh; display: flex; flex-direction: column; }
  header { background: #075e54; color: #fff; padding: 12px 16px; display: flex;
           align-items: center; gap: 12px; }
  header .avatar { width: 40px; height: 40px; border-radius: 50%; background: #25d366;
                   display: grid; place-items: center; font-weight: 700; font-size: 18px; }
  header h1 { font-size: 17px; }
  header small { opacity: .85; display: block; font-size: 12px; }
  header button { margin-left: auto; background: #128c7e; color: #fff; border: 0;
                  padding: 8px 12px; border-radius: 20px; cursor: pointer; }
  #join { max-width: 380px; margin: auto; background: #fff; padding: 28px;
          border-radius: 12px; box-shadow: 0 4px 24px rgba(0,0,0,.15); width: calc(100% - 32px); }
  #join h2 { margin-bottom: 6px; color: #075e54; }
  #join p { color: #555; font-size: 14px; margin-bottom: 18px; }
  #join label { font-size: 13px; color: #333; display: block; margin-bottom: 4px; }
  #join input { width: 100%; padding: 11px; border: 1px solid #ccc; border-radius: 8px;
                margin-bottom: 14px; font-size: 15px; }
  #join button { width: 100%; padding: 12px; background: #25d366; border: 0; color: #fff;
                 font-size: 16px; font-weight: 600; border-radius: 8px; cursor: pointer; }
  #chat { display: none; flex: 1; flex-direction: column; min-height: 0; }
  #online { background: #dcf8c6; color: #075e54; font-size: 13px; padding: 6px 16px; }
  #messages { flex: 1; overflow-y: auto; padding: 16px; display: flex;
              flex-direction: column; gap: 6px; }
  .bubble { max-width: 75%; padding: 8px 12px; border-radius: 10px; background: #fff;
            align-self: flex-start; box-shadow: 0 1px 2px rgba(0,0,0,.12);
            overflow-wrap: anywhere; }
  .bubble.me { background: #dcf8c6; align-self: flex-end; }
  .bubble .name { font-size: 12px; font-weight: 700; color: #128c7e; margin-bottom: 2px; }
  .bubble .time { font-size: 11px; color: #888; text-align: right; margin-top: 2px; }
  .system { align-self: center; background: #fdf3c6; color: #555; font-size: 12px;
            padding: 5px 12px; border-radius: 8px; }
  #typing { min-height: 20px; padding: 0 16px; font-size: 13px; color: #075e54; }
  #composer { display: flex; gap: 8px; padding: 10px; }
  #composer input { flex: 1; padding: 12px 16px; border: 0; border-radius: 24px;
                    font-size: 15px; outline: none; }
  #composer button { width: 48px; height: 48px; border-radius: 50%; border: 0;
                     background: #25d366; color: #fff; font-size: 19px; cursor: pointer; }
</style>
</head>
<body>
<header>
  <div class="avatar">C</div>
  <div><h1>Chatting App</h1><small id="roomLabel">Internet par doston se chat karo</small></div>
  <button id="shareBtn" style="display:none">Link copy karo</button>
</header>

<section id="join">
  <h2>Chat join karo</h2>
  <p>Sirf apna naam likho. Tum seedha public chat mein aa jaoge jahan baqi online users honge.</p>
  <label>Tumhara naam</label>
  <input id="nameInput" placeholder="Masalan: Ahsan" maxlength="30">
  <button id="joinBtn">Chat shuru karo</button>
</section>

<main id="chat">
  <div id="online"></div>
  <div id="messages"></div>
  <div id="typing"></div>
  <form id="composer">
    <input id="msgInput" placeholder="Message likho..." autocomplete="off" maxlength="1000">
    <button type="submit" aria-label="Bhejo">&#10148;</button>
  </form>
</main>

<script>
const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
// Sab naye users ek hi public lobby mein aate hain.
// Link mein ?room=koi-naam ho to woh alag private room ban jata hai.
const room = params.get("room") || "public-lobby";
let ws = null, myName = "", typingTimer = null;

function addSystem(text) {
  const el = document.createElement("div");
  el.className = "system"; el.textContent = text;
  $("messages").appendChild(el); scrollDown();
}
function addMessage(msg) {
  const bubble = document.createElement("div");
  bubble.className = "bubble" + (msg.username === myName ? " me" : "");
  if (msg.username !== myName) {
    const name = document.createElement("div");
    name.className = "name"; name.textContent = msg.username;
    bubble.appendChild(name);
  }
  const text = document.createElement("div");
  text.textContent = msg.text; bubble.appendChild(text);
  const time = document.createElement("div");
  time.className = "time";
  time.textContent = new Date(msg.created_at).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
  bubble.appendChild(time);
  $("messages").appendChild(bubble); scrollDown();
}
function scrollDown() { const m = $("messages"); m.scrollTop = m.scrollHeight; }
function showUsers(users) {
  if (users) $("online").textContent = "Online (" + users.length + "): " + users.join(", ");
}

$("joinBtn").onclick = () => {
  myName = $("nameInput").value.trim();
  if (!myName) { alert("Pehle apna naam likho"); return; }

  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(proto + "://" + location.host + "/ws/" +
                     encodeURIComponent(room) + "?username=" + encodeURIComponent(myName));

  ws.onopen = () => {
    $("join").style.display = "none";
    $("chat").style.display = "flex";
    $("shareBtn").style.display = "block";
    $("roomLabel").textContent = room === "public-lobby" ? "Public chat — sab online users yahan hain" : "Room: " + room;
    $("msgInput").focus();
  };
  ws.onmessage = event => {
    const data = JSON.parse(event.data);
    if (data.type === "history") { data.messages.forEach(addMessage); showUsers(data.users); }
    else if (data.type === "message") addMessage(data);
    else if (data.type === "system") { addSystem(data.text); showUsers(data.users); }
    else if (data.type === "typing") {
      $("typing").textContent = data.username + " likh raha hai...";
      clearTimeout(typingTimer);
      typingTimer = setTimeout(() => $("typing").textContent = "", 1500);
    }
  };
  ws.onclose = () => addSystem("Connection band ho gaya. Page refresh karke dobara join karo.");
};

$("composer").onsubmit = event => {
  event.preventDefault();
  const text = $("msgInput").value.trim();
  if (!text || !ws || ws.readyState !== WebSocket.OPEN) return;
  ws.send(JSON.stringify({type: "message", text: text}));
  $("msgInput").value = "";
};

let lastTyping = 0;
$("msgInput").addEventListener("input", () => {
  const now = Date.now();
  if (ws && ws.readyState === WebSocket.OPEN && now - lastTyping > 1000) {
    lastTyping = now;
    ws.send(JSON.stringify({type: "typing"}));
  }
});

$("shareBtn").onclick = async () => {
  try {
    await navigator.clipboard.writeText(location.href);
    $("shareBtn").textContent = "Link copy ho gaya!";
    setTimeout(() => $("shareBtn").textContent = "Link copy karo", 2000);
  } catch { prompt("Ye link dost ko bhejo:", location.href); }
};
</script>
</body>
</html>
"""
