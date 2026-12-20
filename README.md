Real-Time Chat Application

A real-time, multi-user chat application built with Python, FastAPI, and WebSockets. Users can join a public chat lobby from anywhere on the internet and exchange messages instantly — no account or sign-up required.
Features

Instant access — join with just a display name; no registration or room code
Public lobby — every new user enters one shared chat room
Real-time messaging — messages are delivered instantly over WebSockets
Online presence — see who is currently online
Typing indicators — know when another user is typing
Message history — recent messages are stored in SQLite and loaded on join
Shareable link — copy the app link and invite anyone to the chat
Responsive design — works on both mobile and desktop browsers
Basic abuse protection — message length limits and per-user rate limiting
Tech Stack
Layer
Technology
Backend
Python, FastAPI
Real-time communication
WebSockets
Database
SQLite
Frontend
HTML, CSS, JavaScript
Deployment
Render
Getting Started
Prerequisites
Python 3.10 or later
Run Locally
Clone the repository and open the project folder:
   git clone <repository-url>
   cd real-chatting-app
Install the dependencies:
   pip install -r requirements.txt
Start the development server:
   uvicorn main:app --reload
Open http://127.0.0.1:8000 in your browser.
To test the multi-user experience locally, open the same address in a second browser tab, join with a different name, and send messages from both tabs. Both users will appear in the public lobby and receive each other's messages in real time.
Deployment
This project includes a render.yaml blueprint for one-click deployment on Render:
Push this repository to GitHub.
Sign in to Render and connect your GitHub account.
Select New → Blueprint and choose this repository.
Confirm the service name and the Free plan, then deploy.
Once the service is live, Render provides a public URL such as https://real-chatting-app.onrender.com. Share this link with anyone to invite them to the chat.
Note: On Render's free plan, the service sleeps after a period of inactivity, so the first visit may take about a minute to load. The SQLite database is also stored on ephemeral disk and may reset when the service restarts. For a production deployment, use a persistent database such as PostgreSQL.
How It Works
A user opens the app and enters a display name.
The browser establishes a WebSocket connection to /ws/public-lobby.
The server registers the user, sends the recent message history, and notifies other users.
When a user sends a message, the server saves it to the database and broadcasts it to every connected user in the lobby.
Typing events and join/leave notifications are broadcast the same way, keeping every client in sync.
Private rooms are also supported: append ?room=<room-name> to the URL to create a separate chat room.
Project Structure
real-chatting-app/
├── main.py            # FastAPI server, WebSocket logic, and chat page
├── requirements.txt   # Python dependencies
├── render.yaml        # Render deployment blueprint
└── README.md
Roadmap
User accounts and authentication
Private one-to-one conversations
Message reporting and moderation tools
PostgreSQL for persistent message storage
Push notifications
Android app via Trusted Web Activity (TWA) for Google Play
